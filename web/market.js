const $ = s => document.querySelector(s), main = $('main'), modal = $('dialog')
const esc = v => String(v).replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('>', '&gt;').replaceAll('"', '&quot;')
const paths = {
  search: 'M15 15l6 6 M17 10a7 7 0 1 1-14 0 7 7 0 1 1 14 0',
  pin: 'M20 10c0 5-8 12-8 12S4 15 4 10a8 8 0 1 1 16 0 M15 10a3 3 0 1 1-6 0 3 3 0 1 1 6 0',
  home: 'M2 11 12 3l10 8M5 10v11h14V10M10 21v-7h4v7',
  public: 'M4 21V4h11v17M2 21h15M7 8h5M15 12h2q2 0 2 2v3a1.5 1.5 0 0 0 3 0V9l-4-4',
  bolt: 'M14 2 4 14h7l-1 8 10-12h-7z',
  arrow: 'M4 12h16m-7-7 7 7-7 7',
  clock: 'M12 7v5l4 2M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0',
  plug: 'M9 3v5m6-5v5M6 8h12v4a6 6 0 0 1-12 0zM12 18v4'
}
const DAYS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun']
const icon = k => '<svg class="icon" viewBox="0 0 24 24" aria-hidden="true"><path d="' + paths[k] + '"/></svg>'
const hour = n => String(n).padStart(2, '0') + ':00'
const station = id => data?.stations.find(s => s.id === id)
const options = (arr, value) => arr.map(([v, l]) => '<option value="' + esc(v) + '" ' + (String(v) === String(value) ? 'selected' : '') + '>' + esc(l) + '</option>').join('')
const weekdayIdx = iso => (new Date(iso + 'T00:00:00Z').getUTCDay() + 6) % 7
const instantMs = (dayIso, h) => Date.parse(dayIso + 'T00:00:00Z') + h * 3600000

let clockOffset = 0
let filters = {}, sort = '', slot = {}, hostTab = 'Overview', bookingTab = 'All'
function photo(s) {
  if (s.photo_revision) return '/api/stations/' + s.id + '/photo?v=' + encodeURIComponent(s.photo_revision)
  const homes = ['terrace', 'garage', 'courtyard', 'garage', 'bungalow', 'terrace', 'garage', 'bungalow']
  const name = s.kind === 'Public' ? ['parking', 'solar', 'plaza'][Math.floor(s.area / 3) % 3] : homes[s.area]
  return '/images/' + (name || 'courtyard') + '.jpg'
}
let data, query = '', kind = 'All', plug = '', selected, toastTimer, page, pending = false
let refreshSeq = 0, authEpoch = 0, refreshController = null, lastTrigger = null

function notify(text) {
  $('#toast').textContent = text
  clearTimeout(toastTimer)
  toastTimer = setTimeout(() => ($('#toast').textContent = ''), 3700)
}

const reconnect = $('#reconnect')
function syncWriteControls() {
  const selector = '[data-review], [data-inspect], [data-correct], [data-report], [data-case], [data-action]:not([data-action="logout"]), [data-archive], [data-visit]:not([data-visit="summary"]):not([data-visit="history"])'
  main.querySelectorAll(selector).forEach(button => { button.disabled = !reconnect.hidden })
}
function markStale() {
  clearOperations()
  reconnect.hidden = false
  updateFreshness()
  syncWriteControls()
  if (stopEntrance || $('#arrival')) closeModal()
}
reconnect.onclick = () => refresh()
window.addEventListener('offline', markStale)

async function api(path, body, method = 'POST', signal, key) {
  if (!reconnect.hidden && method !== 'GET' && path !== 'logout') throw Error('Reconnect before making changes.')
  const opts = { method, signal }
  if (body !== undefined) {
    opts.headers = { 'Content-Type': 'application/json' }
    if (key) opts.headers['Idempotency-Key'] = key
    opts.body = JSON.stringify(body)
  }
  let res
  try {
    res = await fetch('/api/' + path, opts)
  } catch (error) {
    if (error.name === 'AbortError') throw error
    throw Error(method === 'GET' ? 'Could not connect. Refresh and try again.' : 'Connection lost. Refresh to check whether your change was saved.')
  }
  const json = await res.json().catch(() => ({}))
  if (!res.ok) throw Object.assign(Error(typeof json.detail === 'string' ? json.detail : 'Check your form entries.'), {status: res.status})
  return json
}

async function refresh(background = false) {
  if (background && (refreshController || modal.open || pending || document.hidden)) return
  if (stopEntrance) closeModal()
  if (refreshController) refreshController.abort()
  if (!background) main.setAttribute('aria-busy', 'true')
  refreshController = new AbortController()
  const seq = ++refreshSeq, epoch = authEpoch
  try {
    const nextData = await api('market', undefined, 'GET', refreshController.signal)
    if (seq !== refreshSeq || epoch !== authEpoch || (background && (modal.open || pending))) return
    checkedAt = Date.now()
    reconnect.hidden = true
    updateFreshness()
    syncWriteControls()
    clockOffset = Date.parse(nextData.now) - Date.now()
    if (data?.user !== nextData.user) {
      if (data?.user) { query = ''; clearNearby() }
      if (modal.open) closeModal()
      hostTab = 'Overview'
      bookingTab = 'All'
    }
    // A clock tick alone should not replace the focused control or reset scroll.
    if (background && data && JSON.stringify({ ...data, now: nextData.now }) === JSON.stringify(nextData)) {
      data.now = nextData.now
      if (page === 'operations') loadCases()
      if (page === 'reviews') loadReviews()
      if (page === 'explore' && remoteSearch()) results()
      return
    }
    data = nextData
    $('#account').disabled = false
    if (data.staging && !$('#stage-guide')) installGuide()
    renderKeepingFocus()
  } catch (e) {
    if (e.name === 'AbortError' || seq !== refreshSeq || epoch !== authEpoch) return
    if (data) {
      markStale()
      notify('Refresh failed. Availability may be out of date.')
    }
    else {
      main.innerHTML = '<section class="dash"><p role="alert">Could not load chargers. Check your connection and try again.</p><button id="retry">Retry</button></section>'
      $('#retry').onclick = () => refresh()
    }
  } finally {
    if (seq === refreshSeq) {
      refreshController = null
      main.setAttribute('aria-busy', 'false')
    }
  }
}

