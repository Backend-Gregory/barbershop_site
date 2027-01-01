import { $, api, escape, money, day, pretty } from './common.js'
import './motion.js'

const cards = $('#cards')
const modal = $('#booking')
const content = $('#content')
const error = $('[role=alert]')
const icon = (id, style = '') => `<svg class="${style}" aria-hidden="true"><use href="/assets/icons.svg#${id}"/></svg>`
let services = []
let service, date, slot, name, phone, pending = false

const motion = matchMedia('(prefers-reduced-motion: no-preference)')
const root = document.documentElement
const hero = $('.hero')
const drawing = $('.drawing')
const header = $('.top')
const pointer = matchMedia('(hover: hover) and (pointer: fine)')
let scrollFrame = 0
function paintScroll() {
  scrollFrame = 0
  const distance = root.scrollHeight - root.clientHeight
  root.style.setProperty('--reading-progress', distance > 0 ? Math.min(1, Math.max(0, scrollY / distance)) : 0)
  header.classList.toggle('is-scrolled', scrollY > 24)
  if (motion.matches) {
    const progress = Math.min(1, Math.max(0, -hero.getBoundingClientRect().top / hero.offsetHeight))
    drawing.style.setProperty('--chair-y', progress * 36 + 'px')
    drawing.style.setProperty('--chair-scale', 1 + progress * .035)
  }
}
function scheduleScroll() {
  if (!scrollFrame) scrollFrame = requestAnimationFrame(paintScroll)
}
addEventListener('scroll', scheduleScroll, {passive: true})
addEventListener('resize', scheduleScroll, {passive: true})
if ('ResizeObserver' in window) new ResizeObserver(scheduleScroll).observe(document.body)
paintScroll()

function resetChair() {
  for (const property of ['--chair-rx', '--chair-ry', '--chair-y', '--chair-scale']) drawing.style.removeProperty(property)
}
drawing.addEventListener('pointermove', event => {
  if (!motion.matches || !pointer.matches || event.pointerType === 'touch') return
  const rect = drawing.getBoundingClientRect()
  drawing.style.setProperty('--chair-rx', (0.5 - (event.clientY - rect.top) / rect.height) * 5 + 'deg')
  drawing.style.setProperty('--chair-ry', ((event.clientX - rect.left) / rect.width - 0.5) * 7 + 'deg')
})
drawing.addEventListener('pointerleave', resetChair)
pointer.addEventListener('change', resetChair)
motion.addEventListener('change', () => {
  resetChair()
  if (!motion.matches) {
    document.getAnimations().forEach(animation => animation.cancel())
    document.querySelectorAll('.arrive').forEach(element => element.classList.remove('arrive'))
  }
  scheduleScroll()
})

const reveal = 'IntersectionObserver' in window && new IntersectionObserver(entries => {
  for (const {target, isIntersecting} of entries) {
    if (!isIntersecting) continue
    reveal.unobserve(target)
    if (motion.matches && !target.matches(':focus-within')) {
      target.classList.add('arrive')
      target.addEventListener('animationend', function finish(event) {
        if (event.target !== target) return
        target.classList.remove('arrive')
        target.removeEventListener('animationend', finish)
      })
    }
  }
})
function observeSections(selector) {
  if (reveal) document.querySelectorAll(selector).forEach(element => reveal.observe(element))
}
observeSections('.section-heading, #contacts > *, footer')

async function loadServices() {
  services = await api('/services')
  cards.innerHTML = services.map((item, index) => `
    <article class="service-card" style="--stagger: ${index % 3 * 75}ms">
      <div class="row">${icon(['scissors','razor','combo'][index % 3], 'tool')}<span class="duration">${icon('clock')}${item.duration} мин</span></div>
      <h3>${escape(item.name)}</h3>
      <p>${escape(item.description)}</p>
      <div class="price">${money(item.price)}</div>
      <button data-book="${item.id}" aria-label="Записаться на услугу ${escape(item.name)}">Записаться</button>
    </article>`).join('')
  observeSections('#cards article')
  if (!services.length) cards.innerHTML = '<p>Услуги скоро появятся. Позвони нам, чтобы уточнить запись.</p>'
}
function refresh() {
  loadServices().catch(e => {
    cards.textContent = e.message
    const retry = document.createElement('button')
    retry.textContent = 'Попробовать снова'
    retry.onclick = refresh
    cards.append(retry)
  })
}
refresh()

