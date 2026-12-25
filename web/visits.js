// Actions are scoped to the authenticated participant by /api/market.
const ist = value => new Date(value).toLocaleString('en-IN', {
  timeZone: 'Asia/Kolkata', day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit', hourCycle: 'h23'
}) + ' IST'

function visitCard(b) {
  const v = b.visit, allowed = v.allowed_actions
  const labels = {
    code: v.code_state === 'live' ? 'Replace code' : 'Get arrival code',
    start: 'Verify arrival', complete: 'Finish visit', summary: 'Session summary',
    report: b.status === 'Active' ? 'Report interruption' : 'Report absent host',
    'arrival-details': 'Demo entrance', history: 'Visit history'
  }
  let note = ({
    Declined: 'This request was declined. You can choose another slot.',
    Cancelled: 'This reservation was cancelled.',
    Expired: 'The booking window closed without a visit.',
    Interrupted: 'This visit ended early. See the session summary for details.'
  })[b.status] || ''
  if (b.status === 'Confirmed') {
    if (!v.eligible) note = 'Unattended demo listing. Check-in is unavailable.'
    else if (v.blocked) note = 'A previous visit or turnaround is blocking this charger.'
    else if (b.hosting) note = allowed.includes('start') ? 'Ask the driver for their arrival code.' : 'Start requires a live driver code during the reserved time.'
    else {
      note = v.code_state === 'live' ? `Code v${v.code_version} expires at ${ist(v.code_expires_at)}.` :
        `Arrival code · ${v.code_state === 'none' ? 'Not issued' : esc(v.code_state)}.`
      note += ` ${v.remaining_issues} issues left.`
      if (!allowed.includes('code') && v.remaining_issues) note += ' Issuing opens 15 minutes before arrival when available.'
    }
  }
  if (b.status === 'Active') {
    note = `Simulated visit · Started ${ist(v.started_at)} · <b data-elapsed="${Date.parse(v.started_at)}"></b>`
    if (v.overdue) note += ' · Overdue'
    if (!allowed.includes('report')) note += ' · Interruption reported for review'
  }
  const buttons = allowed.map(op => {
    const attr = ['accept','decline','cancel'].includes(op) ? `data-action="bookings/${b.id}/${op}"` : `data-visit="${op}" data-id="${b.id}"`
    return `<button type="button" ${attr}>${labels[op] || esc(op)}</button>`
  }).join('')
  return `<article tabindex="-1" id="booking-${b.id}"><div>
    <span class="tag">${esc(b.status)}</span> <small>#${b.id} · ${esc(b.plug || '')} ${b.kw || ''} kW</small>
    <strong>${esc(b.title)}</strong>${b.unit_id ? `<small>Unit ${esc(b.unit_id.slice(-6))} · Connector ${esc(b.connector_id.slice(-6))}</small>` : ''}
    <p>${b.day} · ${hour(b.start)} – ${hour(b.end)} IST · Estimated cost ₹${b.amount}</p>
    ${note ? `<p>${note}</p>` : ''}${reportSummary(b)}</div><div class="actions">${buttons}
    ${b.hosting ? '' : `<button type="button" data-report="${b.id}">Report listing</button>`}</div></article>`
}

function updateTimers() {
  const now = Date.now() + clockOffset
  document.querySelectorAll('[data-elapsed]').forEach(el => {
    const secs = Math.max(0, Math.floor((now - Number(el.dataset.elapsed)) / 1000))
    el.textContent = [Math.floor(secs / 3600), Math.floor(secs / 60) % 60, secs % 60].map(n => String(n).padStart(2, '0')).join(':')
  })
  const code = $('#arrival')
  if (code) {
    const left = Math.ceil((Number(code.dataset.until) - now) / 1000)
    if (left <= 0) code.replaceWith('Code expired. Close to refresh.')
    else $('#seconds').textContent = left + 's remaining'
  }
}
setInterval(updateTimers, 1000)

