// Search, host pin selection and driving previews share one local OSM extract.
const osmCredit = '<a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener noreferrer">© OpenStreetMap contributors</a> · <a href="/data/README.md" target="_blank" rel="noopener">ODbL data</a>'
const toXY = point => [point.lon, point.lat]
let listSequence = 0

function suggestPlaces(input, choose) {
  const list = document.createElement('div')
  list.className = 'suggestions'
  list.id = 'places-' + ++listSequence
  list.setAttribute('role', 'listbox')
  list.setAttribute('aria-label', 'Pune places')
  input.after(list)
  input.autocomplete = 'off'
  input.setAttribute('aria-autocomplete','list')
  input.setAttribute('aria-controls', list.id)
  let active, items, timer, generation = 0
  function hide() {
    clearTimeout(timer)
    generation++
    active = -1
    items = []
    list.hidden = true
    input.removeAttribute('aria-activedescendant')
    input.setAttribute('aria-expanded','false')
  }
  hide()
  function pick(index) {
    const place = items[index]
    hide()
    if (place) choose(place)
  }
  input.addEventListener('blur', hide)
  list.onmousedown = e => e.preventDefault()
  list.onclick = e => {
    const option = e.target.closest('[data-place]')
    if (option) pick(+option.dataset.place)
  }
  input.addEventListener('input', () => {
    hide()
    const value = input.value.trim(), token = generation
    if (value.length < 2) return
    timer = setTimeout(async () => {
      try {
        const index = await loadPune()
        if (!input.isConnected || token !== generation) return
        items = index.suggest(value)
        if (!items.length) return
        list.innerHTML = items.map((place,i) =>
          `<div role="option" aria-selected="false" id="${list.id}-${i}" data-place="${i}">
          <b>${esc(place.name)}</b><small>${esc(place.address || 'Pune')}</small></div>`).join('') +
          '<small>© OpenStreetMap contributors · ODbL</small>'
      } catch {
        if (!input.isConnected || token !== generation) return
        list.innerHTML = '<small>Place search unavailable. Try a neighbourhood.</small>'
      }
      list.hidden = false
      input.setAttribute('aria-expanded','true')
    },150)
  })
  input.addEventListener('keydown', e => {
    if (e.key === 'Enter' && input.closest('form')) e.preventDefault()
    if (list.hidden) return
    if (e.key === 'Escape') { e.preventDefault(); hide(); return }
    if (!items.length) return
    if (e.key === 'Enter') {
      e.preventDefault()
      pick(active < 0 ? 0 : active)
    }
    if (!['ArrowDown','ArrowUp'].includes(e.key)) return
    e.preventDefault()
    active = e.key === 'ArrowDown' ? (active+1)%items.length : (active<=0 ? items.length : active)-1
    for (const el of list.querySelectorAll('[data-place]')) el.setAttribute('aria-selected', String(+el.dataset.place === active))
    input.setAttribute('aria-activedescendant',list.id + '-' + active)
    list.children[active].scrollIntoView({block:'nearest'})
  })
}

let detailMap, detailTimeout
function disposeDetailMap() {
  clearTimeout(detailTimeout)
  const old = detailMap
  detailMap = null
  old?.remove()
}

function removePanel(panel) {
  disposeDetailMap()
  const area = panel.closest('form')?.elements.area
  if (area) area.onchange = null
  panel.querySelector('.navigation')?.remove()
}

function makeDetailMap(box, center, offline) {
  disposeDetailMap()
  let map
  function fail() {
    if (!box.isConnected || (map && map !== detailMap)) return
    disposeDetailMap()
    offline()
  }
  if (data.staging || !window.maplibregl) { fail(); return }
  try {
    map = new maplibregl.Map({...streetOptions, container:box, center, zoom:11.5,
      attributionControl:true, scrollZoom:false})
    detailMap = map
    map.addControl(new maplibregl.NavigationControl({showCompass:false}))
    map.on('error', () => queueMicrotask(fail))
    map.on('webglcontextlost', () => queueMicrotask(fail))
    detailTimeout = setTimeout(fail,15000)
    map.once('load', () => { if (map === detailMap) clearTimeout(detailTimeout) })
    return map
  } catch { fail() }
}

