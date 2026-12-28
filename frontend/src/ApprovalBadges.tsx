import { plural, t } from '@lingui/core/macro'
import type { Action } from './api'

export type HrReview = 'waiting' | 'confirmed'

function blockReason(hrReview?: HrReview | null, smallGroups?: number): string {
  const small = (smallGroups ?? 0) > 0
  if (hrReview === 'waiting' && small) {
    return t`HR hasn’t confirmed its pay yet, and it has personnel costs of fewer people than HR’s minimum.`
  }
  if (hrReview === 'waiting') {
    return t`HR hasn’t confirmed this cost center’s pay yet.`
  }
  return t`Personnel costs of fewer people than HR’s minimum; HR charges them elsewhere first.`
}

/** HR's pay review state and small-group warning pills, shown on Status and beside Approve. */
export function ApprovalPills({ hrReview, smallGroups }: { hrReview?: HrReview | null; smallGroups?: number }) {
  const small = smallGroups ?? 0
  return (
    <>
      {hrReview === 'waiting' && (
        <span className="su-pill in_progress" title={t`HR hasn’t confirmed this cost center’s pay yet. Approval waits for HR.`}>
          {t`Waiting for HR`}
        </span>
      )}
      {hrReview === 'confirmed' && (
        <span className="su-pill approved" title={t`HR confirmed this cost center’s pay.`}>
          {t`HR confirmed`}
        </span>
      )}
      {small > 0 && (
        <span
          className="su-pill overdue-soft"
          title={t`Personnel costs of fewer people than HR’s minimum. HR charges them elsewhere before approval and closing.`}
        >
          {plural(small, { one: 'Small group', other: '# small groups' })}
        </span>
      )}
    </>
  )
}

/** A disabled Approve button for an approver when HR review or a small group blocks approval. */
export function BlockedApprove({
  actions,
  hrReview,
  smallGroups,
}: {
  actions: Action[]
  hrReview?: HrReview | null
  smallGroups?: number
}) {
  const blocked = hrReview === 'waiting' || (smallGroups ?? 0) > 0
  if (!blocked || !actions.includes('reject') || actions.includes('approve')) return null
  return (
    <button type="button" className="su-btn primary sm" disabled title={blockReason(hrReview, smallGroups)}>
      {t`Approve`}
    </button>
  )
}