function renderKeepingFocus() {
  const active = document.activeElement
  const scroll = $('#list, .dash')?.scrollTop
  const search = active.matches('input[type=search]')
  const key = active.getAttributeNames().find(name => name.startsWith('data-'))
  const tag = active.matches('.pin') ? '.pin' : active.matches('.spot') ? '.spot' : 'button'
  let selector
  if (search) selector = 'input[type=search]'
  else if (active.id) selector = '#' + CSS.escape(active.id)
  else if (key) selector = tag + '[' + key + '="' + CSS.escape(active.getAttribute(key)) + '"]'
  render()
  const container = $('#list, .dash')
  if (container && scroll) container.scrollTop = scroll
  if (selector && !active.isConnected) {
    const replacement = $(selector)
    replacement?.focus({ preventScroll: true })
    if (search) replacement?.setSelectionRange(active.selectionStart, active.selectionEnd)
  }
}

function updateNavBadge() {
  const navAlerts = $('#nav-alerts')
  if (!navAlerts || !data) return
  const unread = (data.notifications || []).filter(n => !n.read_at).length
  navAlerts.innerHTML = unread > 0 ? `Alerts <span class="badge" aria-label="${unread} unread">${unread}</span>` : 'Alerts'
}

function render() {
  if (!data) return
  const hash = location.hash.slice(1) || 'home'
  page = ['home', 'host', 'bookings', 'alerts', 'operations', 'reviews'].includes(hash) ? hash : 'explore'
  document.querySelectorAll('nav a').forEach(a => {
    const current = a.hash === '#' + page
    a.classList.toggle('active', current)
    if (current) a.setAttribute('aria-current', 'page')
    else a.removeAttribute('aria-current')
  })
  const currentLink = document.querySelector('nav a.active')
  document.title = (currentLink?.getAttribute('aria-label') || currentLink?.firstChild.textContent.trim() || 'Staff') + ' · YAANIQ'
  $('#account').textContent = data.user || 'Sign in'
  updateNavBadge()
  main.dataset.page = page
  if (page !== 'explore') {
    searchRequest?.abort()
    searchRequest = null
    clearNearby()
    disposeMap()
    if (page === 'home') {
      if (!$('#home-title')) {
        main.replaceChildren($('#welcome').content.cloneNode(true))
        main.querySelectorAll('[data-symbol]').forEach(el => { el.innerHTML = icon(el.dataset.symbol) })
      }
      return
    }
    dashboard()
    syncWriteControls()
    return
  }

  const today = data.now.slice(0, 10)
  const maxDay = new Date(Date.parse(today) + 7 * 86400000).toISOString().slice(0, 10)
  // Keep the map, its WebGL context and the user's viewport across refreshes.
  const previousMap = $('#map')
  main.innerHTML = `<div class="top" role="search" aria-label="Find a charger">
  <div class="search-row">
  <div class="search place-field">${icon('search')}<input type="search" autocomplete="off" placeholder="Search Pune" title="Search by station, street or landmark in Pune" aria-label="Search area or station" value="${esc(query)}"></div>
  <input id="date" type="date" aria-label="Charging date" min="${today}" max="${maxDay}" value="${slot.day || ''}">
  <select id="time" aria-label="Charging time">${options([['','Any time'], ...Array.from({length:24}, (_,i)=>[i,hour(i)])],slot.time)}</select>
  <select id="duration" aria-label="Charging duration">${options([1,2,3,4].map(i=>[i,i+' hr']),slot.hours)}</select>
  <button id="search" class="primary">${icon('search')} Search</button></div>
  <div class="filters" role="group" aria-label="Filter chargers">${['All', 'Home', 'Public'].map(s => `<button type="button" data-kind="${s}" aria-pressed="${s === kind}" class="${s === kind ? 'selected' : ''}">${s === 'All' ? 'All' : icon(s.toLowerCase()) + s}</button>`).join('')}
  <select id="plug" aria-label="Connector">${options([['', 'All plugs'], ['Type 2', 'Type 2'], ['CCS2', 'CCS2']], plug)}</select>
  <button id="locate" type="button" aria-describedby="location-state" title="One approximate reading stays in this tab. OpenFreeMap receives requests for the viewed area.">${icon('pin')}<span>Use my location</span></button>
  <select id="near-radius" aria-label="Radius around me" hidden>${options(searchRadii, nearby?.radius)}</select>
  <button id="advanced">More filters</button>
  <button id="reset">Reset</button></div>
  <div id="location-state" role="status"></div></div>
  <section class="panel" aria-label="Charger directory">
  <div class="result-head"><div><h1>Chargers in Pune</h1><div class="count" aria-live="polite"></div></div>
  <select id="sort" aria-label="Sort results">${options([['','Recommended'],['price','Lowest price'],['kw','Highest power']],sort)}</select></div><div class="fresh-row"><span id="freshness"></span><button id="refresh-availability">Refresh availability</button></div><div id="search-state" role="status"></div><div id="list" role="region" aria-label="Matching chargers"></div></section>
  <section id="map" aria-label="Pune map with fictional charger locations">
    <div id="geography"></div>
    <div id="canvas" tabindex="0" role="group" aria-label="Pune neighbourhoods. Zoom in, then drag or use arrow keys to pan.">
      <img id="base-map" alt="" draggable="false"><div id="pins"></div>
    </div>
    <div class="demo"><span id="map-label" role="status">Pune · Demo locations</span>
      <button id="retry-tiles" hidden>Retry street map</button>
    </div>
    <div class="map-credit">
      <a href="https://openfreemap.org/" target="_blank" rel="noopener noreferrer">OpenFreeMap</a> ·
      <a href="https://www.openmaptiles.org/" target="_blank" rel="noopener noreferrer">© OpenMapTiles</a> ·
      <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener noreferrer">© OpenStreetMap</a>
    </div>
    <div class="zoom">
      <button type="button" aria-label="Zoom in" data-zoom="1">+</button>
      <button type="button" aria-label="Zoom out" data-zoom="-1">−</button>
      <button type="button" aria-label="Reset map" id="fit-map">⤢</button>
    </div>
    <div id="preview"></div>
    <div id="map-fallback"><h2>Map unavailable</h2><p role="status">Use the charger list to check details and book.</p><button id="retry-map">Retry map</button></div>
  </section>`
  if (previousMap) $('#map').replaceWith(previousMap)
  else mapControls()
  syncNearbyControls()
  $('#locate').onclick = toggleNearby
  $('#near-radius').onchange = e => {
    nearby.radius = Number(e.target.value)
    changeNearby()
  }
  $('#refresh-availability').onclick = () => refresh()
  const searchBox = $('input[type=search]')
  searchBox.oninput = e => { query = e.target.value; results() }
  suggestPlaces(searchBox, place => {
    clearNearby()
    query = searchBox.value = ''
    nearby = {lon:place.point[0], lat:place.point[1], label:place.name, radius:Number(filters.radius) || defaultRadius}
    activateCentre()
  })
  $('#sort').onchange = e => { sort = e.target.value; results() }
  $('#search').onclick = () => {
    const date = $('#date'), time = $('#time').value
    if (!date.reportValidity()) return
    if (!date.value && time !== '') date.value = today
    slot = {day: date.value, time, hours: +$('#duration').value}
    results()
  }
  $('#reset').onclick = () => {
    clearNearby()
    slot = {}; filters = {}; kind = 'All'; query = plug = sort = ''
    renderKeepingFocus()
  }
  $('#advanced').onclick = e => {
    if (locating) {
      clearNearby()
      syncNearbyControls()
    }
    const centres = [['','All areas'], ...data.areas.map((a,i)=>[i,a])]
    if (nearby) centres.unshift(['nearby',nearby.label || 'My location'])
    popup('Advanced search & filters', `<p>Refine charging locations in Pune.</p><form>
      ${data.discovery ? `<div class="pair"><label>Neighbourhood<select name="area">${options(centres, nearby ? 'nearby' : filters.area)}</select></label>
      <label>Radius<select name="radius">${options([['','Selected area'], ...searchRadii], nearby?.radius ?? filters.radius)}</select></label></div>
      <small>Distance uses fictional neighbourhood centres.</small>` : ''}
      <label>Minimum power (kW)<input type="number" min="0" max="350" step="0.1" name="power" value="${filters.power || ''}"></label>
      <label>Maximum estimated price (₹/hr)<input type="number" min="0" max="5000" name="price" value="${filters.price || ''}"></label>
      <label>Booking type<select name="mode">${options([['','All chargers'],['instant','Instant booking'],['approval','Host approval']],filters.mode)}</select></label>
      <button class="primary">Apply filters</button></form>`, e.currentTarget)
    submit(values => {
      if (values.radius && !values.area) throw Error('Select a neighbourhood for this radius.')
      if (values.area === 'nearby' && nearby) {
        if (!values.radius) throw Error('Choose a radius around your location.')
        nearby.radius = Number(values.radius)
        delete values.area
        delete values.radius
      } else clearNearby()
      filters = values; closeModal(); renderKeepingFocus() })
  }
  $('#plug').onchange = e => { plug = e.target.value; results() }
  results()
}

