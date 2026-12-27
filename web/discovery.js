// Percentage positions are only used for the offline illustration.
const areaPositions = [[47, 56], [72, 37], [28, 43], [79, 15], [46, 22], [84, 71], [16, 64], [35, 84]]
let matches = []
let checkedAt = 0
const staleAfter = 60000
const availabilityStale = () => searchFailed || !!searchRequest || !reconnect.hidden || Date.now() - checkedAt >= staleAfter

function updateFreshness() {
  const age = Math.max(0, Math.floor((Date.now() - checkedAt) / 1000))
  const stale = availabilityStale()
  const label = $('#freshness')
  if (label) {
    label.classList.toggle('stale', stale)
    label.textContent = searchRequest ? 'Checking…' : stale ? 'Availability out of date' : 'Checked ' + (age ? age + 's ago' : 'just now')
  }
  if (stale && $('#quote-copy')) {
    $('dialog .primary').disabled = true
    $('dialog .error').textContent = 'Availability may have changed. Close and refresh before booking.'
  }
}
setInterval(updateFreshness, 1000)

function matchingUnits() {
  return data.stations.flatMap(site => {
    if (!site.enabled || site.holds?.length || (kind !== 'All' && site.kind !== kind) ||
        (filters.price && site.price > +filters.price) ||
        (filters.mode && (site.kind !== 'Home' || !!site.instant !== (filters.mode === 'instant'))) ||
        !(site.title + ' ' + data.areas[site.area]).toLowerCase().includes(query.trim().toLowerCase())) return []

    // SQLite exposes one implicit unit. Keep its original numeric station key.
    const units = site.units ?? [{connectors: [{plug: site.plug, kw: site.kw}]}]
    return units.flatMap((unit, index) => {
      const connectors = unit.connectors.filter(c => (!plug || c.plug === plug) && (!filters.power || c.kw >= +filters.power))
      if (!connectors.length) return []
      const kw = Math.max(...connectors.map(c => c.kw))
      const item = {...site, ...unit, connectors, kw, key: unit.unit_id ?? String(site.id),
        plug: connectors.map(c => c.plug).join(' / '),
        unitLabel: units.length > 1 ? ' · Unit ' + (index + 1) : ''}
      if (slot.day && !availableHours(item, slot.day, slot.hours).some(([h]) => slot.time === '' || h === +slot.time)) return []
      return [item]
    })
  })
}

const view = {zoom: 1, x: 0, y: 0}
const clamp = (n, min, max) => Math.max(min, Math.min(n, max))

function positionMap() {
  const edge = (view.zoom - 1) * 50
  view.x = clamp(view.x, -edge, edge)
  view.y = clamp(view.y, -edge, edge)
  $('#canvas').style.transform = `translate(${view.x}%,${view.y}%) scale(${view.zoom})`
  $('#pins').style.setProperty('--inverse', 1 / view.zoom)
  $('[data-zoom="-1"]').disabled = view.zoom === 1
  $('[data-zoom="1"]').disabled = view.zoom === 3
}

function centerMap(area) {
  if (streetMap) {
    const point = matches.find(s => s.area === area)?.public_point
    if (!point) return
    const clustered = document.querySelector('#pins .clustered[data-area="' + area + '"]')
    const zoom = streetMap.getZoom()
    streetMap.easeTo({center:[point.lon, point.lat], zoom:clustered ? Math.max(zoom,14) : zoom, duration:250})
    return
  }
  const [x,y] = areaPositions[area] || [50,50]
  view.x = (50 - x) * view.zoom
  view.y = (50 - y) * view.zoom
  positionMap()
}

function mapControls() {
  const map = $('#map'), canvas = $('#canvas'), image = $('#base-map')
  const fallback = $('#map-fallback')
  function illustration() {
    const retrying = fallback.contains(document.activeElement)
    map.dataset.state = 'loading'
    image.onload = () => {
      map.dataset.state = 'ready'
      if (retrying && document.activeElement === document.body) canvas.focus({preventScroll:true})
    }
    image.onerror = () => { map.dataset.state = 'failed' }
    image.src = '/pune.svg'
  }
  $('#retry-map').onclick = $('#retry-tiles').onclick = () => loadStreetMap(illustration)
  loadStreetMap(illustration)
  map.querySelectorAll('[data-zoom]').forEach(button => {
    button.onclick = () => {
      if (streetMap) {
        streetMap.zoomTo(streetMap.getZoom() + Number(button.dataset.zoom), {duration:220})
        return
      }
      view.zoom = clamp(view.zoom + Number(button.dataset.zoom) * 0.5, 1, 3)
      centerMap(matches.find(s => s.key === selected)?.area)
    }
  })
  $('#fit-map').onclick = () => {
    if (streetMap) return fitChargers()
    view.zoom = 1
    positionMap()
  }
  canvas.onkeydown = event => {
    const delta = {ArrowUp:[0,10], ArrowDown:[0,-10], ArrowLeft:[10,0], ArrowRight:[-10,0]}[event.key]
    if (streetMap || !delta) return
    event.preventDefault()
    view.x += delta[0]
    view.y += delta[1]
    positionMap()
  }
  let drag
  canvas.onpointerdown = e => {
    if (streetMap || view.zoom === 1 || e.button !== 0 || e.target.closest('button')) return
    drag = {x:e.clientX, y:e.clientY, left:view.x, top:view.y}
    canvas.setPointerCapture(e.pointerId)
  }
  canvas.onpointermove = e => {
    if (!drag || !canvas.hasPointerCapture(e.pointerId)) return
    view.x = drag.left + 100 * (e.clientX - drag.x) / map.clientWidth
    view.y = drag.top + 100 * (e.clientY - drag.y) / map.clientHeight
    positionMap()
  }
  canvas.onlostpointercapture = () => { drag = null }
  $('#pins').onfocusin = e => {
    const group = e.target.closest('[data-area]')
    if (group && (streetMap || view.zoom > 1) && e.target.matches('.pin:focus-visible')) centerMap(+group.dataset.area)
  }
}

