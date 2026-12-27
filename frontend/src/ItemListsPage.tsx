import { t } from '@lingui/core/macro'
import { Trans } from '@lingui/react/macro'
import { useCallback, useEffect, useState } from 'react'
import { useLatest } from './latest'
import { display } from './amounts'
import { api, type ItemList, type ListSummary, type Version, errorText } from './api'
import ItemListEditor from './ItemListEditor'
import ItemListExport from './ItemListExport'
import ItemListPlace from './ItemListPlace'
import ItemListTakeOver from './ItemListTakeOver'
import { VISIBILITY } from './itemLists'
import PageHeader from './PageHeader'
import { DATE_LOCALE } from './locale'

// Every item list the user can see (ADR 0017): their own, those shared with the cost centers
// they plan, and public ones of cost centers they read. Lists live outside rounds; against the
// current round, a list whose line isn't planned there says why, and its owner can move it
// (ADR 0036).

const WHEN = new Intl.DateTimeFormat(DATE_LOCALE, { dateStyle: 'medium' })

type Unplaced = NonNullable<ListSummary['unplaced']>
type Filter = 'all' | 'unplaced'

function unplacedText(reason: Unplaced, round: string): string {
  switch (reason) {
    case 'cost_center_gone':
      return t`Cost center no longer delivered`
    case 'account_gone':
      return t`Account no longer delivered`
    case 'account_group':
      return t`Account is a group now`
    case 'cost_center_not_planned':
      return t`Cost center not planned in ${round}`
    case 'account_not_planned':
      return t`Account not planned in ${round}`
    case 'outside_account_set':
      return t`Not in the cost center’s account set`
  }
}

