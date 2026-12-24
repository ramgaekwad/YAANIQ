// The station keeps its shared hours and rate. Each physical unit owns a calendar.
function editUnits(s, trigger) {
  function connector(c = {}) {
    return `<div class="connector-editor" data-connector-id="${esc(c.connector_id || '')}">
      <label>Connector<select class="type">${options([['Type 2','Type 2'],['CCS2','CCS2']], c.plug)}</select></label>
      <label>Power (kW)<input class="power" type="number" min="0.1" max="350" step="0.1" required value="${c.kw || 7.4}"></label>
      <button type="button" aria-label="Remove connector" data-remove-plug>×</button></div>`
  }
  function unit(u = {}) {
    return `<fieldset data-unit-id="${esc(u.unit_id || '')}">
      <legend>Charging unit</legend>
      <div class="plugs">${(u.connectors || [{}]).map(connector).join('')}</div>
      <button type="button" data-add-plug>+ Connector</button>
      <label>Turnaround<select class="buffer">${options([0,15,30].map(n => [n,n + ' min']),u.buffer_minutes)}</select></label>
      <button type="button" data-remove-unit>Remove unit</button></fieldset>`
  }
  popup('Charging units', `<p>${esc(s.title)} · Each unit can host one visit at a time. Plugs on the same unit share a calendar.</p>
    <form id="layout"><div id="units">${s.units.map(unit).join('')}</div>
    <button type="button" data-add-unit>+ Add unit</button><button class="primary">Save units</button></form>`,trigger)
  const form = $('#layout')
  function limits() {
    const fields = form.querySelectorAll('fieldset')
    form.querySelector('[data-add-unit]').disabled = fields.length >= 16
    fields.forEach((field,i) => {
      field.querySelector('legend').textContent = 'Unit ' + (i+1)
      field.querySelector('[data-remove-unit]').disabled = fields.length === 1
      const rows = field.querySelectorAll('[data-remove-plug]')
      rows.forEach(button => { button.disabled = rows.length === 1 })
      field.querySelector('[data-add-plug]').disabled = rows.length >= 8
    })
  }
  limits()
  form.onclick = e => {
    const button = e.target.closest('button[type=button]')
    if (!button || pending) return
    const field = button.closest('fieldset')
    if (button.hasAttribute('data-add-unit')) $('#units').insertAdjacentHTML('beforeend',unit())
    if (button.hasAttribute('data-add-plug')) field.querySelector('.plugs').insertAdjacentHTML('beforeend',connector())
    if (button.hasAttribute('data-remove-unit')) field.remove()
    if (button.hasAttribute('data-remove-plug')) button.closest('.connector-editor').remove()
    limits()
  }
  submit(async () => {
    const units = [...form.querySelectorAll('fieldset')].map(field => ({
      unit_id: field.dataset.unitId || null, buffer_minutes: +field.querySelector('.buffer').value,
      connectors: [...field.querySelectorAll('.connector-editor')].map(row => ({
        connector_id: row.dataset.connectorId || null, plug: row.querySelector('.type').value, kw: +row.querySelector('.power').value
      }))
    }))
    await api('stations/' + s.id + '/units', {units}, 'PUT')
    closeModal()
    await refresh()
    notify('Charging units saved')
  })
}

function editEntrance(s, trigger) {
  popup('Demo arrival details', `<p>Only the assigned driver can see this fictional entrance from 15 minutes before a confirmed booking until its end, or during an active visit.</p>
    <form><label>Entrance<select autocomplete="off" name="entrance">${options(['A','B','C'].map(k=>['Demo gate '+k,'Demo gate '+k]))}<option value="">Stop sharing and remove entrance</option></select></label>
    <button class="primary">Save entrance</button></form>`, trigger)
  const choice = $('dialog select')
  choice.onchange = () => {
    $('dialog .primary').textContent = choice.value ? 'Save entrance' : 'Stop sharing'
  }
  submit(async body => {
    const path = 'stations/' + s.id + '/arrival-details'
    if (body.entrance) await api(path, body, 'PUT')
    else await api(path, undefined, 'DELETE')
    closeModal()
    await refresh()
    notify(body.entrance ? 'Demo entrance saved' : 'Entrance removed')
  })
}
