// Fictional evidence only. Keep restricted responses inside the active dialog.
const reviewReasons = {
  check_permission: 'Check the permission record.',
  check_connectors: 'Select a checklist matching every connector type.',
  check_listing: 'Check your listing details before submitting again.'
}
const checklists = [['type2', 'Type 2'], ['ccs2', 'CCS2'], ['both', 'Type 2 and CCS2']]
const permissions = [['demo_permission', 'Demo permission granted'], ['demo_incomplete', 'Incomplete demo record']]

function reviewBadge(site) {
  return site.reviewed ? '<span class="review-badge">Demo listing reviewed</span>' : ''
}

function reviewMenu(roles = []) {
  let buttons = ''
  if (roles.some(role => ['support','reviewer'].includes(role))) {
    buttons += '<button type="button" id="open-operations">Report queue</button>'
  }
  if (roles.some(role => ['support','evidence_reviewer'].includes(role))) {
    buttons += '<button type="button" id="open-reviews">Listing reviews</button>'
  }
  return buttons
}

function reviewForm(title, html, button, save) {
  popup(title, '<div id="review-view">' + html + '</div>', button)
  if (!save) return
  const view = $('#review-view')
  const keys = new Map()
  submit(async fields => {
    if (!view.isConnected || document.hidden) return
    const intent = JSON.stringify(fields)
    if (!keys.has(intent)) keys.set(intent, crypto.randomUUID())
    try {
      await save(fields, keys.get(intent))
    } catch (err) {
      if (!view.isConnected) return
      if (![401,403,404,409].includes(err.status)) throw err
      notify(err.message + ' Reopen the review for the latest status.')
    }
    if (view.isConnected) closeModal()
    await refresh()
  })
}

async function hostReview(button) {
  const site = station(Number(button.dataset.review))
  if (!site?.mine) return
  const path = 'stations/' + site.id + '/reviews'
  const item = await api(path, undefined, 'GET')
  if (!button.isConnected || modal.open || document.hidden || !reconnect.hidden) return
  const live = ['Submitted','In review','Reviewed'].includes(item.status)
  const header = `<strong>${esc(site.title)}</strong><p class="review-state">${esc(item.status)}</p>
    <p>Only fictional records are used. The label covers this listing revision and makes no identity, safety or availability guarantee.</p>`
  if (live) {
    reviewForm('Listing review', header + `<p>Evidence expires ${ist(item.expires_at)}. Withdrawal removes the evidence and any review label immediately.</p>
      <form><button class="primary">Withdraw evidence</button></form>`, button, async (_,key) => {
      if (!confirm('Withdraw the fictional evidence and remove any review label?')) return
      await api('reviews/' + item.id + '/evidence', {}, 'DELETE', undefined, key)
      notify('Evidence withdrawn.')
    })
    return
  }
  reviewForm('Listing review', header + `
    ${item.reason ? `<p class="hold">${esc(reviewReasons[item.reason])}</p>` : ''}
    <form autocomplete="off">
      <label>Permission record<select name="permission_record">${options(permissions)}</select></label>
      <label>Connector checklist<select name="checklist">${options(checklists)}</select></label>
      <p>The demo keeps these selections for up to 24 hours. You can withdraw them here.</p>
      <button class="primary">Submit for review</button>
    </form>`, button, async (fields,key) => {
    await api(path, {...fields,revision:item.revision}, 'POST', undefined, key)
    notify('Submitted for review.')
  })
}

let reviewSequence = 0
function clearReviews() {
  reviewSequence++
  if ($('#review-view')) closeModal()
  const queue = $('#review-queue')
  if (queue) queue.replaceChildren()
}

function listingReviews() {
  main.innerHTML = '<section class="dash"><div class="city">Pune demo · Staff</div><h1>Listing reviews</h1><p>Fictional permission records and connector checklists</p><div id="review-queue" aria-live="polite">Checking access…</div></section>'
  loadReviews()
}

