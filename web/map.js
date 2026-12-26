// MapLibre draws only the base geography. Charger data stays in our DOM.
const freeTiles = 'https://tiles.openfreemap.org'
const streetOptions = {
  style: freeTiles + '/styles/positron',
  minZoom: 6, maxZoom: 18,
  renderWorldCopies: false, attributionControl: false,
  dragRotate: false, pitchWithRotate: false, maxPitch: 0,
  // No credentials, access tokens, geocoding or third-party fallback service.
  transformRequest(url) {
    if (!url.startsWith(freeTiles + '/')) throw Error('Unexpected map source')
    return {url, credentials:'omit', referrerPolicy:'strict-origin'}
  }
}
let streetMap, mapTimeout, mapBoundsKey, pinGroups = []

function disposeMap() {
  clearTimeout(mapTimeout)
  const old = streetMap
  streetMap = null
  mapBoundsKey = null
  pinGroups = []
  old?.remove()
}

function loadStreetMap(illustration) {
  const panel = $('#map'), canvas = $('#canvas'), label = $('#map-label')
  const retry = $('#retry-tiles'), image = $('#base-map')
  const retrying = panel.contains(document.activeElement)
  let map
  function fallback() {
    if (!panel.isConnected || (map && streetMap !== map)) return
    disposeMap()
    panel.dataset.mode = 'illustration'
    label.textContent = 'Offline illustration · Demo locations'
    retry.hidden = data.staging || !window.maplibregl
    canvas.tabIndex = 0
    if ($('#pins').children.length) drawPins()
    illustration()
  }

  if (data.staging || !window.maplibregl) return fallback()
  image.onload = image.onerror = null
  retry.hidden = true
  label.textContent = 'Loading Pune · Demo locations'
  panel.dataset.mode = 'street'
  panel.dataset.state = 'loading'
  canvas.removeAttribute('tabindex')
  canvas.style.transform = ''
  $('#pins').style.removeProperty('--inverse')
  try {
    map = new maplibregl.Map({
      container: 'geography',
      ...streetOptions,
      center: [73.89, 18.54], zoom: 12,
    })
  } catch {
    fallback()
    return
  }
  streetMap = map
  map.touchZoomRotate.disableRotation()
  mapTimeout = setTimeout(fallback, 15000)
  map.once('load', () => {
    if (streetMap !== map) return
    clearTimeout(mapTimeout)
    panel.dataset.state = 'ready'
    label.textContent = 'Pune · Approximate demo locations'
    if (retrying) map.getCanvas().focus({preventScroll:true})
  })
  // Defer removal until MapLibre has finished dispatching its event.
  map.on('error', () => queueMicrotask(fallback))
  map.on('webglcontextlost', () => queueMicrotask(fallback))
  map.on('move', projectPins)
  map.on('resize', () => {
    fitChargers()
    clusterPins()
  })
  map.on('zoomend', clusterPins)
  if (matches.length && $('#pins').children.length) drawPins()
  else projectPins()
}

function updateStreetPins() {
  const byArea = new Map(matches.map(item => [item.area, item.public_point]))
  pinGroups = []
  for (const element of document.querySelectorAll('#pins .pin-group')) {
    const point = byArea.get(+element.dataset.area)
    if (!point) {
      element.hidden = true
      continue
    }
    pinGroups.push({element, location:[point.lon, point.lat]})
  }
  if (nearby && pinGroups.length) {
    const dot = document.createElement('span')
    dot.id = 'my-position'
    dot.setAttribute('role', 'img')
    dot.setAttribute('aria-label', nearby.label || 'Your approximate position')
    $('#pins').prepend(dot)
  }
  // Background availability checks should leave a manually panned map alone.
  const key = pinGroups.map(g => g.location.join(',')).sort().join('|') + (nearby ? '|nearby' + nearby.radius : '|' + (filters.radius || ''))
  if (key && key !== mapBoundsKey) fitChargers()
  mapBoundsKey = key
  projectPins()
  clusterPins()
}

function fitChargers() {
  if (!streetMap || !pinGroups.length) return
  const bounds = new maplibregl.LngLatBounds()
  for (const group of pinGroups) bounds.extend(group.location)
  // Fit a whole-kilometre box around a public point instead of centring
  // tile requests on the device. These degree scales are specific to Pune.
  if (nearby) {
    const nearest = matches.reduce((a,b) => a.distance < b.distance ? a : b)
    const {lat, lon} = nearest.public_point
    const km = Math.max(nearby.radius, Math.ceil(nearest.distance))
    bounds.extend([lon - km / 104, lat - km / 110])
    bounds.extend([lon + km / 104, lat + km / 110])
  }
  if (!nearby && filters.radius && data.area_points?.[filters.area]) {
    const {lat, lon} = data.area_points[filters.area]
    const km = Number(filters.radius)
    bounds.extend([lon - km / 104, lat - km / 110])
    bounds.extend([lon + km / 104, lat + km / 110])
  }
  const compact = $('#map').clientWidth < 540 || $('#map').clientHeight < 440
  const padding = compact ? {top:65, bottom:48, left:45, right:65}
    : {top:85, bottom:175, left:75, right:105}
  streetMap.fitBounds(bounds, {padding, maxZoom:14, duration:0})
}

function projectPins() {
  if (!streetMap) return
  for (const group of pinGroups) {
    const {x, y} = streetMap.project(group.location)
    group.x = x
    group.y = y
    group.element.style.left = x + 'px'
    group.element.style.top = y + 'px'
  }
  const dot = $('#my-position')
  if (dot && nearby) {
    const {x,y} = streetMap.project([nearby.lon, nearby.lat])
    dot.style.left = x + 'px'
    dot.style.top = y + 'px'
  }
  $('[data-zoom="-1"]').disabled = streetMap.getZoom() <= streetMap.getMinZoom()
  $('[data-zoom="1"]').disabled = streetMap.getZoom() >= streetMap.getMaxZoom()
}

// There are only eight public neighbourhoods. Keep units at the same point
// together, and combine nearby neighbourhoods when their price tags overlap.
function clusterPins() {
  if (!streetMap) return
  const clusters = []
  for (const group of pinGroups) {
    group.element.querySelector('.cluster')?.remove()
    group.element.classList.remove('clustered')
  }
  for (const group of pinGroups) {
    group.width = group.element.offsetWidth
    group.height = group.element.offsetHeight
    const nearby = clusters.find(([first]) =>
      Math.abs(first.x - group.x) < (first.width + group.width) / 2 + 8 &&
      Math.abs(first.y - group.y) < (first.height + group.height) / 2 + 6)
    if (nearby) nearby.push(group)
    else clusters.push([group])
  }
  for (const members of clusters) {
    if (members.length < 2) continue
    const button = document.createElement('button')
    button.className = 'cluster'
    button.type = 'button'
    let count = 0
    for (const {element} of members) {
      count += element.querySelectorAll('.pin').length
      element.classList.add('clustered')
    }
    button.textContent = count + ' spots'
    button.setAttribute('aria-label', 'Zoom in to see ' + count + ' charging spots')
    button.onclick = () => {
      streetMap.getCanvas().focus({preventScroll:true})
      streetMap.easeTo({center:members[0].location, zoom:streetMap.getZoom()+1.5, duration:300})
    }
    members[0].element.append(button)
  }
}
