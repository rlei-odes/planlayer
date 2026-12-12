import { useEffect, useState, type ReactNode } from 'react'
import { api, errorText } from './api'
import Select from './Select'
import { DIMENSION_LABEL } from './setupGuide'
import { type SetupDraft } from './setupTypes'

// Sales planning on the setup page (ADR 0043): what the sales sheet's lines are made of, the
// figures planned, and the entities whose sales the round plans. On or off is the module's
// switch on the step.

type Sales = NonNullable<SetupDraft['sales']>
type Dimension = Sales['outer']
type Figure = Sales['figures'][number]

const DIMENSIONS = Object.keys(DIMENSION_LABEL) as Dimension[]
const NONE = 'none'

// The three ways companies plan sales, as starting points for the dimensions.
const PRESETS: { label: string; hint: string; outer: Dimension; inner: Dimension | null }[] = [
  { label: 'By business line', hint: 'Order types or product lines, a short list', outer: 'business_line', inner: null },
  { label: 'By customer', hint: 'Each customer with its business lines', outer: 'customer', inner: 'business_line' },
  { label: 'By product', hint: 'Product groups', outer: 'product', inner: null },
]

const FIGURES: { figure: Figure; label: string; hint: string }[] = [
  { figure: 'sales', label: 'Sales', hint: 'Invoiced sales, by invoice month.' },
  { figure: 'order_intake', label: 'Order intake', hint: 'Orders received, by order month, on the same lines.' },
]

export function SalesSetup({ draft, setDraft, was }: { draft: SetupDraft; setDraft: (d: SetupDraft) => void; was?: ReactNode }) {
  const sales = draft.sales ?? null
  const [entities, setEntities] = useState<{ code: string; name: string }[] | null>(null)
  const [error, setError] = useState<string | null>(null)
  useEffect(() => {
    api.members('entities').then(
      (rows) => setEntities(rows.filter((r) => !r.is_group && r.code !== '-').map((r) => ({ code: r.code, name: r.name }))),
      (e: unknown) => setError(errorText(e)),
    )
  }, [])
  if (!sales) return null
  const set = (next: Partial<Sales>) => setDraft({ ...draft, sales: { ...sales, ...next } })
  const chosen = new Set(sales.entities)
  const toggleFigure = (f: Figure, on: boolean) => {
    const figures = FIGURES.map((x) => x.figure).filter((x) => (x === f ? on : sales.figures.includes(x)))
    if (figures.length > 0) set({ figures })
  }

  return (
    <>
      <section className="su-card">
        <h3>Lines {was}</h3>
        <p className="su-hint">What each line of the sales sheet is. The outer dimension groups the lines when there are two.</p>
        <div className="sl-presets">
          {PRESETS.map((p) => (
            <button
              key={p.label}
              type="button"
              className={`su-btn sm${sales.outer === p.outer && sales.inner === p.inner ? ' primary' : ''}`}
              title={p.hint}
              onClick={() => set({ outer: p.outer, inner: p.inner })}
            >
              {p.label}
            </button>
          ))}
        </div>
        <div className="su-body sl-dims">
          <label className="su-field">
            Outer
            <Select
              label="Outer dimension"
              value={sales.outer}
              options={DIMENSIONS.map((d) => ({ value: d, label: DIMENSION_LABEL[d] }))}
              onChange={(d) => set({ outer: d, inner: sales.inner === d ? null : sales.inner })}
            />
          </label>
          <label className="su-field">
            Inner
            <Select
              label="Inner dimension"
              value={sales.inner ?? NONE}
              options={[
                { value: NONE, label: 'None' },
                ...DIMENSIONS.filter((d) => d !== sales.outer).map((d) => ({ value: d, label: DIMENSION_LABEL[d] })),
              ]}
              onChange={(d) => set({ inner: d === NONE ? null : (d as Dimension) })}
            />
          </label>
        </div>
        <div className="su-body">
          {FIGURES.map((f) => (
            <label key={f.figure} className={`wf-mode${sales.figures.includes(f.figure) ? ' on' : ''}`}>
              <input type="checkbox" checked={sales.figures.includes(f.figure)} onChange={(e) => toggleFigure(f.figure, e.target.checked)} />
              <span>
                <strong>{f.label}</strong>
                <span className="su-hint">{f.hint}</span>
              </span>
            </label>
          ))}
        </div>
      </section>
      <section className="su-card">
        <h3>Entities</h3>
        <p className="su-hint">The entities whose sales the round plans, one sheet each. Sales planners and approvers are set on the Responsibilities page.</p>
        {error && <div className="su-note error">{error}</div>}
        <div className="su-body sl-entities">
          {(entities ?? []).map((e) => (
            <label key={e.code} className="su-check">
              <input
                type="checkbox"
                checked={chosen.has(e.code)}
                onChange={(ev) =>
                  set({ entities: ev.target.checked ? [...sales.entities, e.code].sort() : sales.entities.filter((c) => c !== e.code) })
                }
              />
              <span className="pl-code">{e.code}</span> {e.name}
            </label>
          ))}
        </div>
      </section>
    </>
  )
}
