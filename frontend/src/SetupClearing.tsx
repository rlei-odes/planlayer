import { plural, t } from '@lingui/core/macro'
import { number } from './amounts'
import { STATUS_WORD, type Status } from './api'
import type { ClearingOut } from './schema'
import { locked } from './setupShared'

// What a setup save in an open round clears (ADR 0014): plan values on accounts marked not
// planned, outside an account set or the module's accounts, or in months a forecast closes. Shown
// in the save bar until the controller clears and saves, or changes the draft.

const MOST = 6

function statusText(status: string): string {
  return status === 'disabled' ? t`not planned` : (STATUS_WORD[status as Status] ?? status)
}

function listed(items: string[]): string {
  const shown = items.slice(0, MOST).join(', ')
  return items.length > MOST ? t`${shown} and ${{ count: items.length - MOST }} more` : shown
}

export default function ClearingNotice({ clearing }: { clearing: ClearingOut }) {
  const blocking = locked(clearing)
  const values = plural(
    { count: clearing.cells },
    { one: `${{ number: number(clearing.cells) }} plan value`, other: `${{ number: number(clearing.cells) }} plan values` },
  )
  const centers = plural({ count: clearing.cost_centers.length }, { one: '# cost center', other: '# cost centers' })
  if (blocking.length > 0)
    return (
      <span className="su-savebar-clearing" role="alert">
        {t`Saving clears: ${values} on ${centers}. Reopen these first:`}{' '}
        {listed(blocking.map((c) => `${c.code} ${c.name} (${statusText(c.status)})`))}.
      </span>
    )
  return (
    <span className="su-savebar-clearing" role="alert">
      {t`Saving clears: ${values} on ${centers}.`} {listed(clearing.cost_centers.map((c) => `${c.code} ${c.name} (${c.cells})`))}.{' '}
      {t`The change log keeps them.`}
    </span>
  )
}
