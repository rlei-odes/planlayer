import { t } from '@lingui/core/macro'
import type { GoalCheckIn, GoalStatus } from './api'
import { formatNumber } from './amounts'
import { STATUS, percent } from './goals'
import { FIELD } from './limits'
import { DATE_LOCALE } from './locale'

// A goal's check-ins (ADR 0042): recorded snapshots of status, comment and key result values,
// newest first. Ticking "Record as check-in" adds a snapshot on Save using the goal's status and
// key results above.

const DAY = new Intl.DateTimeFormat(DATE_LOCALE, { day: 'numeric', month: 'short', year: 'numeric' })

export default function GoalCheckIns({
  checkIns,
  people,
  canCheckIn,
  draft,
  status,
  progress,
  onToggle,
  onComment,
}: {
  checkIns: GoalCheckIn[]
  people: Map<string, string>
  canCheckIn: boolean
  /** The new check-in's comment; null: no check-in recorded on Save. */
  draft: string | null
  status: GoalStatus | ''
  /** The goal's progress as edited, 0 to 1. */
  progress: number | null
  onToggle: (on: boolean) => void
  onComment: (comment: string) => void
}) {
  return (
    <div className="gl-block">
      <div className="gl-block-head">
        <strong>{t`Check-in history`}</strong>
        {canCheckIn && (
          <label className="gl-ci-toggle">
            <input type="checkbox" checked={draft !== null} onChange={(e) => onToggle(e.target.checked)} />
            <span>{t`Record as check-in`}</span>
          </label>
        )}
      </div>
      {canCheckIn && <p className="gl-note">{t`Snapshots the status and key results into the history below when you save.`}</p>}
      {draft === null && checkIns.length === 0 ? (
        <p className="gl-note">{t`No check-ins yet.`}</p>
      ) : (
        <ol className="gl-timeline">
          {draft !== null && (
            <li className="gl-tl-new">
              <span className={`gl-status st-${status || 'none'}`}>
                <i />
                {status ? STATUS[status] : t`No status`}
              </span>
              <span className="gl-tl-when">{t`On save`}</span>
              <span className="gl-tl-pct">{percent(progress)}</span>
              <input
                className="su-input"
                aria-label={t`Check-in comment`}
                placeholder={t`Optional note for this check-in`}
                value={draft}
                maxLength={FIELD.comment}
                onChange={(e) => onComment(e.target.value)}
              />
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
