import { useState } from 'react'
import { api, errorText, type GoalBoard, type GoalTakenOver } from './api'
import ConfirmButton from './ConfirmButton'
import { STATUS, percent } from './goals'

// Open goals of the year before, taken over until those responsible keep or discard them
// (ADR 0044). Kept, a goal becomes this year's as it stood; discarded, it ends.

function order(a: GoalTakenOver, b: GoalTakenOver): number {
  return (
    a.entity_code.localeCompare(b.entity_code) ||
    (a.level === b.level ? 0 : a.level === 'entity' ? -1 : 1) ||
    (a.cost_center_code ?? '').localeCompare(b.cost_center_code ?? '', 'en', { numeric: true }) ||
    a.goal_id - b.goal_id
  )
}

export default function GoalsTakenOver({
  version,
  board,
  onBoard,
  onError,
}: {
  version: string
  board: GoalBoard
  onBoard: (board: GoalBoard) => void
  onError: (error: string | null) => void
}) {
  const [busy, setBusy] = useState<number | null>(null)
  const ccNames = new Map(board.cost_centers.map((c) => [c.code, c.name]))
  const rows = [...board.taken_over].sort(order)
  if (!rows.length) return null

  async function decide(goalId: number, keep: boolean) {
    setBusy(goalId)
    onError(null)
    try {
      onBoard(await api.takeOverGoal(version, goalId, keep))
    } catch (e) {
      onError(errorText(e))
    } finally {
      setBusy(null)
    }
  }

  return (
    <section className="gl-section" aria-labelledby="gl-taken">
      <header className="gl-head">
        <h3 id="gl-taken">Taken over from {board.round.fiscal_year - 1}</h3>
        <span className="su-hint">{rows.length === 1 ? '1 goal' : `${rows.length} goals`}</span>
      </header>
      <div className="gl-rows">
        {rows.map((t) => {
          const cc = t.cost_center_code
          const meta = [cc ? `${cc} ${ccNames.get(cc) ?? ''}` : null, t.owner?.name, t.kind === 'operative' ? 'Operative' : null]
            .filter(Boolean)
            .join(' · ')
          return (
            <div key={t.goal_id} className={`gl-row taken lv-${t.level === 'entity' ? 'entity' : 'goal'}`}>
              <span className="gl-tip">{t.level === 'entity' ? t.entity_code : (cc ?? '')}</span>
              <span className="gl-band">
                <span className="gl-main">
                  <strong>{t.title}</strong>
                  <span className="gl-meta">{meta}</span>
                </span>
                <span className={`gl-status st-${t.status ?? 'none'}`}>
                  <i />
                  {t.status ? STATUS[t.status] : 'No status'}
                </span>
                <span className="gl-pct">{t.progress === null ? '' : percent(Number(t.progress))}</span>
                <span className="gl-decide">
                  {t.can_decide && (
                    <>
                      <button
                        type="button"
                        className="su-btn sm"
                        aria-label={`Keep ${t.title}`}
                        disabled={busy !== null}
                        onClick={() => void decide(t.goal_id, true)}
                      >
                        Keep
                      </button>
                      <ConfirmButton
                        label="Discard"
                        confirmLabel="Discard goal"
                        ariaLabel={`Discard ${t.title}`}
                        className="su-btn ghost sm"
                        disabled={busy !== null}
                        onConfirm={() => decide(t.goal_id, false)}
                      />
                    </>
                  )}
                </span>
              </span>
            </div>
          )
        })}
      </div>
    </section>
  )
}
