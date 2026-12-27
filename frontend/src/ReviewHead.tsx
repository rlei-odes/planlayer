import { t } from '@lingui/core/macro'
import type { ReactNode } from 'react'
import type { ReviewAt } from './api'
import PageHeader from './PageHeader'
import type * as S from './schema'
import Select from './Select'

// The head the review pages share (ADR 0037): the node, picked in the cost center tree as far as
// the user reads it, and the comparison column deviations are measured from. Both carry over
// between Overview and Deviations.

export default function ReviewHead({
  eyebrow,
  node,
  nodes,
  comparisons,
  reference,
  at,
  onAt,
  sub,
  actions,
  tabs,
}: {
  eyebrow: string
  node: S.NodeOut
  nodes: S.NodeOut[]
  comparisons: S.ComparisonOut[]
  reference: number | null
  at: ReviewAt
  onAt: (at: ReviewAt) => void
  sub?: ReactNode
  actions?: ReactNode
  tabs?: ReactNode
}) {
  return (
    <PageHeader
      eyebrow={eyebrow}
      title={
        <Select
          variant="title"
          label={t`Node`}
          value={node.code}
          searchable
          options={nodes.map((n) => ({
            value: n.code,
            label: n.is_group ? n.name : `${n.code} ${n.name}`,
            hint: n.is_group ? n.code : undefined,
            depth: n.depth,
            strong: n.is_group,
          }))}
          onChange={(code) => onAt({ ...at, node: code })}
        />
      }
      sub={sub}
      actions={
        <>
          {comparisons.length > 0 && (
            <Select
              className="rv-ref-select"
              label={t`Reference`}
              value={String(reference ?? 0)}
              options={comparisons.map((c, i) => ({ value: String(i), label: t`Against ${{ label: c.label }}` }))}
              onChange={(i) => onAt({ ...at, reference: Number(i) })}
            />
          )}
          {actions}
        </>
      }
      tabs={tabs}
    />
  )
}
