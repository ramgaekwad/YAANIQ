// Case data lives only in the current view. Never cache it across accounts.
const categories = [
  ['wrong_connector', 'Wrong connector'],
  ['inaccurate_hours', 'Inaccurate opening hours'],
  ['misleading_listing', 'Misleading listing']
]
const reportLabels = Object.fromEntries([...categories,
  ['suspended', 'Listing suspended'], ['restored', 'Hold lifted'],
  ['host_absent', 'Absent host'], ['interruption', 'Visit interruption'],
  ['insufficient_information', 'Insufficient information'], ['duplicate', 'Duplicate report']
])

function reportSummary(booking) {
  return (booking.reports || []).map(item =>
    `<p class="report-status"><b>${esc(reportLabels[item.category])}</b> · ${esc(item.status)}
      ${item.outcome ? ' · ' + esc(reportLabels[item.outcome]) : ''}
      <small>Report ${esc(item.id)}</small></p>`).join('')
}

function reportListing(button) {
  const booking = data.bookings.find(b => b.id === Number(button.dataset.report) && !b.hosting)
  if (!booking) return
  popup('Report listing', `<p>${esc(booking.title)} · Booking #${booking.id}</p>
    <form><label>What is incorrect?<select name="category">${options(categories)}</select></label>
    <p>Your booking stays unchanged. You can follow the review in My bookings.</p>
    <button class="primary">Send report</button></form>`, button)
  const keys = new Map()
  submit(async body => {
    if (!keys.has(body.category)) keys.set(body.category, crypto.randomUUID())
    await api('bookings/' + booking.id + '/listing-reports', body, 'POST', undefined, keys.get(body.category))
    closeModal()
    await refresh()
    notify('Report recorded. Check My bookings for updates.')
  })
}

function operations() {
  main.innerHTML = `<section class="dash"><div class="city">Pune demo · Staff</div>
    <h1>Report queue</h1><p>Oldest first · Listings and visits</p>
    <div id="cases" aria-live="polite">Checking access…</div></section>`
  loadCases()
}

let queueSequence = 0
async function loadCases() {
  const target = $('#cases')
  if (!target) return
  const seq = ++queueSequence
  if (!data?.staff_roles?.length || !reconnect.hidden) {
    delete target.dataset.loaded
    target.textContent = 'Sign in with staff access and reconnect to view reports.'
    return
  }
  try {
    const {items} = await api('operations/cases', undefined, 'GET')
    if (seq !== queueSequence || !target.isConnected || document.hidden) return
    const html = items.map(item => `<article><div><span class="tag">${esc(item.status)}</span>
      <small>Listing #${item.station} · ${ist(item.created_at)}</small>
      <strong>${esc(reportLabels[item.category])}</strong><small>${esc(item.id)}</small></div>
      <button type="button" data-case="${esc(item.id)}">View case</button></article>`).join('') || '<p>No reports need your attention.</p>'
    if (target.dataset.loaded !== JSON.stringify(items)) {
      target.innerHTML = html
      target.dataset.loaded = JSON.stringify(items)
    }
  } catch (error) {
    if (seq !== queueSequence || !target.isConnected) return
    delete target.dataset.loaded
    target.textContent = error.message
    const retry = document.createElement('button')
    retry.textContent = 'Retry'
    retry.onclick = loadCases
    target.append(' ', retry)
  }
}

const holdReasons = {
  connector_mismatch: 'Check connector type and power',
  incorrect_hours: 'Check opening hours and schedule',
  misleading_listing: 'Correct the listing details',
  visit_issue: 'Review access and opening hours'
}

function holdSummary(site) {
  return (site.holds || []).map(hold => `<div class="hold">
    <strong>${esc(holdReasons[hold.reason])}</strong>
    <p>${hold.submitted ? 'Correction sent for review.' :
      hold.edited ? 'Send your saved changes for review.' : 'Edit this listing before submitting a correction.'}
      Only a reviewer can lift this hold.</p>
    ${hold.edited && !hold.submitted ? `<button data-correct="${esc(hold.id)}" data-site="${site.id}">Submit correction</button>` : ''}
    </div>`).join('')
}

function submitCorrection(button) {
  const site = station(Number(button.dataset.site))
  const hold = site?.holds?.find(h => h.id === button.dataset.correct)
  if (!hold) return
  popup('Submit correction', `<p>${esc(site.title)} · ${esc(holdReasons[hold.reason])}</p>
    <p>The listing stays suspended until a reviewer lifts all holds. Your pause setting stays unchanged.</p>
    <form><button class="primary">Send for review</button></form>`, button)
  const key = crypto.randomUUID()
  submit(async () => {
    await api(`stations/${site.id}/holds/${encodeURIComponent(hold.id)}/corrections`,
      {action:'submit_correction', version:hold.version, revision:hold.revision}, 'POST', undefined, key)
    closeModal()
    await refresh()
    notify('Correction submitted.')
  })
}

