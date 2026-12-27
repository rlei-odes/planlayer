import { t } from '@lingui/core/macro'
import type { GoalCheckIn, GoalStatus } from './api'
import { formatNumber } from './amounts'
import Select from './Select'
import { STATUS, STATUSES, percent } from './goals'
import { FIELD } from './limits'
import { DATE_LOCALE } from './locale'

// A goal's check-ins (ADR 0042): its status, a comment and its key results' values as they stood,
// newest first. "+ Check-in" adds a new one on top; Save records it with the goal.

const DAY = new Intl.DateTimeFormat(DATE_LOCALE, { day: 'numeric', month: 'short', year: 'numeric' })

export default function GoalCheckIns({
  checkIns,
  people,
  canCheckIn,
  draft,
  status,
  progress,
  onDraft,
  onStatus,
}: {
  checkIns: GoalCheckIn[]
  people: Map<string, string>
  canCheckIn: boolean
  /** The new check-in's comment; null: none added. */
  draft: string | null
  status: GoalStatus | ''
  /** The goal's progress as edited, 0 to 1. */
  progress: number | null
  onDraft: (comment: string | null) => void
  onStatus: (status: GoalStatus | '') => void
}) {
  return (
    <div className="gl-block">
      <div className="gl-block-head">
        <strong>{t`Check-ins`}</strong>
        {canCheckIn && draft === null && (
          <button type="button" className="su-btn ghost sm" onClick={() => onDraft('')}>
            {t`+ Check-in`}
          </button>
        )}
      </div>
      {draft === null && checkIns.length === 0 ? (
        <p className="gl-note">{t`No check-ins.`}</p>
      ) : (
        <ol className="gl-timeline">
          {draft !== null && (
            <li className="gl-tl-new">
              <Select
                variant="compact"
                label={t`Status`}
                value={status}
                placeholder={t`No status`}
                onChange={onStatus}
                options={[
                  { value: '' as const, label: t`No status` },
                  ...STATUSES.map((s) => ({ value: s, label: STATUS[s], dot: `goal-${s}` })),
                ]}
              />
              <span className="gl-tl-when">{t`New`}</span>
              <span className="gl-tl-pct">{percent(progress)}</span>
              <input
                className="su-input"
                aria-label={t`Check-in comment`}
                placeholder={t`Comment`}
                value={draft}
                maxLength={FIELD.comment}
                autoFocus
                onChange={(e) => onDraft(e.target.value)}
              />
              <button
                type="button"
                className="su-icon"
                aria-label={t`Remove the new check-in`}
                title={t`Remove`}
                onClick={() => onDraft(null)}
              >
                ×
              </button>
            </li>
          )}
          {checkIns.map((c, n) => (
            <li key={`${c.at}/${n}`}>
              <span className={`gl-status st-${c.status ?? 'none'}`}>
                <i />
                {c.status ? STATUS[c.status] : t`No status`}
              </span>
              <span className="gl-tl-when">{DAY.format(new Date(c.at))}</span>
              <span className="gl-tl-pct">{percent(c.progress === null ? null : Number(c.progress))}</span>
              <span className="gl-tl-text">
                {c.comment && <span>{c.comment}</span>}
                {c.key_results.length > 0 && (
                  <span className="gl-tl-values">
                    {c.key_results
                      .map((k) => `${k.name} ${k.value == null ? '–' : `${formatNumber(k.value)}${k.unit ? ` ${k.unit}` : ''}`}`)
                      .join(' · ')}
                  </span>
                )}
              </span>
              <span className="gl-tl-who">{c.actor ? (people.get(c.actor) ?? c.actor) : ''}</span>
            </li>
          ))}
        </ol>
      )}
    </div>
  )
}
