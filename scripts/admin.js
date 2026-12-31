import { $, api, escape, money, day, pretty } from './common.js'

const dialog = $('dialog')
const edit = $('#edit')
const data = $('#data')
const alert = $('main [role=alert]')
const modalAlert = $('dialog [role=alert]')
let password, version = 0, date = day(), current = 'bookings'
const request = (path, method, body) => api('/admin/' + path, method, body, {
  'X-Admin-Password': String.fromCharCode(...new TextEncoder().encode(password))
})
const calendar = value => `<label>Дата (МСК)<input type="date" min="${day()}" max="${day(60)}" value="${value}" required></label>`

$('#login').onsubmit = async event => {
  event.preventDefault()
  password = $('#login input').value
  try {
    await display('bookings')
    $('#login').reset()
    $('#login').hidden = true
    $('#panel').hidden = $('#exit').hidden = false
  } catch (e) { alert.textContent = e.message }
}
$('#exit').onclick = () => location.reload()
$('.close').onclick = () => dialog.close()
for (const tab of document.querySelectorAll('[data-tab]')) {
  tab.onclick = () => refresh(tab.dataset.tab)
}
function refresh(tab = current) {
  display(tab).catch(e => { alert.textContent = e.message })
}
async function display(tab) {
  const id = ++version
  current = tab
  alert.textContent = ''
  data.textContent = 'Загрузка…'
  document.querySelectorAll('[data-tab]').forEach(b => b.setAttribute('aria-pressed', b.dataset.tab === tab))
  try {
    const rows = await (tab === 'services' ? api('/services') : request(tab === 'slots' ? 'slots?date=' + date : 'bookings'))
    if (id !== version) return
    if (tab === 'bookings') listBookings(rows)
    if (tab === 'slots') listSlots(rows)
    if (tab === 'services') listServices(rows)
  } catch (e) {
    if (id !== version) return
    data.replaceChildren()
    throw e
  }
}
function openEditor(title, body, submit, save) {
  modalAlert.textContent = ''
  $('#title').textContent = title
  edit.innerHTML = body + `<button class="primary" type="submit">${submit}</button>`
  dialog.showModal()
  edit.onsubmit = async event => {
    event.preventDefault()
    const button = edit.querySelector('[type=submit]')
    button.disabled = true
    try {
      await save(Object.fromEntries(new FormData(edit)))
      dialog.close()
      refresh()
    } catch (e) {
      modalAlert.textContent = e.message
      button.disabled = false
    }
  }
}
function listBookings(rows) {
  data.innerHTML = rows.map(b => `<div class="row">
    <div><strong>${b.date.split('-').reverse().join('.')} в ${b.time.slice(0,5)}</strong><span>${escape(b.status)}</span></div>
    <div>${escape(b.name)}<span>${escape(b.phone)}</span><span>${b.telegram_connected ? 'Telegram подключён' : 'Telegram не подключён'}</span></div>
    <div>${escape(b.service)}<span>${money(b.price)} · ${b.duration} мин</span></div>
    <button data-complete>Выполнено</button><button data-move>Перенести</button><button data-cancel>Отменить</button>
  </div>`).join('') || '<p>Записей пока нет.</p>'
  data.querySelectorAll('.row').forEach((row, i) => {
    const b = rows[i]
    if (!row.querySelector('[data-move]')) return
    const update = slot_id => request('bookings/' + b.id, 'PATCH', {slot_id})
    const notification = b.telegram_connected
      ? '<p>Клиенту будет отправлено уведомление в Telegram.</p>'
      : '<p>Клиент не подключил Telegram. Сообщите ему об изменении по телефону.</p>'
    row.querySelector('[data-complete]').onclick = () => openEditor('Отметить запись выполненной?',
      `<p>${escape(b.name)}, ${pretty(b.date)} в ${b.time.slice(0,5)}. Запись исчезнет из рабочего списка.</p>
      <button type="button" id="keep">Оставить запись</button>`, 'Выполнено',
      () => request('bookings/' + b.id + '/complete', 'POST'))
    row.querySelector('[data-cancel]').onclick = () => openEditor('Отменить запись?',
      `<p>${escape(b.name)}, ${pretty(b.date)} в ${b.time.slice(0,5)}. Время снова станет доступным.</p>${notification}
      <button type="button" id="keep">Оставить запись</button>`, 'Отменить запись', () => update(null))
    row.querySelector('[data-move]').onclick = () => {
      openEditor('Перенести запись', calendar(b.date) + '<label>Новое время<select required name="slot"></select></label>' + notification,
        'Перенести', values => update(Number(values.slot)))
      const input = $('#edit input')
      const select = $('#edit select')
      input.onchange = async () => {
        const value = input.value
        select.replaceChildren(new Option('Ищем время…', ''))
        modalAlert.textContent = ''
        try {
          const slots = await request(`slots?date=${value}&moving=${b.id}`)
          if (value !== input.value) return
          select.replaceChildren(new Option(slots.length ? 'Выберите время' : 'Нет свободного времени', ''),
            ...slots.map(s => new Option(s.time.slice(0,5), s.id)))
        } catch (e) { modalAlert.textContent = e.message }
      }
      input.onchange()
    }
  })
}
edit.onclick = event => { if (event.target.id === 'keep') dialog.close() }
function listSlots(rows) {
  data.innerHTML = calendar(date) + '<p>Нажмите на интервал, чтобы закрыть или открыть 30 минут для записи.</p><div class="choices"></div>'
  $('#data input').onchange = event => {
    if (!event.target.validity.valid) return
    date = event.target.value
    refresh()
  }
  for (const s of rows) {
    const button = document.createElement('button')
    button.disabled = s.busy
    button.innerHTML = `<strong>${s.time.slice(0,5)}</strong>${s.busy ? 'Занято' : s.blocked ? 'Закрыто' : 'Свободно'}`
    button.onclick = async () => {
      button.disabled = true
      try {
        await request('slots/' + s.id, 'PATCH', {blocked: !s.blocked})
        refresh()
      } catch (e) {
        button.disabled = false
        alert.textContent = e.message
      }
    }
    $('#data .choices').append(button)
  }
}
function listServices(rows) {
  data.innerHTML = '<button class="primary">Добавить услугу</button>' + rows.map(s => `<div class="row">
    <div>${escape(s.name)}<span>${money(s.price)} · ${s.duration} мин</span></div><button>Изменить</button></div>`).join('')
  data.querySelectorAll('button').forEach((button, i) => {
    const item = rows[i - 1]
    button.onclick = () => {
      openEditor(item ? 'Изменить услугу' : 'Новая услуга', `
        <label>Название<input name="name" maxlength="80" required></label>
        <label>Цена, ₽<input name="price" type="number" min="0" max="1000000" required></label>
        <label>Длительность, мин<input name="duration" type="number" min="1" max="660" required></label>
        <label>Что входит<textarea name="description" maxlength="300" required></textarea></label>`,
        'Сохранить', values => request(item ? 'services/' + item.id : 'services', item ? 'PATCH' : 'POST', values))
      if (item) for (const field of edit.elements) if (field.name) field.value = item[field.name]
    }
  })
}