function drawResults(found) {
  updateFreshness()
  matches = nearbyResults(found)
  const items = matches
  if (sort) items.sort((a,b) => sort === 'kw' ? b.kw - a.kw : a.price - b.price)
  if (!items.some(s => s.key === selected)) {
    selected = items[0]?.key
    if (!streetMap && view.zoom > 1) centerMap(items[0]?.area)
  }
  $('.count').textContent = items.length + ' charging spot' + (items.length === 1 ? '' : 's') + ' · Demo listings'
  $('#list').innerHTML = items.map(s => `<button type="button" class="spot" data-spot="${esc(s.key)}">
  <img class="thumb" src="${photo(s)}" alt="${s.photo_revision ? 'Host photo' : 'Illustrative photo'}">
  <span class="detail"><strong>${esc(s.title + s.unitLabel)}</strong>${reviewBadge(s)}<small>${data.areas[s.area]} · ${s.kind}${s.distance != null ? ' · ~' + (nearby ? s.distance.toFixed(1) : s.distance) + ' km' : ''}</small><span class="tag">${s.unavailable ? 'Occupied' : s.kind === 'Public' ? 'View only' : s.instant ? 'Instant booking' : 'Host approval'}</span>
  <span class="spec">${icon('plug')}${s.plug} <b>·</b> ${icon('bolt')}${s.kw} kW${s.buffer_minutes ? ` <b>·</b> ${s.buffer_minutes}m buffer` : ''}</span></span>
  <span class="price">₹${s.price}<small>/hr est.</small><span>${icon('arrow')}</span></span></button>`).join('') || (nearby
    ? `<p class="empty">No matching Pune demo chargers within ${nearby.radius} km. Increase the radius, change filters or clear location.</p>`
    : '<p class="empty">No matching chargers. Try a different area or plug.</p>')
  if (!items.length) {
    const reset = document.createElement('button')
    reset.textContent = 'Clear filters'
    reset.onclick = () => { $('#reset').click(); $('input[type=search]').focus() }
    $('#list .empty').append(reset)
  }
  drawPins()
}