// Open a dismissible loading view first. Closing it must also invalidate any
// pending read, including a successful response delivered after navigation.
let stopEntrance
function revealEntrance(path, context, button) {
  if (document.hidden || !reconnect.hidden) return
  popup('Fictional entrance', context + '<p id="entrance-view" role="status">Checking access…</p><small>Private demo detail · Hidden automatically within 10 seconds.</small>', button)
  const target = $('#entrance-view')
  const controller = new AbortController()
  let expiry, check, timeout
  let deadline = performance.now() + 10000
  stopEntrance = () => {
    stopEntrance = null
    controller.abort()
    clearTimeout(expiry)
    clearTimeout(check)
    clearTimeout(timeout)
    target.replaceChildren()
  }
  function hide() {
    if (target.isConnected) closeModal()
  }
  async function read() {
    const sent = performance.now()
    timeout = setTimeout(hide, 3000)
    try {
      const result = await api(path, undefined, 'GET', controller.signal)
      if (controller.signal.aborted || !target.isConnected) return
      clearTimeout(timeout)
      if (document.hidden || !reconnect.hidden || result.fictional !== true ||
          !Number.isInteger(result.display_ms) || !/^Demo gate [ABC]$/.test(result.entrance)) return hide()
      // Count network time against the server budget. Polls never extend it.
      deadline = Math.min(deadline, sent + result.display_ms)
      const remaining = deadline - performance.now()
      if (remaining <= 0 || (target.id === 'private-entrance' && result.entrance !== target.textContent)) return hide()
      target.textContent = result.entrance
      target.id = 'private-entrance'
      clearTimeout(expiry)
      expiry = setTimeout(hide, remaining)
      if (remaining > 2000) check = setTimeout(read, 2000)
    } catch { hide() }
  }
  read()
}

async function visitAction(button) {
  const op = button.dataset.visit
  const b = data.bookings.find(item => item.id === +button.dataset.id)
  if (!b?.visit.allowed_actions.includes(op)) return
  const path = 'bookings/' + b.id + '/' + op
  const context = `<p>#${b.id} · ${esc(b.title)}${b.unit_id ? ' · Unit ' + esc(b.unit_id.slice(-6)) + ' · ' + esc(b.plug) : ''}<br>${b.day} · ${hour(b.start)} – ${hour(b.end)} IST</p>`
  if (op === 'arrival-details') return revealEntrance(path, context, button)
  if (op === 'history' || op === 'summary') {
    pending = true
    const result = await api(path, undefined, 'GET')
    if (op === 'history') {
      const events = result.items.map(item => `<li>${esc(item.kind.replaceAll('_',' '))} · ${ist(item.occurred_at)}</li>`).join('')
      popup('Visit history', context + (events ? `<ol>${events}</ol>` : '<p>No session events yet.</p>'), button)
    } else {
      popup('Charging session summary', context + `<h2>Visit ${esc(result.status.toLowerCase())}</h2>
        <div class="summary">Started · ${ist(result.started_at)}<br>Ended · ${ist(result.ended_at)}<br>
        Original estimate ₹${result.estimated_inr}<br>Energy not measured</div>
        <p>This summary records your simulated charging session only.</p>`, button)
    }
    return
  }
  const report = b.status === 'Active' ? 'interruption' : 'host_absent'
  const info = {
    code: 'Codes last up to five minutes and can expire before arrival. Issuing a new code replaces the previous one.',
    start: `Enter the driver’s six-digit code for version ${b.visit.code_version}.`,
    complete: 'End this simulated charging visit? This closes the session for both participants.',
    report: 'This sends a report for review. Your booking status will stay the same.'
  }
  popup(button.textContent, context + `<p>${info[op]}</p><form>
    ${op === 'start' ? '<label>Arrival code<input name="code" inputmode="numeric" autocomplete="off" pattern="[0-9]{6}" maxlength="6" required></label>' : ''}
    <button class="primary">${op === 'start' ? 'Start simulated visit' : button.textContent}</button></form>`, button)
  submit(async fields => {
    const body = op === 'start' ? {code: fields.code, version: b.visit.code_version} : op === 'report' ? {kind: report} : {}
    if (op === 'start') $('dialog input').value = ''
    const key = crypto.randomUUID()
    let result
    try {
      result = await api(path, body, 'POST', undefined, key)
    } catch (err) {
      if (op === 'complete' && err instanceof TypeError) {
        try { result = await api(path, body, 'POST', undefined, key) } catch (retryError) { err = retryError }
      }
      if (!result) {
        closeModal()
        await refresh()
        notify(err.message + ' Check the latest booking status.')
        return
      }
    }
    if (op === 'code') {
      if (document.hidden || !reconnect.hidden) {
        closeModal()
        await refresh()
        return
      }
      popup('Arrival verification', context + `<p>Show only to your assigned host. Version ${result.version}</p>
        <div id="arrival" data-until="${Date.parse(result.expires_at)}"><strong>${esc(result.code)}</strong><small id="seconds"></small></div>
        <p>${result.remaining_issues} issues left. Closing hides this code permanently.</p>`)
      updateTimers()
      return
    }
    closeModal()
    await refresh()
    if (op === 'report') notify('Report recorded for review.')
  })
}

modal.addEventListener('close', () => { if (!pending && data) refresh(true) })
document.addEventListener('visibilitychange', () => {
  if (document.hidden && (stopEntrance || $('#arrival'))) closeModal()
  if (!document.hidden) { updateTimers(); refresh(true) }
})
window.addEventListener('online', () => refresh(true))