export default function ItemListsPage({ version, round }: { version: string | null; round: Version | undefined }) {
  const [lists, setLists] = useState<ListSummary[] | null>(null)
  const [open, setOpen] = useState<ItemList | null>(null)
  const [fresh, setFresh] = useState<{ costCenter: string; account: string; title: string } | null>(null)
  const [placing, setPlacing] = useState<{ move: ListSummary | null } | null>(null)
  const [takingOver, setTakingOver] = useState<ListSummary | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [note, setNote] = useState<string | null>(null)
  const [exporting, setExporting] = useState(false)
  const [filter, setFilter] = useState<Filter>('all')
  const roundName = round?.name ?? version ?? ''

  const latest = useLatest()
  const latestItem = useLatest()

  const load = useCallback(() => {
    latest(api.itemLists(version ?? undefined)).then(setLists, (e: unknown) => setError(errorText(e)))
  }, [version, latest])
  useEffect(load, [load])

  function show(id: number) {
    latestItem(api.itemList(id)).then(setOpen, (e: unknown) => setError(errorText(e)))
  }

  async function start(costCenter: string, account: string) {
    const existing = await api.lineList(costCenter, account)
    setPlacing(null)
    if (existing) {
      setOpen(existing)
      return
    }
    setFresh({ costCenter, account, title: `${costCenter} · ${account}` })
  }

  async function moveTo(list: ListSummary, costCenter: string, account: string) {
    const moved = await api.moveList(list.list_id, costCenter, account)
    setPlacing(null)
    setNote(
      t`Moved to ${{ cost_center_code: moved.cost_center_code }} ${{ cost_center_name: moved.cost_center_name }} · ${{ account_code: moved.account_code }} ${{ account_name: moved.account_name }}.`,
    )
    load()
  }

  const unplaced = (lists ?? []).filter((l) => l.unplaced)
  const shown = filter === 'unplaced' ? unplaced : (lists ?? [])
  return (
    <div className="su il-page">
      <PageHeader
        eyebrow={t`Item lists`}
        title={t`My item lists`}
        sub={t`Detailed planning items, kept across planning rounds.`}
        actions={
          <>
            {lists && lists.length > 0 && (
              <button type="button" className="su-btn" onClick={() => setExporting(true)}>
                {t`Export`}
              </button>
            )}
            {version && (
              <button type="button" className="su-btn primary" onClick={() => setPlacing({ move: null })}>
                {t`+ List`}
              </button>
            )}
          </>
        }
        tabs={
          version &&
          unplaced.length > 0 && (
            <div className="seg" role="group" aria-label={t`Show`}>
              <button type="button" aria-pressed={filter === 'all'} onClick={() => setFilter('all')}>
                {t`All`} <span className="count">{lists?.length ?? 0}</span>
              </button>
              <button type="button" aria-pressed={filter === 'unplaced'} onClick={() => setFilter('unplaced')}>
                <Trans>
                  Not in {roundName} <span className="count">{unplaced.length}</span>
                </Trans>
              </button>
            </div>
          )
        }
      />
      {error && <div className="su-note error">{error}</div>}
      {note && <div className="su-note ok">{note}</div>}
      {lists && lists.length === 0 && (
        <div className="su-card empty-state">
          <h3>{t`No item lists yet`}</h3>
          <p className="su-hint">{t`Start one with + List, or from the list icon beside an account on a planning sheet.`}</p>
        </div>
      )}
      {lists && lists.length > 0 && (
        <div className="tbl-card">
          <div className="tbl-scroll">
            <table className="tbl il-overview">
              <thead>
                <tr>
                  <th>{t`Cost center`}</th>
                  <th>{t`Account`}</th>
                  <th>{t`Owner`}</th>
                  <th>{t`Visible to`}</th>
                  <th className="num">{t`Items`}</th>
                  <th className="num">{t`Total`}</th>
                  <th>{t`Changed`}</th>
                  <th aria-label={t`Actions`} />
                </tr>
              </thead>
              <tbody>
                {shown.map((l) => (
                  <tr key={l.list_id} className="il-row" onClick={() => show(l.list_id)}>
                    <td>
                      <button
                        type="button"
                        className="tbl-open"
                        onClick={(e) => {
                          e.stopPropagation()
                          show(l.list_id)
                        }}
                      >
                        <span className="pl-code">{l.cost_center_code}</span>
                        {l.cost_center_name}
                      </button>
                    </td>
                    <td>
                      <span className="pl-code">{l.account_code}</span>
                      {l.account_name}
                      {l.unplaced && <span className="su-pill overdue-soft il-unplaced">{unplacedText(l.unplaced, roundName)}</span>}
                    </td>
                    <td className="il-nowrap">
                      {l.mine ? t`Me` : l.owner_name}
                      {l.owner_disabled && <span className="su-pill neutral il-unplaced">{t`Disabled`}</span>}
                    </td>
                    <td>
                      <span className="su-pill neutral" title={VISIBILITY[l.visibility].hint}>
                        {VISIBILITY[l.visibility].label}
                      </span>
                    </td>
                    <td className="num">{l.items}</td>
                    <td className="num">{display(l.total)}</td>
                    <td className="ink-3 il-nowrap">
                      {WHEN.format(new Date(l.changed_at))} · {l.changed_by}
                    </td>
                    <td className="right" onClick={(e) => e.stopPropagation()}>
                      {l.mine && version && (
                        <button type="button" className="su-btn ghost sm" onClick={() => setPlacing({ move: l })}>
                          {t`Move`}
                        </button>
                      )}
                      {l.can_take_over && (
                        <button type="button" className="su-btn sm" onClick={() => setTakingOver(l)}>
                          {t`Take over`}
                        </button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
      {exporting && lists && <ItemListExport lists={lists} onClose={() => setExporting(false)} />}
      {placing && version && (
        <ItemListPlace
          version={version}
          roundName={roundName}
          title={placing.move ? t`Move list` : t`New list`}
          sub={
            placing.move
              ? t`${{ cost_center_code: placing.move.cost_center_code }} ${{ cost_center_name: placing.move.cost_center_name }} · ${{ account_code: placing.move.account_code }} ${{ account_name: placing.move.account_name }}: items, visibility and owner move with it. Plan values stay where they are.`
              : t`The account a list belongs to.`
          }
          action={placing.move ? t`Move` : t`Continue`}
          from={placing.move ? { costCenter: placing.move.cost_center_code, account: placing.move.account_code } : undefined}
          onPick={(cc, acc) => (placing.move ? moveTo(placing.move, cc, acc) : start(cc, acc))}
          onClose={() => setPlacing(null)}
        />
      )}
      {takingOver && (
        <ItemListTakeOver
          list={takingOver}
          onDone={() => {
            setTakingOver(null)
            setNote(t`The list has a new owner.`)
            load()
          }}
          onClose={() => setTakingOver(null)}
        />
      )}
      {open && (
        <ItemListEditor
          list={open}
          costCenter={open.cost_center_code}
          account={open.account_code}
          title={`${open.cost_center_code} ${open.cost_center_name} · ${open.account_code} ${open.account_name}`}
          canCreate={false}
          onSaved={load}
          onClose={() => setOpen(null)}
        />
      )}
      {fresh && (
        <ItemListEditor
          list={null}
          costCenter={fresh.costCenter}
          account={fresh.account}
          title={fresh.title}
          canCreate
          onSaved={load}
          onClose={() => setFresh(null)}
        />
      )}
    </div>
  )
}
