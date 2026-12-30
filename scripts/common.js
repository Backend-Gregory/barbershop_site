export const $ = selector => document.querySelector(selector)
export const money = price => price.toLocaleString('ru-RU') + '\u00a0₽'
export const escape = value => String(value).replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('>', '&gt;').replaceAll('"', '&quot;')
export const day = (offset = 0) => {
  const time = new Date(Date.now() + offset * 86400000)
  return time.toLocaleDateString('sv-SE', {timeZone: 'Europe/Moscow'})
}
export const pretty = date => new Date(date + 'T12:00').toLocaleDateString('ru-RU', {day: 'numeric', month: 'long', weekday: 'short'})
export async function api(path, method = 'GET', data, headers = {}) {
  let response
  try {
    response = await fetch(path, {method, cache: 'no-store', headers: {'Content-Type':'application/json', ...headers}, body: JSON.stringify(data)})
  } catch {
    throw new Error('Нет связи с сервером. Проверьте интернет.')
  }
  const result = await response.json().catch(() => null)
  if (!response.ok) {
    const message = result?.detail
    throw new Error(typeof message === 'string' ? message : response.status === 422 ? 'Проверьте заполненные поля.' : 'Сервер недоступен. Попробуйте позже.')
  }
  return result
}