function popup(title, html, trigger = null) {
  stopEntrance?.()
  disposeDetailMap()
  if (trigger) lastTrigger = trigger
  modal.innerHTML = `<button type="button" class="close" aria-label="Close" data-close>×</button><h2 id="dialog-title">${title}</h2>${html}<p class="error" role="alert"></p>`
  if (!modal.open) modal.showModal()
  const focusTarget = modal.querySelector('input, select, button.primary') || modal.querySelector('button.close')
  if (focusTarget) focusTarget.focus()
}

function closeModal() {
  stopEntrance?.()
  disposeDetailMap()
  if (modal.open) modal.close()
  modal.replaceChildren()
  if (lastTrigger && document.contains(lastTrigger)) lastTrigger.focus()
  lastTrigger = null
}

function installGuide() {
  const guide = document.createElement('button')
  guide.id = 'stage-guide'
  guide.className = 'brand'
  guide.innerHTML = '<img src="/images/yaaniq.png" alt="YAANIQ"><span>Rehearsal<small>Test guide</small></span>'
  $('.brand').replaceWith(guide)
  guide.onclick = () => {
    popup('Participant guide', `<div id="guide-body">
      <p class="stage-note">Local rehearsal · Fictional accounts only. No real journeys, charging or transfers. Test records disappear when the server stops.</p>
      <ol>
        <li><strong>Host</strong> — Publish a fictional home in Host space. Leave out personal details. Accept a request for a future slot.</li>
        <li><strong>Driver</strong> — Use another browser profile. Book the listing in Explore and check My bookings for confirmation. Compare the estimate with the host.</li>
        <li><strong>Visit</strong> — During the slot, show the arrival code only to your test host. The host verifies it and finishes the simulated visit. Compare both summaries.</li>
        <li><strong>Issue</strong> — Use Report listing in My bookings. Check Alerts for the outcome. If access or the listing looks wrong, stop the test and tell the facilitator. No emergency dispatch or live support is available.</li>
      </ol>
      <label for="guide-step">Walkthrough step</label><select id="guide-step"><option>Booking</option><option>Check-in</option><option>Summary</option><option>Reporting</option></select>
      <label for="guide-result">Result</label><select id="guide-result"><option>Worked</option><option>Unclear</option><option>Blocked</option></select>
      <p>Read this note to the facilitator. Nothing is sent or saved.</p>
      <output aria-live="polite"></output></div>`, guide)
    const body = $('#guide-body')
    body.onchange = () => {
      body.querySelector('output').textContent = $('#guide-step').value + ' · ' + $('#guide-result').value
    }
    body.onchange()
  }
}

function auth(register = false, after = () => {}) {
  popup(register ? 'Create account' : 'Sign in', `<p>Local demo only. Use a test name and a unique demo password.</p>
  <form><label>Username<input name="name" required pattern="[a-zA-Z0-9_\\-]{3,24}" placeholder="3–24 letters, digits, _ or -"></label>
  <label>Password<input type="password" name="password" minlength="8" maxlength="128" placeholder="At least 8 characters" required></label>
  <button class="primary">${register ? 'Create account' : 'Sign in'}</button></form>
  <button type="button" id="switch">${register ? 'Already registered? Sign in' : 'New here? Create account'}</button>`)
  $('#switch').onclick = () => auth(!register, after)
  submit(async body => {
    await api('account/' + (register ? 'register' : 'login'), body)
    authEpoch++
    closeModal()
    await refresh()
    if (data?.user) after()
  })
}

function submit(fn) {
  $('dialog form').onsubmit = async e => {
    e.preventDefault()
    if (pending) return
    pending = true
    const btn = $('dialog form button.primary')
    if (btn) { btn.disabled = true; btn.setAttribute('aria-busy', 'true') }
    $('.error').textContent = ''
    try {
      await fn(Object.fromEntries(new FormData(e.target)))
    } catch (error) {
      if (e.target.isConnected) $('.error').textContent = error.message
    } finally {
      pending = false
      btn?.removeAttribute('aria-busy')
      if (btn && document.contains(btn)) btn.disabled = !!$('#quote-copy') && availabilityStale()
    }
  }
}

function dayWindow(s, dayIso) {
  if ((s.blackouts || []).includes(dayIso)) return { closed: true, reason: 'Host blackout date.' }
  const wd = weekdayIdx(dayIso)
  const entry = (s.schedule || []).find(d => d.weekday === wd)
  if (entry) {
    if (entry.closed) return { closed: true, reason: `Closed on ${DAYS[wd]}.` }
    return { closed: false, opens: entry.opens, closes: entry.closes }
  }
  return { closed: false, opens: s.opens, closes: s.closes }
}

function availableHours(s, day, duration) {
  const today = data.now.slice(0, 10), available = []
  const win = dayWindow(s, day)
  const bufMs = (s.buffer_minutes || 0) * 60000
  if (!win.closed && !s.unavailable) {
    for (let t = win.opens; t + duration <= win.closes; t++) {
      if (day === today && t <= +data.now.slice(11, 13)) continue
      const nStart = instantMs(day, t), nEnd = instantMs(day, t + duration) + bufMs
      const conflict = data.busy.some(b => {
        if (b.station !== s.id || (s.unit_id && b.unit_id !== s.unit_id)) return false
        const bStart = instantMs(b.day, b.start), bEnd = instantMs(b.day, b.end) + (b.buffer_minutes ?? (s.buffer_minutes || 0)) * 60000
        return bStart < nEnd && bEnd > nStart
      })
      if (!conflict) available.push([t, hour(t)])
    }
  }
  return available
}