async function loadReviews() {
  const queue = $('#review-queue')
  if (!queue) return
  const seq = ++reviewSequence
  if (!data?.staff_roles?.some(r => ['support','evidence_reviewer'].includes(r)) || !reconnect.hidden) {
    queue.textContent = 'Sign in with review access and reconnect to continue.'
    return
  }
  try {
    const {items} = await api('operations/reviews', undefined, 'GET')
    if (!queue.isConnected || seq !== reviewSequence || document.hidden) return
    const active = document.activeElement?.dataset?.inspect
    queue.innerHTML = items.map(item => `<article><div><span class="tag">${esc(item.status)}</span>
      <strong>Listing #${item.station}</strong><small>${ist(item.created_at)}</small></div>
      <button data-inspect="${esc(item.id)}" data-version="${item.version}" data-site="${item.station}" data-state="${esc(item.status)}">
        ${item.status === 'Submitted' ? 'Assign evidence reviewer' : 'Review evidence'}</button></article>`).join('') || '<p>No listing reviews need your attention.</p>'
    if (active) queue.querySelector('[data-inspect="' + CSS.escape(active) + '"]')?.focus()
  } catch (error) {
    if (!queue.isConnected || seq !== reviewSequence) return
    queue.textContent = error.message
    const retry = document.createElement('button')
    retry.textContent = 'Retry'
    retry.onclick = loadReviews
    queue.append(' ',retry)
  }
}

async function openListingReview(button) {
  const {inspect,version,site,state} = button.dataset
  const path = 'operations/reviews/' + encodeURIComponent(inspect)
  const decide = (fields,key) => api(path + '/actions', {version:Number(version),...fields}, 'POST', undefined, key)
  if (state === 'Submitted') {
    reviewForm('Assign listing #' + esc(site), `<form>
      <label>Evidence reviewer account ID<input type="number" name="reviewer" min="1" required></label>
      <button class="primary">Assign review</button></form>`, button,
      (fields,key) => decide({action:'assign',reviewer:Number(fields.reviewer)},key))
    return
  }
  const start = performance.now()
  const item = await api(path + '/evidence', undefined, 'GET')
  if (modal.open || document.hidden || !button.isConnected || !reconnect.hidden) return
  const remaining = Math.min(30000,item.remaining_ms - (performance.now() - start))
  if (remaining <= 0 || item.version !== Number(version)) return refresh()
  const decision = item.matches ? '<option value="approve">Approve this revision</option>' : ''
  const label = (list,code) => esc(list.find(([value]) => value === code)?.[1] || 'Unavailable')
  reviewForm('Review listing #' + esc(site), `
    <small>Restricted demo evidence · Closes within 30 seconds</small>
    <div class="summary">${label(permissions,item.permission_record)}<br>
      Checklist · ${label(checklists,item.checklist)}<br>
      Listed connectors · ${esc(item.plugs.join(', '))}</div>
    ${item.matches ? '' : '<p class="hold">The record is incomplete or the connectors differ. Request changes.</p>'}
    <form><label>Review decision<select name="decision" required>
      <option value="">Choose a decision</option>${decision}
      ${Object.entries(reviewReasons).map(([k,v]) => `<option value="${k}">Request changes · ${esc(v)}</option>`).join('')}
    </select></label><button class="primary">Save decision</button></form>`,button,
    ({decision},key) => decide(decision === 'approve' ? {action:'approve'} : {action:'request_changes',reason:decision},key))
  const view = $('#review-view')
  function hide() {
    if (view.isConnected) { closeModal(); refresh() }
  }
  setTimeout(hide,remaining)
  async function checkAccess() {
    if (!view.isConnected) return
    try {
      const {items} = await api('operations/reviews',undefined,'GET',AbortSignal.timeout(2500))
      if (!items.some(r => r.id === inspect && r.version === item.version)) return hide()
    } catch { return hide() }
    if (view.isConnected) setTimeout(checkAccess,2500)
  }
  setTimeout(checkAccess,2500)
}
