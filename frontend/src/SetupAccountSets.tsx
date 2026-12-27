import { plural, t } from '@lingui/core/macro'
import { useState } from 'react'
import { assign, filterTree, plannedOf, setOf } from './scope'
import Select from './Select'
import { FIELD } from './limits'
import { Name, type Props } from './ScopeTabs'

// Cost center planning's account sets (ADR 0014): named lists of accounts, assigned to a node of
// the cost center tree or a single cost center; the nearest assignment above a cost center wins.
// The accounts of each set are ticked in the Accounts table.

export function AccountSetsTab({ draft, setDraft, rows, sourceName, was }: Omit<Props, 'fiscalYear'>) {
  const [query, setQuery] = useState('')
  const [newSet, setNewSet] = useState('')
  const sets = draft.account_sets ?? []
  const planned = plannedOf(draft, rows)
  const leaves = rows.filter((r) => !r.is_group)
  const q = query.trim().toLowerCase()
  const shown = filterTree(rows, (r) => !r.is_group && planned.has(r.code) && (!q || `${r.code} ${r.name}`.toLowerCase().includes(q)))

  function addSet() {
    const name = newSet.trim()
    if (!name || sets.some((s) => s.name === name)) return
    setDraft({ ...draft, account_sets: [...sets, { name, accounts: [], assigned_to: [] }] })
    setNewSet('')
  }

  return (
    <section className="su-card sc-card">
      <div className="sc-head">
        <div>
          <h3>
            {t`Account sets`} {was}
          </h3>
          <p className="su-hint">{t`The accounts a kind of cost center plans. The nearest set above applies; without one, every account.`}</p>
        </div>
        <div className="sc-tools">
          <input
            maxLength={FIELD.search}
            className="su-input sc-filter"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder={t`Filter`}
            aria-label={t`Filter cost centers`}
          />
        </div>
      </div>
      <div className="sc-sets">
        {sets.map((s) => (
          <span className="su-chip" key={s.name}>
            {s.name}
            <span className="ink-3">
              {' '}
              · {plural({ count: s.accounts.length }, { one: '# account', other: '# accounts' })} ·{' '}
              {(s.assigned_to ?? []).length
                ? t({
                    message: `on ${{ cost_centers: (s.assigned_to ?? []).join(', ') }}`,
                    comment: 'the cost centers an account set is assigned to',
                  })
                : t`not assigned`}
            </span>
            <button
              type="button"
              aria-label={t`Remove account set ${{ name: s.name }}`}
              onClick={() => setDraft({ ...draft, account_sets: sets.filter((x) => x.name !== s.name) })}
            >
              ✕
            </button>
          </span>
        ))}
        {sets.length === 0 && <span className="su-hint">{t`No account sets.`}</span>}
        <form
          className="sc-newset"
          onSubmit={(e) => {
            e.preventDefault()
            addSet()
          }}
        >
          <input
            maxLength={FIELD.title}
            className="su-input"
            value={newSet}
            onChange={(e) => setNewSet(e.target.value)}
            placeholder={t`New set, e.g. Administration`}
            aria-label={t`New account set`}
          />
          <button type="submit" className="su-btn sm" disabled={!newSet.trim()}>
            {t`Add set`}
          </button>
        </form>
      </div>
      <div className="tbl-scroll">
        <table className="tbl sc-table">
          <thead>
            <tr>
              <th>{t`Cost center`}</th>
              <th className="sc-set-col">{t`Account set`}</th>
            </tr>
          </thead>
          <tbody>
            {shown.map((r) => {
              const { own, inherited } = setOf(sets, rows, r.code)
              return (
                <tr key={r.code} className={r.is_group ? 'node' : undefined}>
                  <td>
                    <Name row={r} sourceName={sourceName} />
                  </td>
                  <td className="sc-set-col">
                    <Select
                      variant="compact"
                      label={t`Account set of ${{ code: r.code }}`}
                      value={own ?? ''}
                      options={[
                        {
                          value: '',
                          label: inherited ? t`Inherited: ${{ set: inherited.set }} (${{ from: inherited.from }})` : t`All accounts`,
                        },
                        ...sets.map((s) => ({ value: s.name, label: s.name })),
                      ]}
                      onChange={(name) => setDraft({ ...draft, account_sets: assign(sets, r.code, name || null) })}
                    />
                  </td>
                </tr>
              )
            })}
            {shown.length === 0 && (
              <tr>
                <td colSpan={2} className="su-empty">
                  {t`No planned cost center matches.`}
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
      <p className="su-hint sc-foot">{t`Planned cost centers only: ${{ count: planned.size }} of ${{ total: leaves.length }}.`}</p>
    </section>
  )
}
