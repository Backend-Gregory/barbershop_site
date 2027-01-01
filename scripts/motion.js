const motion = matchMedia('(prefers-reduced-motion: no-preference)')
const finePointer = matchMedia('(hover: hover) and (pointer: fine)')
let frame = 0
let activeCard

// One delegated listener also covers services loaded after the initial render.
document.addEventListener('pointermove', event => {
  if (!motion.matches || !finePointer.matches || event.pointerType === 'touch') return
  const card = event.target.closest('.service-card')
  if (activeCard && activeCard !== card) activeCard.classList.remove('has-spotlight')
  activeCard = card
  cancelAnimationFrame(frame)
  if (!card) return
  const {clientX, clientY} = event
  frame = requestAnimationFrame(() => {
    const rect = card.getBoundingClientRect()
    card.style.setProperty('--spot-x', clientX - rect.left + 'px')
    card.style.setProperty('--spot-y', clientY - rect.top + 'px')
    card.classList.add('has-spotlight')
  })
}, {passive: true})

document.addEventListener('pointerleave', clearSpotlight)
function clearSpotlight() {
  cancelAnimationFrame(frame)
  activeCard?.classList.remove('has-spotlight')
  activeCard = null
}
finePointer.addEventListener('change', clearSpotlight)

document.addEventListener('click', event => {
  if (!motion.matches) return
  const button = event.target.closest('button')
  if (!button || button.disabled || !button.isConnected) return
  const rect = button.getBoundingClientRect()
  const ripple = document.createElement('span')
  ripple.className = 'button-ripple'
  ripple.setAttribute('aria-hidden', 'true')
  ripple.style.left = (event.detail ? event.clientX - rect.left : rect.width / 2) + 'px'
  ripple.style.top = (event.detail ? event.clientY - rect.top : rect.height / 2) + 'px'
  const size = Math.hypot(rect.width, rect.height) * 2
  ripple.style.width = ripple.style.height = size + 'px'
  button.append(ripple)
  ripple.addEventListener('animationend', () => ripple.remove(), {once: true})
  // Also clean up if a tab is hidden or motion is disabled mid-animation.
  setTimeout(() => ripple.remove(), 700)
})

motion.addEventListener('change', () => {
  clearSpotlight()
  if (!motion.matches) document.querySelectorAll('.button-ripple').forEach(element => element.remove())
})
