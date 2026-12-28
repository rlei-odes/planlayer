import { plural, t } from '@lingui/core/macro'
import { Trans } from '@lingui/react/macro'
import { useEffect, useMemo, useState, type ReactNode } from 'react'
import { api, downloadFile, errorText, type Goal, type GoalBoard, type GoalInitiative } from './api'
import { display } from './amounts'
import GoalDialog from './GoalDialog'
import GoalsTakenOver from './GoalsTakenOver'
import InitiativeDialog from './InitiativeDialog'
import PageHeader from './PageHeader'
import Select from './Select'
import {
  EMPTY_FILTER,
  STATUS,
  STATUSES,
  WEIGHT,
  byCostCenter,
  matchesFilter,
  parentOf,
  percent,
  progressTrend,
  rolledUp,
  serves,
  support,
  years,
  type GoalFilter,
} from './goals'
import { useLatest } from './latest'
import { DATE_LOCALE } from './locale'

const DAY = new Intl.DateTimeFormat(DATE_LOCALE, { day: 'numeric', month: 'short', year: 'numeric' })

// The goals board (ADR 0042): the initiatives running in the round's fiscal year, then each
// entity's goals with the cost centers' goals beneath the entity goal they contribute to most.
// Every row is a chevron; its tip's colour is its level. Picking an initiative shows what serves
// it, directly or through an entity goal.

type Editing = { kind: 'goal'; goal: Goal | null } | { kind: 'initiative'; initiative: GoalInitiative | null } | null

function Weight({ weight }: { weight: number }) {
  return (
    <span
      className="gl-weight"
      title={t`${{ weight: WEIGHT[weight] }} contribution`}
      aria-label={t`${{ weight: WEIGHT[weight] }} contribution`}
    >
      {[1, 2, 3].map((w) => (
        <i key={w} className={w <= weight ? 'on' : undefined} />
      ))}
    </span>
  )
}

function Status({ status }: { status: Goal['status'] }) {
  return (
    <span className={`gl-status st-${status ?? 'none'}`}>
      <i />
      {status ? STATUS[status] : t`No status`}
    </span>
  )
}

/** A chevron row: the tip in the level's colour with the unit's code, then the band. */
function Row({
  level,
  tip,
  dim,
  selected,
  onOpen,
  label,
  progress,
  children,
}: {
  level: 'initiative' | 'entity' | 'goal'
  tip: string
  dim?: boolean
  selected?: boolean
  onOpen: () => void
  label: string
  progress?: number | null // 0 to 1: a bar along the band's foot
  children: ReactNode
}) {
  return (
    <button
      type="button"
      className={`gl-row lv-${level}${dim ? ' dim' : ''}${selected ? ' selected' : ''}`}
      onClick={onOpen}
      aria-pressed={selected}
    >
      <span className="gl-sr">{label}: </span>
      <span className="gl-tip">{tip}</span>
      <span className="gl-band">
        {children}
        {progress != null && <i className="gl-progress" style={{ width: `${progress * 100}%` }} />}
      </span>
    </button>
  )
}