function booking(s) {
  const specs = s.connectors.map(c => esc(c.plug) + ' · ' + c.kw + ' kW').join('<br>')
  const details = `<img class="hero" src="${photo(s)}" alt="">${reviewBadge(s)}<p>${data.areas[s.area]} · ${s.kind} charger · Demo listing · ${s.photo_revision ? 'Host photo' : 'Illustrative photo'}</p><div class="summary">${specs}<br>₹${s.price}/hr estimated<br>Default hours ${hour(s.opens)} – ${hour(s.closes)} IST${s.buffer_minutes ? ` · ${s.buffer_minutes} min turnaround buffer` : ''}</div>`
  const title = esc(s.title + s.unitLabel)
  function show(content) {
    const directions = s.public_point && data.area_points ? '<details id="directions"><summary>Directions to demo area</summary></details>' : ''
    popup(title, details + directions + content)
    const panel = $('#directions')
    if (panel) panel.ontoggle = () => {
      if (!panel.isConnected) return
      if (panel.open) routePanel(panel, s)
      else removePanel(panel)
    }
  }
  if (s.kind === 'Public' || s.mine) {
    return show(s.mine ? '<p>You manage this listing in Host space.</p>' : '<p>Public demo station. Reservations are available only for home chargers.</p>')
  }
  if (!data.user) {
    show('<button type="button" class="primary" id="login">Sign in to reserve</button>')
    $('#login').onclick = () => auth(false, () => {
      const same = matches.find(item => item.key === s.key)
      if (same && same.connectors.some(c => c.connector_id === s.connectors[0].connector_id)) booking(same)
      else notify('This charger is no longer available.')
    })
    return
  }
  const today = data.now.slice(0, 10)
  const dates = Array.from({ length: 8 }, (_, n) => {
    const day = new Date(Date.parse(today) + n * 86400000)
    return [day.toISOString().slice(0, 10), day.toLocaleDateString('en-IN', { weekday: 'short', day: 'numeric', month: 'short', timeZone: 'UTC' })]
  })
  const notice = s.instant ? '<p class="quote-note">Unattended example. You can reserve this charger, but simulated check-in is unavailable.</p>' : ''
  const connectorField = s.unit_id ? `<label>Connector<select name="connector">${options(s.connectors.map(c => [c.connector_id, c.plug + ' · ' + c.kw + ' kW']))}</select></label>` : ''
  show(notice + `<form>${connectorField}<label>Day<select name="day">${options(dates, slot.day || dates[1][0])}</select></label>
  <div class="pair"><label>Duration<select name="hours">${options([1, 2, 3, 4].map(i => [i, i + ' hr']), slot.hours || 1)}</select></label>
  <label>Start (IST)<select required name="start"></select></label></div>
  <p class="quote-note" id="quote-copy"></p>
  <button class="primary"></button></form>`)
  const f = $('dialog form'), fields = f.elements
  function slots() {
    const day = fields.day.value, duration = +fields.hours.value
    const win = dayWindow(s, day)
    const available = availableHours(s, day, duration).filter(([hour]) =>
      !s.starts || day !== slot.day || duration !== slot.hours || slot.time !== '' || s.starts.includes(hour))
    fields.start.innerHTML = options(available, fields.start.value) || `<option value="">${win.closed ? win.reason : 'No slots'}</option>`
    const total = duration * s.price
    $('#quote-copy').textContent = `Estimated cost ₹${total}. Arrange payment directly with the host outside YAANIQ.`
    $('dialog .primary').disabled = !available.length || availabilityStale()
    updateFreshness()
    $('dialog .primary').textContent = (s.instant ? 'Confirm booking' : 'Request host approval') + ' · Est. ₹' + total
  }
  fields.hours.onchange = fields.day.onchange = slots
  slots()
  if (slot.time && [...fields.start.options].some(o => o.value === slot.time)) fields.start.value = slot.time
  submit(async b => {
    if (availabilityStale()) throw Error('Close and refresh availability before booking.')
    const ids = s.unit_id ? {unit_id: s.unit_id, connector_id: b.connector} : {}
    let result
    try {
      result = await api('bookings', { ...ids, station: s.id, day: b.day, start: +b.start, hours: +b.hours })
    } catch (error) {
      if (error.status !== 409) throw error
      closeModal()
      await refresh()
      notify('Availability changed. Choose a new slot.')
      return
    }
    closeModal()
    bookingTab = 'All'
    location.hash = 'bookings'
    await refresh()
    notify(result.status === 'Requested' ? 'Request sent. Check My bookings for host approval.' : 'Booking confirmed')
  })
}

function bindStationPhoto(s) {
  const input = $('#station-photo'), preview = $('#photo-preview'), remove = $('#remove-photo')
  const error = $('dialog .error')
  let value
  function show(src) {
    preview.hidden = remove.hidden = !src
    if (src) preview.src = src
    else preview.removeAttribute('src')
  }
  function reset(message = '') {
    input.value = ''
    value = undefined
    error.textContent = message
    show(s?.photo_revision ? photo(s) : '')
  }
  reset()
  remove.onclick = () => {
    reset()
    if (s?.photo_revision) value = null
    show('')
  }
  input.onchange = () => {
    const file = input.files[0]
    if (!file) return reset()
    if (!['image/jpeg','image/png','image/webp'].includes(file.type) || file.size > 5 * 1024 ** 2)
      return reset('Choose a JPEG, PNG or WebP up to 5 MB.')
    value = undefined
    const reader = new FileReader()
    reader.onload = async () => {
      const image = new Image()
      image.src = reader.result
      try {
        await image.decode()
        if (input.files[0] !== file) return
        if (image.naturalWidth * image.naturalHeight > 20000000)
          return reset('Choose a photo up to 20 megapixels.')
        value = reader.result.split(',')[1]
        show(reader.result)
        error.textContent = ''
      } catch {
        if (input.files[0] === file) reset('Could not read this photo. Choose another.')
      }
    }
    reader.onerror = () => { if (input.files[0] === file) reset('Could not read this photo.') }
    reader.readAsDataURL(file)
  }
  return body => {
    if (input.files.length && !value) throw Error('Please wait for the photo preview.')
    if (value !== undefined) body.photo = value
  }
}

