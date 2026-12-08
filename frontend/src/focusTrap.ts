// Keyboard focus stays in the open dialog. Every modal dialog of the app marks itself
// aria-modal="true"; this one listener serves them all: Tab and Shift+Tab go round the topmost
// dialog's controls instead of into the page behind it, a dialog that opens takes the focus
// (unless it put it on a field itself), and closing it gives the focus back to where it was.

const FOCUSABLE =
  'a[href], button:not([disabled]), input:not([disabled]):not([type="hidden"]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"]), [contenteditable="true"]'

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
    if (!modal.contains(doc.activeElement)) {
      e.preventDefault()
      focusInto(modal)
      return
    }
    const back = e.shiftKey
    setTimeout(() => {
      if (!modal.isConnected || modal.contains(doc.activeElement)) return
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
      if (!active || !modal.contains(active)) focusInto(modal)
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