function show(step, title, markup, back) {
  const previous = Number(modal.dataset.step)
  modal.dataset.direction = modal.open && step && step < previous ? 'back' : 'forward'
  modal.dataset.step = step
  modal.style.setProperty('--progress', (step || 4) / 4)
  $('#step').textContent = step ? 'Шаг ' + step + ' из 4' : ''
  $('#heading').textContent = title
  error.textContent = ''
  content.innerHTML = '<div class="stack">' + markup + (back ? '<button class="plain" id="back">Назад</button>' : '') + '</div>'
  content.querySelectorAll('.stack > *').forEach((element, index) => element.style.setProperty('--stagger', Math.min(index, 5) * 25 + 'ms'))
  if (back) $('#back').onclick = back
  if (!modal.open) modal.showModal()
  $('#heading').focus()
}
async function choose() {
  if (!services.length) {
    show(1, 'Выбери услугу', 'Загрузка…')
    try { await loadServices() } catch (e) {
      if (!modal.open) return
      show(1, 'Выбери услугу', '<button id="retry">Повторить</button>')
      error.textContent = e.message
      $('#retry').onclick = choose
      return
    }
    if (!modal.open) return
  }
  if (!services.length) {
    show(1, 'Выбери услугу', '<p>Пока нет доступных услуг. Позвони нам, чтобы уточнить запись.</p>')
    return
  }
  show(1, 'Выбери услугу', services.map(s => `<button class="row" data-service="${s.id}">${escape(s.name)} <span>${money(s.price)}</span></button>`).join(''))
}
const summary = () => `<p>${escape(service.name)}<br>${service.duration} мин · ${money(service.price)}</p>`
const visit = () => summary() + `<strong>${pretty(date)}, ${slot.time.slice(0,5)} (МСК)</strong>`
function times() {
  show(2, 'Дата и время', summary() + `<label>Дата визита<input type="date" min="${day()}" max="${day(60)}" value="${date}"></label>
    <div class="choices"><button id="today">Сегодня</button><button id="tomorrow">Завтра</button></div>
    <span>Свободное время (МСК)</span><div aria-live="polite" id="slots"></div>`, choose)
  const input = $('#content input')
  const list = $('#slots')
  const shortcuts = [$('#today'), $('#tomorrow')]
  shortcuts.forEach((button, offset) => {
    button.onclick = () => {
      input.value = day(offset)
      input.onchange()
    }
  })
  let version = 0
  input.onchange = async () => {
    const request = ++version
    date = input.value
    shortcuts.forEach((button, offset) => button.setAttribute('aria-pressed', date === day(offset)))
    if (!date || !input.validity.valid) {
      list.textContent = 'Выбери дату в пределах 60 дней.'
      return
    }
    list.textContent = 'Ищем время…'
    try {
      const slots = await api('/slots?date=' + date + '&service_id=' + service.id)
      if (version !== request) return
      list.className = slots.length ? 'choices' : ''
      list.textContent = slots.length ? '' : 'Нет свободного времени. Выбери другую дату.'
      for (const [index, item] of slots.entries()) {
        const button = document.createElement('button')
        button.style.setProperty('--stagger', Math.min(index, 6) * 20 + 'ms')
        button.textContent = item.time.slice(0,5)
        button.onclick = () => { slot = item; details() }
        list.append(button)
      }
    } catch (e) {
      if (version === request) list.textContent = e.message
    }
  }
  input.onchange()
}
function details() {
  show(3, 'Как с тобой связаться?', visit() + `<form>
    <label>Имя<input name="client" autocomplete="given-name" maxlength="80" required pattern=".*\\S.*"></label>
    <label>Телефон<input type="tel" name="phone" autocomplete="tel" maxlength="32" placeholder="+7 (999) 123-45-67" required></label>
    <button class="primary">Проверить запись</button></form>`, times)
  const form = $('#content form')
  const fields = form.elements
  fields.client.value = name
  fields.phone.value = phone
  form.oninput = () => {
    name = fields.client.value
    phone = fields.phone.value
    fields.phone.setCustomValidity(/^[+]?[0-9]{10,15}$/.test(phone.replace(/[ ()-]/g,'')) ? '' : 'Укажи от 10 до 15 цифр, включая код страны.')
  }
  form.onsubmit = event => {
    event.preventDefault()
    form.oninput()
    if (form.reportValidity()) confirmVisit()
  }
}
function confirmVisit() {
  show(4, 'Проверь запись', visit() + `<p>${escape(name)}<br>${escape(phone)}</p>
    <button class="plain" data-policy>Политика конфиденциальности</button>
    <button class="primary" id="save">Подтвердить запись</button>`, details)
  $('#save').onclick = async () => {
    if (pending) return
    pending = true
    modal.querySelectorAll('button').forEach(button => button.disabled = true)
    try {
      await api('/bookings', 'POST', {service_id:service.id, slot_id:slot.id, price:service.price, duration:service.duration, name, phone})
      show(0, 'Запись подтверждена', '<svg class="success-mark" viewBox="0 0 64 64" aria-hidden="true"><circle cx="32" cy="32" r="29"/><path d="m19 32 9 9 17-18"/></svg>' + visit() +
        '<p>Ждём тебя по адресу<br>Москва, ул. Тверская, 12</p><p>Сохрани дату и время визита. Чтобы изменить запись, позвони нам.</p>' +
        '<button id="done">Готово</button>')
      $('#done').onclick = () => modal.close()
    } catch (e) {
      times()
      error.textContent = e.message
    } finally {
      pending = false
      modal.querySelectorAll('button').forEach(button => button.disabled = false)
    }
  }
}
modal.oncancel = event => { if (pending) event.preventDefault() }
modal.onclose = () => { name = phone = ''; content.replaceChildren() }
document.addEventListener('click', event => {
  const button = event.target.closest('button')
  if (!button) return
  if (button.matches('.close')) button.closest('dialog').close()
  if (button.hasAttribute('data-policy')) $('#privacy').showModal()
  if (button.hasAttribute('data-book')) {
    const hour = Number(new Date().toLocaleTimeString('ru-RU', {hour: '2-digit', timeZone: 'Europe/Moscow'}))
    date = day(hour >= 21 ? 1 : 0)
    name = phone = ''
    if (!button.dataset.book) return choose()
  }
  const id = button.dataset.service || button.dataset.book
  if (id) {
    service = services.find(s => s.id === Number(id))
    times()
  }
})
if ('serviceWorker' in navigator) navigator.serviceWorker.register('/sw.js')