function panelBody(panel, html) {
  removePanel(panel)
  panel.insertAdjacentHTML('beforeend', '<div class="navigation">' + html + '<small>' + osmCredit + '</small></div>')
  panel.scrollIntoView({block:'nearest'})
  return panel.querySelector('.navigation')
}

function bindHostPin() {
  const panel = $('#host-pin')
  if (!panel) return
  panel.ontoggle = async () => {
    if (!panel.isConnected) return
    if (!panel.open) return removePanel(panel)
    const body = panelBody(panel, `
      <p>${data.staging ? 'Search for a demo area.' : 'Search, tap the map or drag the pin.'} Only the nearest supported demo neighbourhood is saved. Leave out private addresses. ${data.staging ? 'Local preview only.' : 'OpenFreeMap sees the area in view.'}</p>
      <div class="place-field"><input disabled aria-label="Find a public place" placeholder="Street or public landmark"></div>
      <div class="detail-map"></div><p role="status">Loading streets…</p>`)
    const area = panel.closest('form').elements.area
    const box = body.querySelector('.detail-map'), status = body.querySelector('[role=status]')
    let index
    try { index = await loadPune() } catch {
      status.textContent = 'Street lookup unavailable. Choose a neighbourhood above.'
      box.hidden = true
      return
    }
    if (!body.isConnected) return
    const initial = toXY(data.area_points[area.value])
    const map = makeDetailMap(box, initial, () => { box.hidden = true })
    const marker = map && new maplibregl.Marker({draggable:true,color:'#007568'}).setLngLat(initial).addTo(map)
    function select(point, fromArea = false) {
      if (map && map === detailMap) marker.setLngLat(point)
      const points = data.area_points.map(p => puneMetres(point, toXY(p)))
      const closest = points.indexOf(Math.min(...points))
      if (!index.covers(point) || points[closest] > 5000) {
        status.textContent = 'Outside the supported area. Listing remains in ' + data.areas[area.value] + '.'
        return
      }
      if (!fromArea) area.value = String(closest)
      const street = index.reverse(point)
      status.textContent = (street ? 'Near ' + street + ' · ' : '') + 'Listing area: ' + data.areas[area.value]
    }
    function move(point, fromArea) {
      if (map && map === detailMap) map.easeTo({center:point, duration:200})
      select(point, fromArea)
    }
    const input = body.querySelector('input')
    input.disabled = false
    area.onchange = () => {
      input.value = ''
      if (body.isConnected) move(toXY(data.area_points[area.value]),true)
    }
    if (map) {
      const drop = point => {
        input.value = ''
        select(point)
      }
      map.on('click', e => drop(e.lngLat.toArray()))
      marker.on('dragend', () => drop(marker.getLngLat().toArray()))
    }
    suggestPlaces(input, place => {
      input.value = place.name
      move(place.point)
    })
    select(initial,true)
  }
}

function routePanel(panel, station) {
  const choices = data.areas.map((name,i) => [i,name])
  if (nearby) choices.unshift(['nearby', nearby.label || 'My approximate location'])
  const body = panelBody(panel, `
    <p>Preview a drive to the public demo point in <strong>${esc(data.areas[station.area])}</strong>. This is not a charger address. ${data.staging ? 'Local preview only.' : 'OpenFreeMap sees the area in view.'}</p>
    <label>Start from<select aria-label="Route start">${options([['','Choose a starting area'], ...choices], nearby ? 'nearby' : '')}</select></label>
    <div class="place-field"><input aria-label="Search route start" placeholder="Or search a street or landmark"></div>
    <div class="route-result" role="status"></div>`)
  const select = body.querySelector('select'), input = body.querySelector('input')
  const result = body.querySelector('.route-result')
  let version = 0
  async function preview(point) {
    disposeDetailMap()
    const token = ++version
    result.textContent = point ? 'Finding a route…' : ''
    if (!point) return
    try {
      const index = await loadPune()
      if (!body.isConnected || token !== version) return
      const trip = index.route(point, toXY(station.public_point))
      if (!trip) {
        result.textContent = 'No connected driving route in this Pune extract. Try another starting point.'
        return
      }
      if (!trip.metres) {
        result.textContent = 'Start and destination share the same demo road point.'
        return
      }
      showTrip(result, trip)
    } catch {
      result.textContent = 'Route unavailable. Check your connection and try another start.'
    }
  }
  select.onchange = () => {
    input.value = ''
    const start = select.value === 'nearby' ? nearby : data.area_points[select.value]
    preview(start && toXY(start))
  }
  input.oninput = () => {
    select.value = ''
    preview(null)
  }
  suggestPlaces(input, place => {
    input.value = place.name
    select.value = ''
    preview(place.point)
  })
  if (nearby) preview(toXY(nearby))
}