function stationFormFields(s = null) {
  const areaOpts = data.areas.map((a, i) => [i, a])
  const bufferVal = s ? (s.buffer_minutes || 0) : 0
  return `<label>Listing name<input name="title" autocomplete="off" placeholder="Fictional name only" required minlength="3" maxlength="50" value="${esc(s ? s.title : '')}"></label>
  <div class="photo-field">
    <label>Station photo (optional)<input id="station-photo" type="file" accept="image/jpeg,image/png,image/webp" aria-describedby="photo-help"></label>
    <small id="photo-help">Public on your listing. Use a demo photo without faces, plates or addresses. JPEG, PNG or WebP · 5 MB max.</small>
    <img id="photo-preview" alt="Station photo preview" hidden>
    <button type="button" id="remove-photo" hidden>Remove photo</button>
  </div>
  <label>Neighbourhood<select name="area">${options(areaOpts, s ? s.area : 0)}</select></label>
  ${data.area_points ? '<details id="host-pin"><summary>Choose neighbourhood on map</summary></details>' : ''}
  <div class="pair"><label>Connector<select name="plug">${options([['Type 2', 'Type 2'], ['CCS2', 'CCS2']], s ? s.plug : 'Type 2')}</select></label>
  <label>Power (kW)<input name="kw" type="number" min="0.1" max="350" step=".1" required value="${s ? s.kw : 7.4}"></label></div>
  <div class="pair"><label>Hourly estimate (₹)<input name="price" type="number" min="1" max="5000" required value="${s ? s.price : 60}"></label>
  <label>Buffer between bookings<select name="buffer_minutes">${options([[0, '0 min'], [15, '15 min'], [30, '30 min']], bufferVal)}</select></label></div>
  <div class="pair">${['opens', 'closes'].map((k, i) => `<label>${i ? 'Closes' : 'Opens'} (IST)<select name="${k}">${options(Array.from({ length: 24 }, (_, n) => [n + i, hour(n + i)]), s ? s[k] : (i ? 22 : 7))}</select></label>`).join('')}</div>`
}

function publish(trigger) {
  popup('List a home charger', `<p>Use fictional details only. Leave out street addresses.</p><form>${stationFormFields()}
  <button class="primary">Publish listing</button></form>`, trigger)
  bindHostPin()
  const attach = bindStationPhoto()
  submit(async b => {
    attach(b)
    for (const k of ['area', 'kw', 'price', 'opens', 'closes', 'buffer_minutes']) b[k] = +b[k]
    await api('stations', b)
    closeModal()
    await refresh()
    notify('Listing published')
  })
}

function editListing(s, trigger) {
  popup(`Edit ${esc(s.title)}`, `<p>Price changes apply only to future quotes. Custom weekday overrides stay intact unless reset.</p><form>${stationFormFields(s)}
  <label class="sched-closed reset-check"><input type="checkbox" name="reset_schedule"> Reset custom weekday hours to these defaults</label>
  <button class="primary">Save changes</button></form>`, trigger)
  bindHostPin()
  const attach = bindStationPhoto(s)
  if (s.units && (s.units.length !== 1 || s.units[0].connectors.length !== 1)) {
    for (const name of ['plug','kw','buffer_minutes']) $('dialog form').elements[name].closest('label').hidden = true
  }
  submit(async b => {
    const patch = {}
    attach(patch)
    if (b.title !== s.title) patch.title = b.title
    if (+b.area !== s.area) patch.area = +b.area
    if (b.plug !== s.plug) patch.plug = b.plug
    if (+b.kw !== s.kw) patch.kw = +b.kw
    if (+b.price !== s.price) patch.price = +b.price
    if (+b.opens !== s.opens) patch.opens = +b.opens
    if (+b.closes !== s.closes) patch.closes = +b.closes
    if (+b.buffer_minutes !== (s.buffer_minutes || 0)) patch.buffer_minutes = +b.buffer_minutes
    if (b.reset_schedule === 'on') patch.reset_schedule = true
    await api('stations/' + s.id, patch, 'PATCH')
    closeModal()
    await refresh()
    notify('Listing updated')
  })
}