export default function GoalsPage({ version }: { version: string }) {
  const [board, setBoard] = useState<GoalBoard | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [focus, setFocus] = useState<number | null>(null) // an initiative's id
  const [filter, setFilter] = useState<GoalFilter>(EMPTY_FILTER)
  const [editing, setEditing] = useState<Editing>(null)
  const [exporting, setExporting] = useState(false)
  const latest = useLatest()

  useEffect(() => {
    latest(api.goals(version)).then(setBoard, (e: unknown) => setError(errorText(e)))
  }, [version, latest])

  const byId = useMemo(() => new Map((board?.goals ?? []).map((g) => [g.goal_id, g])), [board])
  if (!board) return error ? <div className="su-note error">{error}</div> : null

  const fy = board.round.fiscal_year
  const initiatives = new Map(board.initiatives.map((i) => [i.initiative_id, i]))
  const ccNames = new Map(board.cost_centers.map((c) => [c.code, c.name]))
  const writes = [...board.entities, ...board.cost_centers].some((u) => u.can_write)
  const focused = focus != null ? initiatives.get(focus) : undefined
  const lit = (g: Goal) => focused == null || serves(g, focused.initiative_id, byId)
  const filtered = filter.owner !== '' || filter.status !== '' || filter.kind !== 'all'
  const visibleGoals = filtered ? board.goals.filter((g) => matchesFilter(g, filter)) : board.goals
  const owners = Array.from(
    new Map(board.goals.filter((g) => g.owner !== null).map((g) => [g.owner!.login, g.owner!.name])).entries(),
  ).sort((a, b) => a[1].localeCompare(b[1]))

  if (!board.on)
    return (
      <div className="su gl-page">
        <PageHeader eyebrow={t`Goals`} title={t`Fiscal year ${fy}`} />
        <div className="su-card empty-state">
          <h3>{t`Goals are off`}</h3>
        </div>
      </div>
    )

  function chips(g: Goal) {
    return g.contributions.map((c) => {
      const target = c.initiative_id != null ? initiatives.get(c.initiative_id) : undefined
      const parent = c.parent_goal_id != null ? byId.get(c.parent_goal_id) : undefined
      const name = target ? target.code : parent ? parent.title : ''
      return (
        <span
          key={`${c.initiative_id ?? ''}/${c.parent_goal_id ?? ''}`}
          className={`gl-chip ${target ? 'to-initiative' : 'to-entity'}${target && target.initiative_id === focus ? ' hot' : ''}`}
          title={t`${{ weight: WEIGHT[c.weight] }} contribution to ${{ goal: target ? `${target.code} ${target.name}` : (parent?.title ?? '') }}`}
        >
          <span className="gl-chip-name">{name}</span>
          <Weight weight={c.weight} />
        </span>
      )
    })
  }

  function goalRow(g: Goal) {
    const cc = g.cost_center_code
    const meta = [cc ? `${cc} ${ccNames.get(cc) ?? ''}` : null, g.owner?.name, g.kind === 'operative' ? t`Operative` : null]
      .filter(Boolean)
      .join(' · ')
    const unaligned = g.kind === 'strategic' && g.contributions.length === 0
    const money = rolledUp(board!, g)
    const moneyTitle = (x: Goal) =>
      money.beneath
        ? plural(
            { count: money.beneath },
            {
              one: `Own ${{ amount: display(x.amount) }}, with # goal beneath ${{ beneath: display(money.amount) }}`,
              other: `Own ${{ amount: display(x.amount) }}, with # goals beneath ${{ beneath: display(money.amount) }}`,
            },
          )
        : x.investments.length
          ? plural(
              { count: x.investments.length },
              {
                one: `# investment, ${{ confirmed: display(x.confirmed) }} confirmed`,
                other: `# investments, ${{ confirmed: display(x.confirmed) }} confirmed`,
              },
            )
          : t`No investments`
    return (
      <Row
        key={g.goal_id}
        level={g.level === 'entity' ? 'entity' : 'goal'}
        tip={g.level === 'entity' ? g.entity_code : (cc ?? '')}
        dim={!lit(g)}
        label={`${g.level === 'entity' ? t`Entity goal` : t`Goal`} ${g.title}`}
        onOpen={() => setEditing({ kind: 'goal', goal: g })}
        progress={g.progress === null ? null : Number(g.progress)}
      >
        <span className="gl-main">
          <strong>{g.title}</strong>
          <span className="gl-meta">
            {meta}
            {unaligned && <em className="gl-warn">{t` · Not aligned yet`}</em>}
          </span>
        </span>
        <span className="gl-chips">{chips(g)}</span>
        <span className="gl-money" title={moneyTitle(g)}>
          {money.investments ? display(money.amount) : '–'}
        </span>
        <Status status={g.status} />
        <span
          className="gl-pct"
          title={
            g.key_results.length
              ? `${g.key_results.length} ${g.key_results.length === 1 ? t`key result` : t`key results`}`
              : t`No key results`
          }
        >
          {g.key_results.length ? percent(g.progress === null ? null : Number(g.progress)) : ''}
          {(() => {
            const trend = progressTrend(g)
            if (!trend || trend.delta === 0) return null
            const since = DAY.format(new Date(trend.since))
            const abs = Math.abs(trend.delta)
            return (
              <span
                className={`gl-trend ${trend.delta > 0 ? 'up' : 'down'}`}
                title={
                  trend.delta > 0
                    ? plural(abs, {
                        one: `Up # percentage point since check-in on ${since}`,
                        other: `Up # percentage points since check-in on ${since}`,
                      })
                    : plural(abs, {
                        one: `Down # percentage point since check-in on ${since}`,
                        other: `Down # percentage points since check-in on ${since}`,
                      })
                }
              >
                {trend.delta > 0 ? `+${trend.delta}` : `−${abs}`}
              </span>
            )
          })()}
        </span>
      </Row>
    )
  }

  // Entities with goals, in code order, plus any goals of cost centers without an entity.
  const entityCodes = new Set(board.entities.map((e) => e.code))
  const groups = [
    ...board.entities
      .map((e) => ({ code: e.code, name: e.name, own: visibleGoals.filter((g) => g.entity_code === e.code) }))
      .filter((g) => g.own.length > 0),
    ...(() => {
      const own = visibleGoals.filter((g) => !entityCodes.has(g.entity_code))
      return own.length ? [{ code: '', name: t`Without entity`, own }] : []
    })(),
  ]

  return (
    <div className="su gl-page">
      <PageHeader
        eyebrow={t`Goals`}
        title={t`Fiscal year ${fy}`}
        sub={t`Overarching strategic initiatives and the year’s goals of entities and cost centers.`}
        actions={
          <>
            <Select
              variant="action"
              label={t`Export`}
              value=""
              placeholder={exporting ? t`Exporting…` : t`Export`}
              disabled={exporting}
              onChange={(format) => {
                setExporting(true)
                setError(null)
                void downloadFile(`/api/rounds/${encodeURIComponent(version)}/goals/export.${format}`, `goals-${fy}-${version}.${format}`)
                  .catch((e: unknown) => setError(errorText(e)))
                  .finally(() => setExporting(false))
              }}
              options={[
                { value: 'pptx', label: t`Slides`, hint: t`PowerPoint` },
                { value: 'md', label: t`Markdown`, hint: t`Text document` },
              ]}
            />
            {board.controller && (
              <button type="button" className="su-btn" onClick={() => setEditing({ kind: 'initiative', initiative: null })}>
                {t`+ Initiative`}
              </button>
            )}
            {writes && (
              <button type="button" className="su-btn primary" onClick={() => setEditing({ kind: 'goal', goal: null })}>
                {t`+ Goal`}
              </button>
            )}
          </>
        }
      />
      {error && <div className="su-note error">{error}</div>}

      <section className="gl-section" aria-labelledby="gl-initiatives">
        <header className="gl-head">
          <h3 id="gl-initiatives">{t`Initiatives`}</h3>
          {focused ? (
            <span className="gl-focus">
              <span>
                <Trans>
                  Showing what serves <strong>{focused.code}</strong>
                </Trans>
              </span>{' '}
              <button type="button" className="su-btn ghost sm" onClick={() => setFocus(null)}>
                {t`Show all`}
              </button>
            </span>
          ) : null}
        </header>
        {board.initiatives.length === 0 && <p className="gl-empty">{t`No initiatives for ${fy}.`}</p>}
        <div className="gl-rows">
          {board.initiatives.map((i) => {
            const s = support(board, i.initiative_id)
            return (
              <div key={i.initiative_id} className="gl-line">
                <Row
                  level="initiative"
                  tip={i.code}
                  selected={focused?.initiative_id === i.initiative_id}
                  dim={focused != null && focused.initiative_id !== i.initiative_id}
                  label={t`Initiative ${{ code: i.code }} ${{ name: i.name }}`}
                  onOpen={() => setFocus(focus === i.initiative_id ? null : i.initiative_id)}
                >
                  <span className="gl-main">
                    <strong>{i.name}</strong>
                    <span className="gl-meta">
                      {[i.owner?.name, years(i.first_year, i.last_year), i.closed ? t`Closed` : null].filter(Boolean).join(' · ')}
                    </span>
                  </span>
                  <span
                    className="gl-support"
                    title={`${t`Direct: ${{ high: s.weights[2] }} high, ${{ medium: s.weights[1] }} medium, ${{ low: s.weights[0] }} low.`} ${plural({ count: s.goals }, { one: '# goal in all.', other: '# goals in all.' })}`}
                  >
                    {[2, 1, 0].map((w) =>
                      s.weights[w] ? (
                        <span key={w} className={`gl-bar w${w + 1}`} style={{ flexGrow: s.weights[w] }}>
                          {s.weights[w]}
                        </span>
                      ) : null,
                    )}
                    {s.goals === 0 && <span className="gl-none">{t`No goals yet`}</span>}
                    {s.goals > 0 && s.weights.every((w) => w === 0) && <span className="gl-none">{t`Through entity goals`}</span>}
                  </span>
                  <span className="gl-money" title={t`Investments of cost centers you read`}>
                    {s.goals ? display(s.amount) : '–'}
                  </span>
                </Row>
                {board.controller && (
                  <button
                    type="button"
                    className="su-icon gl-edit"
                    aria-label={t`Edit ${{ code: i.code }}`}
                    title={t`Edit`}
                    onClick={() => setEditing({ kind: 'initiative', initiative: i })}
                  >
                    ✎
                  </button>
                )}
              </div>
            )
          })}
        </div>
      </section>

      <GoalsTakenOver version={version} board={board} onBoard={setBoard} onError={setError} />

      {board.goals.length > 0 && (
        <div className="gl-filters" role="region" aria-label={t`Filter goals`}>
          <div className="seg" role="group" aria-label={t({ message: 'Kind', comment: 'strategic or operative goal' })}>
            {(
              [
                ['all', t`All`],
                ['strategic', t`Strategic`],
                ['operative', t`Operative`],
              ] as const
            ).map(([k, label]) => (
              <button key={k} type="button" aria-pressed={filter.kind === k} onClick={() => setFilter((f) => ({ ...f, kind: k }))}>
                {label}
              </button>
            ))}
          </div>
          <Select
            variant="compact"
            label={t`Owner`}
            value={filter.owner}
            searchable={owners.length > 6}
            placeholder={t`All owners`}
            onChange={(owner) => setFilter((f) => ({ ...f, owner }))}
            options={[
              { value: '', label: t`All owners` },
              { value: 'none', label: t`No owner` },
              ...owners.map(([login, name]) => ({ value: login, label: name })),
            ]}
          />
          <Select
            variant="compact"
            label={t`Status`}
            value={filter.status}
            placeholder={t`All statuses`}
            onChange={(status) => setFilter((f) => ({ ...f, status }))}
            options={[
              { value: '' as const, label: t`All statuses` },
              { value: 'none' as const, label: t`No status` },
              ...STATUSES.map((s) => ({ value: s, label: STATUS[s], dot: `goal-${s}` })),
            ]}
          />
          {filtered && (
            <>
              <span className="su-hint gl-filter-count">
                {plural(
                  { count: visibleGoals.length },
                  { one: `# of ${{ total: board.goals.length }} goal`, other: `# of ${{ total: board.goals.length }} goals` },
                )}
              </span>
              <button type="button" className="su-btn ghost sm" onClick={() => setFilter(EMPTY_FILTER)}>
                {t`Reset`}
              </button>
            </>
          )}
        </div>
      )}

      {groups.length === 0 && (
        <section className="gl-section">
          <p className="gl-empty">{filtered ? t`No goals match the filter.` : t`No goals for ${fy} yet.`}</p>
        </section>
      )}
      {groups.map(({ code, name, own }) => {
        const top = own.filter((g) => g.level === 'entity')
        const topIds = new Set(top.map((g) => g.goal_id))
        // The cost centers' goals by cost center, each one's in the order they were added.
        const ccGoals = own.filter((g) => g.level === 'cost_center').sort(byCostCenter)
        const under = (id: number) => ccGoals.filter((g) => parentOf(g) === id)
        const loose = ccGoals.filter((g) => {
          const p = parentOf(g)
          return p == null || !topIds.has(p)
        })
        // With an initiative picked, an entity none of whose goals serve it folds to its name.
        const folded = focused != null && !own.some(lit)
        return (
          <section key={code || '-'} className={`gl-section${folded ? ' folded' : ''}`} aria-label={code ? `${code} ${name}` : name}>
            <header className="gl-head">
              <h3>
                {name} {code && <span className="ink-3">{code}</span>}
              </h3>
              {folded && (
                <span className="su-hint">
                  {plural(
                    { count: own.length },
                    { one: `# goal, none serving ${{ code: focused.code }}`, other: `# goals, none serving ${{ code: focused.code }}` },
                  )}
                </span>
              )}
            </header>
            <div className="gl-rows" hidden={folded}>
              {top.map((g) => (
                <div key={g.goal_id} className="gl-tree">
                  {goalRow(g)}
                  {under(g.goal_id).length > 0 && <div className="gl-children">{under(g.goal_id).map(goalRow)}</div>}
                </div>
              ))}
              {loose.length > 0 && (
                <div className="gl-tree">
                  {top.length > 0 && <div className="gl-sub">{t`Other goals`}</div>}
                  <div className={top.length > 0 ? 'gl-children' : undefined}>{loose.map(goalRow)}</div>
                </div>
              )}
            </div>
          </section>
        )
      })}

      {editing?.kind === 'goal' && (
        <GoalDialog
          version={version}
          board={board}
          goal={editing.goal}
          onClose={() => setEditing(null)}
          onSaved={(b) => {
            setBoard(b)
            setError(null)
            setEditing(null)
          }}
        />
      )}
      {editing?.kind === 'initiative' && (
        <InitiativeDialog
          version={version}
          board={board}
          initiative={editing.initiative}
          onClose={() => setEditing(null)}
          onSaved={(b) => {
            setBoard(b)
            setError(null)
            if (focus != null && !b.initiatives.some((i) => i.initiative_id === focus)) setFocus(null)
            setEditing(null)
          }}
        />
      )}
    </div>
  )
}
