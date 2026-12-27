import { t } from '@lingui/core/macro'
import { useEffect, useState } from 'react'
import { useLatest } from './latest'
import { api, type Account, type PlanningUnit, errorText } from './api'
import Select from './Select'
import { useCloseGuard } from './closeGuard'

// Where an item list goes (ADR 0036): a cost center the user plans in the round and an account
// it plans there. Starts a new list, or moves one.

export default function ItemListPlace({
  version,
  roundName,
  title,
  sub,
  action,
  from,
  onPick,
  onClose,
}: {
  version: string
  roundName: string
  title: string
  sub: string
  action: string
  from?: { costCenter: string; account: string }
  onPick: (costCenter: string, account: string) => Promise<void>
  onClose: () => void
}) {
  const [units, setUnits] = useState<PlanningUnit[] | null>(null)
  const [costCenter, setCostCenter] = useState(from?.costCenter ?? '')
  const latest = useLatest()
  const [accounts, setAccounts] = useState<Account[]>([])
  const [account, setAccount] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    api.costCenters(version).then(
      (all) => setUnits(all.filter((u) => u.can_write)),
      (e: unknown) => setError(errorText(e)),
    )
  }, [version])

  useEffect(() => {
    if (!costCenter) return
    latest(api.accounts(version, costCenter)).then(setAccounts, (e: unknown) => setError(errorText(e)))
  }, [version, costCenter, latest])

  const same = from && from.costCenter === costCenter && from.account === account
  async function pick() {
    setBusy(true)
    try {
      await onPick(costCenter, account)
    } catch (e) {
      setError(errorText(e))
      setBusy(false)
    }
  }

  // Nothing typed here is lost on closing: Escape and focus only (closeGuard.tsx).
  const { keyDown, dialogRef } = useCloseGuard(false, onClose)

  return (
    <div className="il-backdrop" role="presentation" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div
        className="il-dialog il-export"
        role="dialog"
        aria-modal="true"
        aria-labelledby="il-place-title"
        ref={dialogRef}
        tabIndex={-1}
        onKeyDown={keyDown}
      >
        <header className="il-head">
          <div>
            <div className="su-eyebrow">{t`Item lists · ${roundName}`}</div>
            <h3 id="il-place-title">{title}</h3>
            <div className="ink-3 il-sub">{sub}</div>
          </div>
          <button type="button" className="su-icon" aria-label={t`Close`} title={t`Close (Esc)`} onClick={onClose}>
            ×
          </button>
        </header>
        <div className="il-body il-place-body">
          <label className="su-field">
            {t`Cost center`}
            <Select
              label={t`Cost center`}
              value={costCenter}
              searchable
              placeholder={units?.length === 0 ? t`No cost center you plan in this round` : t`Choose a cost center`}
              disabled={!units?.length}
              options={(units ?? []).map((u) => ({ value: u.code, label: `${u.code} ${u.name}` }))}
              onChange={(c) => {
                setCostCenter(c)
                setAccount('')
              }}
            />
          </label>
          <label className="su-field">
            {t`Account`}
            <Select
              label={t`Account`}
              value={account}
              searchable
              placeholder={costCenter ? t`Choose an account` : t`Choose a cost center first`}
              disabled={!costCenter}
              options={accounts.map((a) => ({ value: a.code, label: `${a.code} ${a.name}` }))}
              onChange={setAccount}
            />
          </label>
          {error && <div className="su-note error">{error}</div>}
        </div>
        <footer className="il-foot">
          <span className="su-hint">{t`Accounts the cost center plans in this round.`}</span>
          <button type="button" className="su-btn ghost" onClick={onClose}>
            {t`Cancel`}
          </button>
          <button type="button" className="su-btn primary" disabled={!costCenter || !account || same || busy} onClick={() => void pick()}>
            {action}
          </button>
        </footer>
      </div>
    </div>
  )
}
