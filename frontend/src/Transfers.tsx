import { t } from '@lingui/core/macro'
import { useState } from 'react'
import type { Transfer } from './api'
import { FIELD } from './limits'
import { DATE_LOCALE } from './locale'

// Transfers of positions (ADR 0021) as lists show them: one transfer as a line, the control to
// accept or decline one, and the card of transfers waiting for a cost center.

const DAY = new Intl.DateTimeFormat(DATE_LOCALE, { day: 'numeric', month: 'short', year: 'numeric', timeZone: 'UTC' })

/** One transfer in a list: who, from where to where, and when. */
export function TransferLine({ transfer: x }: { transfer: Transfer }) {
  return (
    <span className="tr-line">
      <span className="tr-who">
        <span className="pl-code">{x.position_code}</span>
        <strong>{x.person_name ?? t`Vacancy`}</strong>
        <span className="ink-3">
          {' '}
          · {x.title} · {x.staff_type_name}, {x.staff_category_name}
          {x.contract_percent ? ` · ${Number(x.contract_percent)} %` : ''}
        </span>
      </span>
      <span className="tr-route">
        <span className="pl-code">{x.from_code}</span> {x.from_name} <span className="tr-arrow-txt">→</span>{' '}
        <span className="pl-code">{x.to_code}</span> {x.to_name}
        <span className="ink-3">
          {' · '}
          {x.starts ? t`from ${{ date: DAY.format(new Date(x.starts)) }}` : t`whole year`}
          {' · '}
          {t`proposed by ${{ name: x.proposed_by }}`}
        </span>
      </span>
      {x.note && <span className="tr-note">“{x.note}”</span>}
    </span>
  )
}

/** Accept, or decline with an optional reason, for the receiving side. */
export function TransferDecision({
  transfer: x,
  busy,
  onDecide,
}: {
  transfer: Transfer
  busy: boolean
  onDecide: (x: Transfer, accept: boolean, reason?: string) => void
}) {
  const [declining, setDeclining] = useState(false)
  const [reason, setReason] = useState('')
  if (declining)
    return (
      <span className="tr-actions">
        <input
          maxLength={FIELD.comment}
          className="su-input"
          placeholder={t`Reason (optional)`}
          value={reason}
          autoFocus
          onChange={(e) => setReason(e.target.value)}
        />
        <button type="button" className="su-btn ghost sm" onClick={() => setDeclining(false)}>
          {t`Cancel`}
        </button>
        <button
          type="button"
          className="su-btn sm danger"
          disabled={busy}
          onClick={() => {
            onDecide(x, false, reason)
            setDeclining(false)
            setReason('')
          }}
        >
          {t`Decline`}
        </button>
      </span>
    )
  return (
    <span className="tr-actions">
      <button type="button" className="su-btn ghost sm" disabled={busy} onClick={() => setDeclining(true)}>
        {t`Decline…`}
      </button>
      <button type="button" className="su-btn primary sm" disabled={busy} onClick={() => onDecide(x, true)}>
        {t`Accept`}
      </button>
    </span>
  )
}

/** Transfers proposed to a cost center: the receiving side accepts or declines each. */
export function IncomingTransfers({
  transfers,
  busy,
  onDecide,
}: {
  transfers: Transfer[]
  busy: boolean
  onDecide: (x: Transfer, accept: boolean, reason?: string) => void
}) {
  return (
    <section className="su-card tr-incoming">
      <div className="fw-card-head">
        <h3>
          {t`Transfers to this cost center`} <span className="ink-3">{transfers.length}</span>
        </h3>
        <span className="su-hint">{t`The positions stay on the sending cost center until accepted.`}</span>
      </div>
      <ul className="tr-list">
        {transfers.map((x) => (
          <li key={x.transfer_id}>
            <TransferLine transfer={x} />
            {x.can_decide ? (
              <TransferDecision transfer={x} busy={busy} onDecide={onDecide} />
            ) : (
              <span className="su-hint">{t`Waits for the cost center’s planners`}</span>
            )}
          </li>
        ))}
      </ul>
    </section>
  )
}