function showTrip(result, trip) {
  const minutes = Math.max(1,Math.round(trip.seconds/60))
  const eta = new Date(Date.now() + clockOffset + minutes * 60000).toLocaleTimeString('en-IN',
    {timeZone:'Asia/Kolkata',hour:'2-digit',minute:'2-digit',hourCycle:'h23'})
  const distance = m => m < 1000 ? Math.round(m) + ' m' : (m/1000).toFixed(1) + ' km'
  result.innerHTML = `<div class="trip-stats"><b>${distance(trip.metres)}</b> · About ${minutes} min by car · ETA ${eta} IST</div>
    <div class="detail-map"></div>
    <div class="leg-controls">
      <button type="button" class="previous-leg" aria-label="Previous road" disabled>←</button>
      <button type="button" class="next-leg">Preview route →</button>
    </div>
    <div class="leg-info"></div>
    <small>Road estimates between nearby road points. No live traffic. Demo only, unsuitable for turn-by-turn guidance.</small>
    <details><summary>Roads on this route</summary><ol>${trip.legs.map(leg =>
      `<li>${esc(leg.name)} <small>${distance(leg.metres)}</small></li>`).join('')}</ol></details>`
  const box = result.querySelector('.detail-map')
  let current = -1
  const previous = result.querySelector('.previous-leg'), next = result.querySelector('.next-leg')
  const info = result.querySelector('.leg-info')
  function sketch() { routeSketch(box, trip.legs[current]?.path || trip.path) }
  const map = makeDetailMap(box, trip.path[0], sketch)
  function focusRoad(i) {
    current = i
    const leg = trip.legs[i]
    previous.disabled = !leg
    next.textContent = !leg ? 'Preview route →' : i === trip.legs.length-1 ? 'Full route' : 'Next road →'
    info.textContent = leg ? (i+1) + ' of ' + trip.legs.length + ' · ' + leg.name + ' · ' + distance(leg.metres) : ''
    if (!map || map !== detailMap) return sketch()
    const bounds = new maplibregl.LngLatBounds()
    for (const point of leg?.path || trip.path) bounds.extend(point)
    map.fitBounds(bounds, {padding:{top:48,right:50,bottom:65,left:24}, maxZoom:16, duration:0})
  }
  next.onclick = () => focusRoad(current === trip.legs.length-1 ? -1 : current+1)
  previous.onclick = () => focusRoad(current-1)
  if (!map) return
  focusRoad(-1)
  map.once('load', () => {
    if (map !== detailMap) return
    map.addSource('drive', {type:'geojson', data:{type:'Feature',properties:{},geometry:{type:'LineString', coordinates:trip.path}}})
    map.addLayer({id:'route', source:'drive', type:'line', paint:{'line-color':'#007568','line-width':5}, layout:{'line-cap':'round','line-join':'round'}})
    for (const [point,color] of [[trip.path[0],'#1368de'],[trip.path.at(-1),'#007568']]) {
      new maplibregl.Marker({color,scale:0.8}).setLngLat(point).addTo(map)
    }
  })
}

function routeSketch(box, path) {
  const xs = path.map(p=>p[0]*105430), ys = path.map(p=>-p[1]*111195)
  const x = Math.min(...xs), y = Math.min(...ys)
  const scale = Math.min(290/(Math.max(...xs)-x || 1),145/(Math.max(...ys)-y || 1))
  const points = xs.map((v,i) => [15+(v-x)*scale,15+(ys[i]-y)*scale])
  const [a,b] = [points[0],points.at(-1)]
  box.innerHTML = `<svg viewBox="0 0 320 175" role="img" aria-label="Route outline, north up">
    <polyline points="${points.join(' ')}" stroke="#007568" fill="none" stroke-width="3"/>
    <circle cx="${a[0]}" cy="${a[1]}" r="6" fill="#1368de"/>
    <circle cx="${b[0]}" cy="${b[1]}" r="6" fill="#007568"/></svg><small>Route outline · Street map unavailable</small>`
}