function drawPins() {
  const groups = new Map()
  for (const item of matches) {
    if (!areaPositions[item.area]) continue
    if (!groups.has(item.area)) groups.set(item.area, [])
    groups.get(item.area).push(item)
  }
  $('#pins').innerHTML = [...groups].map(([area, items]) => {
    const [x,y] = areaPositions[area]
    const pins = items.map(s => `<button type="button" data-spot="${esc(s.key)}" aria-label="${esc(s.title + s.unitLabel)}, ₹${s.price} per hour estimated" class="pin ${s.kind}">${icon('bolt')}₹${s.price}${s.unitLabel ? esc(s.unitLabel) : ''}</button>`).join('')
    return `<div class="pin-group" data-area="${area}" role="group" aria-label="${esc(data.areas[area])}" style="left:${x}%;top:${y}%">${pins}</div>`
  }).join('')
  if (streetMap) updateStreetPins()
  else positionMap()
  highlightUnit(selected)
}

function highlightUnit(key) {
  selected = key
  const current = matches.find(s => s.key === key)
  document.querySelectorAll('#list [data-spot], #pins [data-spot]').forEach(el => {
    const active = el.dataset.spot === key
    el.classList.toggle('chosen', active)
    el.setAttribute('aria-current', String(active))
  })
  $('#preview').innerHTML = current ? `<button class="preview" data-spot="${esc(current.key)}"><img class="thumb" src="${photo(current)}" alt=""><span><strong>${esc(current.title + current.unitLabel)}</strong><small>${esc(data.areas[current.area])} · ${current.kw} kW</small>View details →</span></button>` : ''
}

let searchRequest = null, searchFailed = false

function remoteSearch() {
  return data?.discovery && (slot.day || filters.area || filters.power || filters.price)
}

async function results() {
  searchRequest?.abort()
  searchRequest = null
  searchFailed = false
  const status = $('#search-state')
  $('#list').removeAttribute('aria-busy')
  status.textContent = ''
  if (!remoteSearch()) return drawResults(matchingUnits())

  const request = new AbortController()
  searchRequest = request
  $('#list').setAttribute('aria-busy','true')
  status.textContent = 'Checking availability…'
  updateFreshness()
  const params = new URLSearchParams()
  const values = {area:filters.area, radius_km:filters.radius, plug, min_kw:filters.power,
    max_price:filters.price, day:slot.day, start:slot.time, hours:slot.hours}
  for (const [key,value] of Object.entries(values)) {
    if (value !== undefined && value !== '') params.set(key, value)
  }
  try {
    const snapshot = await api('discovery?' + params, undefined, 'GET', request.signal)
    if (request !== searchRequest || !status.isConnected) return
    const byUnit = new Map(snapshot.items.map(item => [item.unit_id || String(item.station),item]))
    const items = matchingUnits().filter(item => byUnit.has(item.key))
    for (const item of items) {
      const result = byUnit.get(item.key)
      item.public_point = result.public_point
      item.distance = result.distance_km
      item.starts = result.starts
      item.reviewed = result.reviewed
    }
    if (filters.radius && !sort) items.sort((a,b) => a.distance - b.distance)
    status.textContent = filters.radius ? 'Approximate distances from ' + data.areas[filters.area] + ' · Demo locations' : ''
    searchRequest = null
    checkedAt = Date.now()
    drawResults(items)
  } catch (error) {
    if (request !== searchRequest || !status.isConnected) return
    searchRequest = null
    searchFailed = true
    status.textContent = 'Search unavailable. Check your filters or refresh availability.'
    updateFreshness()
  } finally {
    if (status.isConnected && !searchRequest) $('#list').removeAttribute('aria-busy')
  }
}
