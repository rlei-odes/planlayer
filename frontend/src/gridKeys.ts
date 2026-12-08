// Keyboard and paste behaviour the sheets add to RevoGrid.

type KeyDetail = HTMLRevogrOverlaySelectionElementEventMap['beforekeydown']

const wired = new WeakSet<HTMLRevoGridElement>()

/** Enter on a cell that takes no input (a total, a locked month) moves down a row, as Enter does
 * after an entry; RevoGrid ignores it there, as it can't open an editor. A ref callback for the
 * grid: its selection overlays emit `beforekeydown`, which bubbles to the grid. The React wrapper
 * calls the ref again on every render and drops a cleanup, so the listener is added once per
 * element and goes with it. */
export function enterPastReadonly(grid: HTMLRevoGridElement | null): void {
  if (!grid || wired.has(grid)) return
  wired.add(grid)
  grid.addEventListener('beforekeydown', (e) => void onKey(grid, (e as CustomEvent<KeyDetail>).detail))
}

async function onKey(grid: HTMLRevoGridElement, { original: key, edit, focus }: KeyDetail): Promise<void> {
  if (key.key !== 'Enter' || key.isComposing || key.shiftKey || key.ctrlKey || key.metaKey || key.altKey) return
  if (edit || !focus) return
  const focused = await grid.getFocused()
  if (!focused?.column) return
  const { column, model, cell, colType, rowType } = focused
  const readonly =
    typeof column.readonly === 'function'
      ? column.readonly({
          prop: column.prop,
          model,
          data: await grid.getSource(rowType),
          column,
          rowIndex: cell.y,
          colIndex: cell.x,
          colType,
          type: rowType,
          value: model[column.prop],
        })
      : !!column.readonly
  // The key RevoGrid sends itself to move on after a save; it listens on the document.
  if (readonly) document.dispatchEvent(new KeyboardEvent('keydown', { key: 'ArrowDown', code: 'ArrowDown' }))
}

function trimTrailingRows(e: Event) {
  const rows = (e as CustomEvent<{ parsed: string[][] }>).detail.parsed
  while (rows.length > 1 && rows[rows.length - 1].every((v) => v === '')) rows.pop()
}

/** A paste from a spreadsheet ends with a line break, which RevoGrid reads as one more empty row
 * and pastes as blanks into the row below: empty rows at the end are dropped. A ref callback for
 * the element around the grid, where the paste event bubbles; the same listener is added once. */
export function trimPastes(el: HTMLDivElement | null): void {
  el?.addEventListener('beforepasteapply', trimTrailingRows)
}