function editSchedule(s, trigger) {
  const sched = DAYS.map((label, wd) => {
    const existing = (s.schedule || []).find(d => d.weekday === wd) || { weekday: wd, opens: s.opens, closes: s.closes, closed: false }
    return `<div class="sched-row">
      <span class="sched-day">${label}</span>
      <select name="opens_${wd}" aria-label="${label} opens">${options(Array.from({ length: 24 }, (_, n) => [n, hour(n)]), existing.opens)}</select>
      <select name="closes_${wd}" aria-label="${label} closes">${options(Array.from({ length: 24 }, (_, n) => [n + 1, hour(n + 1)]), existing.closes)}</select>
      <label class="sched-closed"><input type="checkbox" aria-label="${label} closed" name="closed_${wd}" ${existing.closed ? 'checked' : ''}> Closed</label>
    </div>`
  }).join('')
  popup(`Weekly schedule · ${esc(s.title)}`, `<form>${sched}
  <label>Blackout dates (YYYY-MM-DD, comma-separated)<input name="blackouts" placeholder="e.g. 2026-12-25, 2026-12-26" value="${esc((s.blackouts || []).join(', '))}"></label>
  <button class="primary">Save schedule</button></form>`, trigger)
  submit(async b => {
    const days = DAYS.map((_, wd) => ({
      weekday: wd,
      opens: +b['opens_' + wd],
      closes: +b['closes_' + wd],
      closed: b['closed_' + wd] === 'on'
    }))
    const blackouts = (b.blackouts || '').split(',').map(x => x.trim()).filter(Boolean)
    await api(`stations/${s.id}/schedule`, { days, blackouts }, 'PUT')
    closeModal()
    await refresh()
    notify('Schedule updated')
  })
}

function dashboard() {
  if (page === 'operations') return operations()
  if (page === 'reviews') return listingReviews()
  if (page === 'alerts') {
    const notes = data.notifications || []
    main.innerHTML = `<section class="dash" aria-label="In-app alerts"><div class="city">${icon('pin')} Pune demo</div><h1>Alerts</h1>
    ${!data.user ? '<p>Sign in to view your notifications.</p><button type="button" class="primary" id="enter">Sign in</button>' :
      `<div class="dash-bar"><p>Reservation updates appear here automatically.</p>${notes.some(n => !n.read_at) ? '<button type="button" data-action="notifications/read-all">Mark all read</button>' : ''}</div>` +
      (notes.map(n => `<article class="${n.read_at ? 'read' : 'unread'}"><div><small>${esc(n.created_at.slice(0, 16).replace('T', ' '))} IST · ${n.read_at ? 'Read' : 'Unread'}</small><p>${esc(n.message)}</p>${data.bookings.some(b => b.id === n.booking_id) ? `<button data-booking="${n.booking_id}">View booking</button>` : ''}</div>${n.read_at ? '' : `<button type="button" data-action="notifications/${n.id}/read">Mark read</button>`}</article>`).join('') || '<p class="blank">No notifications yet. Booking requests and replies will appear here.</p>')}
    </section>`
    if ($('#enter')) $('#enter').onclick = e => { lastTrigger = e.currentTarget; auth() }
    return
  }

  const host = page === 'host', listings = data.stations.filter(s => s.mine)
  const bookings = data.bookings.filter(b => !!b.hosting === host)
  const action = (path, label) => `<button type="button" data-action="${path}">${label}</button>`
  const tabs = host ? ['Overview','My charging stations','Booking requests','Availability','Active sessions','History'] :
    ['All','Upcoming','Active','History']
  const tab = host ? hostTab : bookingTab
  const isUpcoming = b => ['Requested','Confirmed'].includes(b.status)
  const shown = bookings.filter(b => {
    if (tab === 'History') return !isUpcoming(b) && b.status !== 'Active'
    if (tab.startsWith('Active')) return b.status === 'Active'
    if (tab === 'Upcoming' || tab === 'Booking requests') return isUpcoming(b)
    return true
  })
  const emptyBookings = ({
    History: 'No past reservations yet. Finished, cancelled and expired bookings will appear here.',
    'Active sessions': 'No simulated visits in progress. Check in a confirmed driver to begin.',
    Active: 'No simulated visits in progress. Check your upcoming reservations before arrival.',
    'Booking requests': 'No upcoming requests. Drivers can request time at your published stations.',
    Upcoming: 'No upcoming reservations.'
  })[tab] || (host ? 'No reservations yet. New requests appear here when a driver chooses your station.' : 'No reservations yet.')
  const showStations = host && ['Overview','My charging stations','Availability'].includes(tab)
  const showBookings = !host || tab === 'Overview' || !showStations
  const title = host ? 'Host space' : 'My bookings'
  main.innerHTML = `<section class="dash ${host && data.user ? 'host' : ''}" aria-label="${title}">
  ${data.user ? `<div class="tabs">${tabs.map(t => `<button data-tab="${t}" aria-pressed="${t === tab}">${t}</button>`).join('')}</div>` : ''}
  <div class="workspace"><div class="city">${icon('pin')} Pune, Maharashtra</div>
  <div class="dash-bar"><h1>${host && data.user && tab !== 'Overview' ? tab : title}</h1>
  ${showStations && data.user ? '<button type="button" class="primary" id="publish">+ List a charger</button>' : ''}</div>
  ${!data.user ? '<p>Sign in to ' + (host ? 'list a charger, set your hours and manage requests' : 'track your reservations and simulated visits') + '.</p><button type="button" class="primary" id="enter">Sign in</button>' :
    (tab === 'Overview' ? `<div class="metrics">${[['Listed chargers',listings.filter(s=>s.enabled && !s.holds?.length).length],['Pending requests',bookings.filter(b=>b.status === 'Requested').length],['Active sessions',bookings.filter(b=>b.status === 'Active').length]].map(([label,n]) => `<div>${label}<b>${n}</b></div>`).join('')}</div>` : '') +
    (showStations ? `<h2>Charging stations</h2>` + (listings.map(s => `<article><img class="thumb" alt="" src="${photo(s)}"><div><strong>${esc(s.title)}</strong>${reviewBadge(s)}<p>${data.areas[s.area]} · ₹${s.price}/hr est. · ${s.holds?.length ? (s.enabled ? 'Suspended' : 'Paused and suspended') : (s.enabled ? 'Listed' : 'Paused')} · ${hour(s.opens)}–${hour(s.closes)} IST</p>${holdSummary(s)}</div>
    <div class="actions"><button data-edit="${s.id}">Edit</button><button data-review="${s.id}">Listing review</button><button data-schedule="${s.id}">Schedule</button>${data.unit_editor ? `<button data-units="${s.id}">Units (${s.units.length})</button>` : ''}${data.demo_arrivals ? `<button data-entrance="${s.id}">Demo entrance</button>` : ''}${action('stations/' + s.id + '/' + (s.enabled ? 'pause' : 'resume'), s.enabled ? 'Pause' : 'Resume')}<button data-archive="${s.id}">Archive</button></div></article>`).join('') || '<p class="blank">No stations yet. Choose “List a charger” above to set your hours and hourly rate.</p>') : '') +
    (showBookings ? `<h2>Reservations</h2><p class="quote-note">Visits are simulated. Estimated costs only. Arrange payment directly with the host outside YAANIQ.</p>` +
    (shown.map(visitCard).join('') || `<p class="blank">${emptyBookings}${host ? '' : ' <a href="#explore">Find a charger</a> to plan a visit.'}</p>`) : '')}
  </div></section>`
  updateTimers()
  if ($('#enter')) $('#enter').onclick = e => { lastTrigger = e.currentTarget; auth() }
  if ($('#publish')) $('#publish').onclick = e => publish(e.currentTarget)
}