function decisionFields(item) {
  if (item.allowed_action === 'assign') {
    return '<label>Reviewer account ID<input type="number" min="1" step="1" name="reviewer" required></label><button class="primary">Assign reviewer</button>'
  }
  if (item.allowed_action === 'restore') {
    return `<p>${item.correction_ready ? 'The host submitted this revision for review.' : 'No correction submitted for this revision.'}
      Other holds and owner pauses stay in place.</p>
      <label>Reason<select name="reason" required>
        ${item.correction_ready ? '<option value="corrected">Correction reviewed</option>' : '<option value="">Select a reason</option>'}
        <option value="mistaken_hold">Suspended in error</option></select></label>
      <button class="primary">Lift hold</button>`
  }
  return `<label>Decision<select name="reason">
      <option value="insufficient_information">Dismiss · Insufficient information</option>
      <option value="duplicate">Dismiss · Duplicate report</option>
      ${item.archived ? '' : `<option value="suspend">Suspend · ${esc(reportLabels[item.category])}</option>`}
    </select></label>
    <p id="impact" class="hold" hidden>New bookings will be blocked and pending requests declined.
      Confirmed and active visits will continue.</p>
    <button class="primary">Dismiss report</button>`
}

function reviewListing(item) {
  if (!item.connectors) return ''
  const specs = item.connectors.map(c => `${esc(c.plug)} · ${c.kw} kW`).join(', ')
  const overrides = (item.schedule || []).map(day =>
    `<br>${DAYS[day.weekday]} · ${day.closed ? 'Closed' : hour(day.opens) + ' – ' + hour(day.closes)}`).join('')
  return `<p><strong>${esc(item.title)}</strong> · ${esc(data.areas[item.area])} · ₹${item.price}/hr est.<br>
    ${specs}<br>Default hours ${hour(item.opens)} – ${hour(item.closes)} IST${overrides}
    ${item.blackouts?.length ? '<br>Closed dates · ' + esc(item.blackouts.join(', ')) : ''}</p>`
}

async function viewCase(button) {
  const path = 'operations/cases/' + encodeURIComponent(button.dataset.case)
  const item = await api(path, undefined, 'GET')
  if (!button.isConnected || document.hidden || !reconnect.hidden || modal.open) return
  const history = item.history.map(event => `<li>${esc(event.status)} · ${ist(event.at)}</li>`).join('')
  popup(esc(reportLabels[item.category]), `<div id="case-detail" data-id="${esc(item.id)}" data-version="${item.version}">
    <p>Listing #${item.station} · ${esc(item.status)}</p>
    ${reviewListing(item)}
    <ol>${history}</ol>${item.allowed_action ? `<form>${decisionFields(item)}</form>` : ''}
    </div>`, button)
  if (!item.allowed_action) return
  const impact = $('#impact')
  if (impact) {
    $('#case-detail select').onchange = event => {
      impact.hidden = event.target.value !== 'suspend'
      $('#case-detail .primary').textContent = impact.hidden ? 'Dismiss report' : 'Suspend listing'
    }
  }
  submit(async fields => {
    const body = {version:item.version, action:item.allowed_action, ...fields}
    if (body.action === 'assign') body.reviewer = Number(body.reviewer)
    if (body.reason === 'suspend') {
      body.action = 'suspend'
      body.reason = item.suspend_reason
    }
    if (['restore','suspend'].includes(body.action)) body.revision = item.revision
    try {
      await api(path + '/actions', body, 'POST', undefined, crypto.randomUUID())
      notify({assign:'Reviewer assigned.', dismiss:'Report dismissed.', suspend:'Listing suspended.', restore:'Hold lifted.'}[body.action])
    } catch (error) {
      notify(error.message + ' Check the latest queue.')
    }
    closeModal()
    await refresh()
  })
}

function clearOperations() {
  clearReviews()
  queueSequence++
  if ($('#case-detail')) closeModal()
  const target = $('#cases')
  if (target) {
    delete target.dataset.loaded
    target.textContent = 'Refresh to check access.'
  }
}

document.addEventListener('visibilitychange', () => {
  if (document.hidden) clearOperations()
})

// The normal marketplace refresh pauses in dialogs. Recheck staff access separately.
setInterval(async () => {
  const view = $('#case-detail')
  if (!view || pending) return
  try {
    const latest = await api('operations/cases/' + encodeURIComponent(view.dataset.id), undefined, 'GET')
    if (String(latest.version) === view.dataset.version) return
  } catch {
    // A lost connection or revoked grant must also clear the private view.
  }
  if (view.isConnected && !pending) {
    clearOperations()
    refresh()
  }
}, 5000)
