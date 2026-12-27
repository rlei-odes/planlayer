import { t } from '@lingui/core/macro'
import { useState } from 'react'
import { type SalesAddable, type SalesGrid } from './api'
import { useBusy } from './busy'
import { FIELD } from './limits'
import Select from './Select'

// Adding to the sales sheet (ADR 0043): a line of the round's dimensions, e.g. a customer lifted
// out of Other customers, or a prospect, a customer not yet won, named by the planner.

const LABEL: Record<SalesGrid['outer'], string> = {
  business_line: t`business line`,
  customer: t`customer`,
  product: t`product`,
  country: t`country`,
}

export default function SalesAddLine({
  grid,
  addable,
  onAddLine,
  onAddProspect,
}: {
  grid: SalesGrid
  addable: SalesAddable
  onAddLine: (outer: string, inner: string | null) => Promise<boolean>
  onAddProspect: (name: string, other: string | null) => Promise<boolean>
}) {
  const [outer, setOuter] = useState('')
  const [inner, setInner] = useState('')
  const [name, setName] = useState('')
  const [other, setOther] = useState('')
  const { busy, lock } = useBusy()
  const two = grid.inner !== null
  const customers = grid.outer === 'customer' || grid.inner === 'customer'
  // The dimension beside customers on a line with two: what a prospect's line names too.
  const otherDim = grid.outer === 'customer' ? grid.inner : grid.outer
  const otherOptions = grid.outer === 'customer' ? addable.inner : addable.outer
  const options = (members: SalesAddable['outer']) =>
    members.map((m) => ({ value: m.code, label: m.name, hint: m.code.startsWith('-') ? '' : m.code }))

  return (
    <div className="sl-add">
      <span className="sl-add-group">
        <Select
          variant="compact"
          label={t`New line: ${{ dimension: LABEL[grid.outer] }}`}
          placeholder={LABEL[grid.outer]}
          value={outer}
          searchable
          options={options(addable.outer)}
          onChange={setOuter}
        />
        {two && grid.inner && (
          <Select
            variant="compact"
            label={t`New line: ${{ dimension: LABEL[grid.inner] }}`}
            placeholder={LABEL[grid.inner]}
            value={inner}
            searchable
            options={options(addable.inner)}
            onChange={setInner}
          />
        )}
        <button
          type="button"
          className="su-btn sm"
          disabled={busy || !outer || (two && !inner)}
          onClick={() =>
            void lock(async () => {
              if (await onAddLine(outer, two ? inner : null)) {
                setOuter('')
                setInner('')
              }
            })
          }
        >
          {t`Add line`}
        </button>
      </span>
      {customers && (
        <span className="sl-add-group">
          <input
            className="su-input sl-prospect"
            maxLength={FIELD.title}
            placeholder={t`New customer’s name`}
            aria-label={t`Prospect’s name`}
            value={name}
            onChange={(e) => setName(e.target.value)}
          />
          {two && otherDim && (
            <Select
              variant="compact"
              label={t`Prospect: ${{ dimension: LABEL[otherDim] }}`}
              placeholder={LABEL[otherDim]}
              value={other}
              searchable
              options={options(otherOptions)}
              onChange={setOther}
            />
          )}
          <button
            type="button"
            className="su-btn sm"
            disabled={busy || !name.trim() || (two && !other)}
            onClick={() =>
              void lock(async () => {
                if (await onAddProspect(name.trim(), two ? other : null)) {
                  setName('')
                  setOther('')
                }
              })
            }
          >
            {t`Add prospect`}
          </button>
        </span>
      )}
    </div>
  )
}
