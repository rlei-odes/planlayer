// Keyboard focus stays in the open dialog. Every modal dialog of the app marks itself
// aria-modal="true"; this one listener serves them all: Tab and Shift+Tab go round the topmost
// dialog's controls instead of into the page behind it, a dialog that opens takes the focus
// (unless it put it on a field itself), and closing it gives the focus back to where it was.

const FOCUSABLE =
  'a[href], button:not([disabled]), input:not([disabled]):not([type="hidden"]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"]), [contenteditable="true"]'

// A popup a dialog's control opens on the page's top layer (a Select's list, the month picker,
// mention suggestions) marks itself so: the focus in it is in the dialog.
const POPUP = '[data-popup]'

function inside(modal: HTMLElement, el: Element | null): boolean {
  return !!el && (modal.contains(el) || el.closest(POPUP) !== null)
}

function topModal(doc: Document): HTMLElement | null {
  const open = doc.querySelectorAll<HTMLElement>('[aria-modal="true"]')
  return open.length ? open[open.length - 1] : null
}

function focusables(modal: HTMLElement): HTMLElement[] {
  return [...modal.querySelectorAll<HTMLElement>(FOCUSABLE)].filter((el) => el.getClientRects().length > 0)
}

function focusInto(modal: HTMLElement) {
  const first = focusables(modal)[0]
  if (first) first.focus()
  else {
    if (!modal.hasAttribute('tabindex')) modal.setAttribute('tabindex', '-1')
    modal.focus()
  }
}

export function installFocusTrap(doc: Document = document): () => void {
  // Tab moves as the browser does; a move that left the dialog goes round to its other end. The
  // browser's order, not a guess at it: controls appear and change while a dialog is open.
  const onKey = (e: KeyboardEvent) => {
    if (e.key !== 'Tab') return
    const modal = topModal(doc)
    if (!modal) return
    if (!inside(modal, doc.activeElement)) {
      e.preventDefault()
      focusInto(modal)
      return
    }
    const back = e.shiftKey
    // At either end the browser would leave the page (to its address bar): go round here.
    const items = focusables(modal)
    const end = back ? items[0] : items[items.length - 1]
    if (end && doc.activeElement === end) {
      e.preventDefault()
      ;(back ? items[items.length - 1] : items[0]).focus()
      return
    }
    setTimeout(() => {
      if (!modal.isConnected || inside(modal, doc.activeElement)) return
      const items = focusables(modal)
      const target = back ? items[items.length - 1] : items[0]
      if (target) target.focus()
      else focusInto(modal)
    }, 0)
  }

  // Where the focus was before each dialog opened, to give it back when the dialog closes. A
  // dialog drawn anew while open (a new element) keeps the place of the one it replaces.
  const before = new Map<HTMLElement, HTMLElement | null>()
  // The last control focused outside every dialog: a dialog may focus its own field as it
  // opens, before the observer below sees it.
  let lastOutside: HTMLElement | null = null
  const onFocus = (e: FocusEvent) => {
    const target = e.target as HTMLElement
    if (!target.closest('[aria-modal="true"]')) lastOutside = target
  }
  const observer = new MutationObserver(() => {
    let carried: HTMLElement | null | undefined
    for (const [modal, opener] of before) {
      if (modal.isConnected) continue
      before.delete(modal)
      carried = opener
    }
    const modal = topModal(doc)
    const active = doc.activeElement as HTMLElement | null
    if (modal && !before.has(modal)) {
      before.set(modal, carried !== undefined ? carried : lastOutside)
      if (!active || !inside(modal, active)) focusInto(modal)
    } else if (!modal && carried?.isConnected && (!active || active === doc.body)) {
      carried.focus()
    }
  })

  doc.addEventListener('keydown', onKey, true)
  doc.addEventListener('focusin', onFocus)
  observer.observe(doc.body, { childList: true, subtree: true })
  return () => {
    doc.removeEventListener('keydown', onKey, true)
    doc.removeEventListener('focusin', onFocus)
    observer.disconnect()
  }
}
