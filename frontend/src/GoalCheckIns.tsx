import { useState } from 'react'
import type { GoalCheckIn } from './api'
import { formatNumber } from './amounts'
import { STATUS, percent } from './goals'
import { FIELD } from './limits'

// A goal's check-ins (ADR 0042): its status, a comment and its key results' values as they stood,
// newest first. A check-in saves the goal as edited, then records it.

const DAY = new Intl.DateTimeFormat('en-GB', { day: 'numeric', month: 'short', year: 'numeric' })

export default function GoalCheckIns({
  checkIns,
  people,
  canCheckIn,
  busy,
  onCheckIn,
}: {
  checkIns: GoalCheckIn[]
  people: Map<string, string>
  canCheckIn: boolean
  busy: boolean
  onCheckIn: (comment: string) => void
}) {
  const [comment, setComment] = useState('')
  return (
    <div className="gl-block">
      <div className="gl-block-head">
        <strong>Check-ins</strong>
      </div>
      {canCheckIn && (
        <div className="gl-checkin">
          <input
            className="su-input"
            aria-label="Check-in comment"
            placeholder="Comment"
            value={comment}
            maxLength={FIELD.comment}
            onChange={(e) => setComment(e.target.value)}
          />
          <button type="button" className="su-btn" disabled={busy} onClick={() => onCheckIn(comment)}>
            Check in
          </button>
        </div>
      )}
      {checkIns.length === 0 ? (
        <p className="gl-note">No check-ins.</p>
      ) : (
        <ol className="gl-timeline">
          {checkIns.map((c, n) => (
            <li key={`${c.at}/${n}`}>
              <span className={`gl-status st-${c.status ?? 'none'}`}>
                <i />
                {c.status ? STATUS[c.status] : 'No status'}
              </span>
              <span className="gl-tl-when">{DAY.format(new Date(c.at))}</span>
              <span className="gl-tl-pct">{percent(c.progress === null ? null : Number(c.progress))}</span>
              <span className="gl-tl-text">
                {c.comment && <span>{c.comment}</span>}
                {c.key_results.length > 0 && (
                  <span className="gl-tl-values">
                    {c.key_results
                      .map((k) => `${k.name} ${k.value === null ? '–' : formatNumber(k.value)}${k.unit ? ` ${k.unit}` : ''}`)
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