document.onclick = async e => {
  const b = e.target.closest('button'); if (!b || pending) return
  const d = b.dataset
  try {
    if ('close' in d) closeModal()
    if (b.id === 'account') {
      if (!data?.user) { lastTrigger = b; return auth(false) }
      const staff = reviewMenu(data.staff_roles)
      popup(esc(data.user), staff + '<button type="button" class="primary" data-action="logout">Sign out</button>', b)
    }
    if (d.booking) {
      const booking = data.bookings.find(item => item.id === +d.booking)
      if (!booking) return
      hostTab = 'Overview'
      bookingTab = 'All'
      location.hash = booking.hosting ? 'host' : 'bookings'
      window.addEventListener('hashchange', () => {
        const card = $('#booking-' + booking.id)
        card?.focus()
        card?.scrollIntoView({block: 'center'})
      }, {once: true})
    }
    if (b.id === 'open-operations') {
      closeModal()
      location.hash = 'operations'
    }
    if (b.id === 'open-reviews') {
      closeModal()
      location.hash = 'reviews'
    }
    if (d.review) return await hostReview(b)
    if (d.inspect) return await openListingReview(b)
    if (d.correct) return submitCorrection(b)
    if (d.report) return reportListing(b)
    if (d.case) return await viewCase(b)
    if (d.visit) return await visitAction(b)
    if (d.tab) {
      if (page === 'host') hostTab = d.tab
      else bookingTab = d.tab
      renderKeepingFocus()
    }
    if (d.kind) { kind = d.kind; renderKeepingFocus() }
    if (d.spot) {
      const item = matches.find(s => s.key === d.spot)
      if (!item || searchRequest) return
      if (!b.classList.contains('preview')) highlightUnit(item.key)
      centerMap(item.area)
      if (b.classList.contains('pin') && matchMedia('(min-width:721px)').matches) {
        $('.spot.chosen')?.scrollIntoView({block:'nearest'})
      }
      lastTrigger = b
      booking(item)
    }
    if (d.units) editUnits(station(+d.units), b)
    if (d.entrance) editEntrance(station(+d.entrance), b)
    if (d.edit) { const s = station(+d.edit); if (s) editListing(s, b) }
    if (d.schedule) { const s = station(+d.schedule); if (s) editSchedule(s, b) }
    if (d.archive) {
      if (!confirm('Archive this listing? Active or pending bookings must be resolved first.')) return
      pending = true; await api('stations/' + d.archive, undefined, 'DELETE'); await refresh(); notify('Listing archived')
    }
    if (d.action) {
      if (d.action.endsWith('/cancel') && !confirm('Cancel this reservation?')) return
      pending = true
      await api(d.action, {})
      const success = {accept:'Booking confirmed', decline:'Request declined', cancel:'Reservation cancelled', pause:'Listing paused', resume:'Listing visible again', logout:'Signed out', 'read-all':'All alerts marked as read'}
      const message = success[d.action.split('/').pop()]
      if (message) notify(message)
      closeModal()
      if (d.action === 'logout') {
        authEpoch++
        query = ''
        clearNearby()
        disposeMap()
        data = null
        main.replaceChildren()
        modal.replaceChildren()
        $('#account').textContent = 'Sign in'
        $('#account').disabled = true
        $('#nav-alerts').textContent = 'Alerts'
      }
      await refresh()
    }
  } catch (err) {
    notify(err.message); await refresh()
  } finally {
    pending = false
  }
}

modal.addEventListener('cancel', e => {
  e.preventDefault()
  if (!pending) closeModal()
})

$('.skip').onclick = e => {
  e.preventDefault()
  const target = main.querySelector('.top, h1') || main
  target.tabIndex = -1
  target.focus()
}
window.onhashchange = () => {
  clearOperations()
  if (modal.open) closeModal()
  render()
  window.scrollTo(0, 0)
  const target = main.querySelector('.top, h1')
  if (target) {
    target.tabIndex = -1
    target.focus({preventScroll:true})
  }
}
window.addEventListener('pagehide', () => {
  clearOperations()
  if (stopEntrance || $('#arrival') || $('#directions') || $('#host-pin')) closeModal()
  clearNearby()
  query = ''
  disposeMap()
})
window.addEventListener('pageshow', event => {
  if (event.persisted) {
    main.replaceChildren()
    refresh()
  }
})
window.onfocus = () => { if (data) refresh(true) }
setInterval(() => refresh(true), 20000)
window.addEventListener('DOMContentLoaded', () => refresh())
