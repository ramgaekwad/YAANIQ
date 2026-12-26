// One permission-triggered fix per search. Never put device coordinates in
// discovery parameters, storage, URLs, or a remote map source.
const defaultRadius = 10
const searchRadii = [1, 2, 5, 10, 25, 50].map(km => [km, km + ' km'])
let nearby = null, locating = false, locationError = '', locationEpoch = 0

function clearNearby() {
  locationEpoch++ // getCurrentPosition cannot be aborted. Ignore late callbacks.
  nearby = null
  locating = false
  locationError = ''
  $('#my-position')?.remove()
}

function syncNearbyControls() {
  const button = $('#locate'), radius = $('#near-radius')
  button.hidden = !!data.staging && !nearby
  if (data.staging) button.removeAttribute('title')
  button.classList.toggle('selected', !!nearby)
  button.querySelector('span').textContent = locating ? 'Cancel location' : nearby ? (nearby.label ? 'Clear place' : 'Clear location') : 'Use my location'
  radius.hidden = !nearby
  if (nearby) radius.value = nearby.radius
  $('#sort').options[0].textContent = nearby || filters.radius ? 'Nearest first' : 'Recommended'
  $('#advanced').textContent = Object.values(filters).some(Boolean) ? 'More filters •' : 'More filters'
  const note = $('#location-state')
  if (nearby) {
    const warning = nearby.accuracy > 1000 ? ' Location accuracy is low.' : ''
    note.textContent = (nearby.label ? 'Near ' + nearby.label : 'Near you') + ' · Approximate straight-line distances to demo areas.' + warning
  } else {
    note.textContent = locating ? 'Finding your location…' : locationError
  }
}

function changeNearby() {
  syncNearbyControls()
  selected = undefined
  $('#list').scrollTop = 0
  // Clear the old centre's results while a dated search revalidates.
  if (remoteSearch()) {
    matches = []
    $('#list').replaceChildren()
    $('.count').textContent = ''
    drawPins()
  }
  results()
}

function activateCentre() {
  delete filters.area
  delete filters.radius
  sort = ''
  $('#sort').value = sort
  changeNearby()
}

function toggleNearby() {
  if (nearby || locating) {
    const active = !!nearby
    clearNearby()
    if (active) changeNearby()
    else syncNearbyControls()
    return
  }
  const epoch = ++locationEpoch
  function fail(error) {
    if (epoch !== locationEpoch) return
    locating = false
    const reason = {
      1: 'Location permission denied.',
      3: 'Location request timed out.'
    }[error?.code] || 'Location unavailable.'
    locationError = reason + ' Choose a neighbourhood in More filters or try again.'
    syncNearbyControls()
  }
  if (!window.isSecureContext || !navigator.geolocation) return fail()
  locating = true
  syncNearbyControls()
  try {
    navigator.geolocation.getCurrentPosition(({coords}) => {
      if (epoch !== locationEpoch) return
      const {latitude, longitude, accuracy} = coords
      if (!Number.isFinite(latitude) || !Number.isFinite(longitude) ||
          Math.abs(latitude) > 90 || Math.abs(longitude) > 180) return fail()
      locating = false
      nearby = {
        lat: +latitude.toFixed(3), lon: +longitude.toFixed(3),
        accuracy, radius: Number(filters.radius) || defaultRadius
      }
      activateCentre()
    }, fail, {enableHighAccuracy:false, maximumAge:0, timeout:10000})
  } catch {
    fail()
  }
}

function nearbyResults(items) {
  if (!nearby) return items
  // Haversine distance, using the same spherical radius as SQLite discovery.
  const rad = Math.PI / 180
  const found = []
  for (const item of items) {
    const point = item.public_point
    if (!point) continue
    const a = Math.sin((point.lat - nearby.lat) * rad / 2) ** 2 +
      Math.cos(nearby.lat * rad) * Math.cos(point.lat * rad) *
      Math.sin((point.lon - nearby.lon) * rad / 2) ** 2
    const distance = 12742 * Math.asin(Math.sqrt(Math.min(1, a)))
    if (distance <= nearby.radius) {
      item.distance = distance
      found.push(item)
    }
  }
  return found.sort((a,b) => a.distance - b.distance)
}
