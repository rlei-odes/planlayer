import { t } from '@lingui/core/macro'
import { useState, type KeyboardEvent } from 'react'
import { api, errorText, type Goal, type GoalBoard, type GoalContribution, type GoalIn, type GoalStatus } from './api'
import { display, sum } from './amounts'
import ConfirmButton from './ConfirmButton'
import GoalCheckIns from './GoalCheckIns'
import GoalKeyResults from './GoalKeyResults'
import Select from './Select'
import {
  STATUS,
  STATUSES,
  WEIGHT,
  draftOfKeyResult,
  keyResultIn,
  progressOrStatusChanged,
  shownProgress,
  type KeyResultDraft,
} from './goals'
import { FIELD } from './limits'
import { useCloseGuard } from './closeGuard'
import { useUnsaved } from './unsaved'
import { DATE_LOCALE } from './locale'

// Add or change a goal (ADR 0042): its unit (new goals only), what it is, whether it is strategic
// and what it contributes to with which weight, its status, its key results and check-ins, and
// the round's investments that serve it.

type Level = 'entity' | 'cost_center'
type Draft = {
  level: Level
  unit: string
  title: string
  description: string
  owner: string
  kind: GoalIn['kind']
  status: GoalStatus | ''
  contributions: GoalContribution[]
  investments: number[]
  key_results: KeyResultDraft[]
  check_in: string | null // a new check-in's comment; null: none
}

function draftOf(goal: Goal | null, board: GoalBoard): Draft {
  if (goal)
    return {
      level: goal.level,
      unit: goal.level === 'entity' ? goal.entity_code : (goal.cost_center_code ?? ''),
      title: goal.title,
      description: goal.description ?? '',
      owner: goal.owner?.login ?? '',
      kind: goal.kind,
      status: goal.status ?? '',
      contributions: goal.contributions,
      investments: goal.investments,
      key_results: goal.key_results.map(draftOfKeyResult),
      check_in: null,
    }
  const writable = board.cost_centers.filter((c) => c.can_write)
  const first = writable.length === 1 ? writable[0] : undefined
  // Entity goals first for those who set them (controllers, an entity's approvers), unless they
  // plan a single cost center.
  return {
    level: board.entities.some((e) => e.can_write) && !first ? 'entity' : 'cost_center',
    unit: first?.code ?? '',
    title: '',
    description: '',
    owner: first?.owner ?? '',
    kind: 'strategic',
    status: '',
    contributions: [],
    investments: [],
    key_results: [],
    check_in: null,
  }
}

const DAY = new Intl.DateTimeFormat(DATE_LOCALE, { day: 'numeric', month: 'short', year: 'numeric' })

const sortIds = (ids: number[]) => [...ids].sort((a, b) => a - b)

const target = (c: GoalContribution) => (c.initiative_id != null ? `i${c.initiative_id}` : `g${c.parent_goal_id}`)

export default function GoalDialog({
  version,
  board,
  goal,
  onClose,
  onSaved,
}: {
  version: string
  board: GoalBoard
  goal: Goal | null
  onClose: () => void
  onSaved: (board: GoalBoard) => void
}) {
  const [initial] = useState(() => draftOf(goal, board))
  const [draft, setDraft] = useState(initial)
  const [checkInManual, setCheckInManual] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const dirty = JSON.stringify(draft) !== JSON.stringify(initial)
  useUnsaved(dirty)
  const { request: requestClose, keyDown: guardKeyDown, guard, dialogRef } = useCloseGuard(dirty, onClose)
  const dismiss = () => {
    if (!busy) requestClose()
  }
  const keyDown = (e: KeyboardEvent<HTMLElement>) => {
    if (busy && e.key === 'Escape') {
      e.preventDefault()
      e.stopPropagation()
      return
    }
    guardKeyDown(e)
  }
  const readOnly = goal != null && !goal.can_write
  const set = (patch: Partial<Draft>) =>
    setDraft((d) => {
      const next = { ...d, ...patch }
      // Auto-tick "Record as check-in" on existing goals when status or a key result's value
      // changes, until the user explicitly toggles the checkbox.
      if (goal !== null && !readOnly && !checkInManual && !('check_in' in patch)) {
        const moved = progressOrStatusChanged(initial, next)
        if (moved && next.check_in === null) next.check_in = ''
        else if (!moved && next.check_in === '') next.check_in = null
      }
      return next
    })

  const cc = draft.level === 'cost_center' ? board.cost_centers.find((c) => c.code === draft.unit) : undefined
  const entity = draft.level === 'entity' ? draft.unit : (cc?.entity_code ?? '')
  // What the goal may contribute to: initiatives open in the year, and for a cost center's goal
  // its entity's goals.
  const targets = [
    ...board.initiatives
      .filter((i) => !i.closed || draft.contributions.some((c) => c.initiative_id === i.initiative_id))
      .map((i) => ({ value: `i${i.initiative_id}`, label: `${i.code} ${i.name}`, hint: t`Initiative` })),
    ...(draft.level === 'cost_center'
      ? board.goals
          .filter((g) => g.level === 'entity' && g.entity_code === entity)
          .map((g) => ({ value: `g${g.goal_id}`, label: g.title, hint: t`Entity goal ${{ entity_code: g.entity_code }}` }))
      : []),
  ]
  const free = targets.filter((entry) => !draft.contributions.some((c) => target(c) === entry.value))
  // The investments that may serve it: the round's, of its cost center or its entity, plus any
  // already linked (so a stale link left by a sync can still be unchecked).
  const eligible = board.investments.filter(
    (i) =>
      initial.investments.includes(i.item_id) ||
      (draft.level === 'cost_center'
        ? i.cost_center_code === draft.unit
        : board.cost_centers.find((c) => c.code === i.cost_center_code)?.entity_code === draft.unit),
  )
  const goals = new Map(board.goals.map((g) => [g.goal_id, g]))
  const linked = eligible.filter((i) => draft.investments.includes(i.item_id))
  const total = sum(linked.filter((i) => i.status !== 'declined').map((i) => i.amount))
  const canLink = goal != null && readOnly && eligible.some((i) => i.can_write)
  const investmentsChanged = JSON.stringify(sortIds(draft.investments)) !== JSON.stringify(sortIds(initial.investments))
  const ready = canLink ? investmentsChanged : !!draft.title.trim() && !!draft.unit && !readOnly
  // The goal's progress as edited: the mean of its measured or estimated key results.
  const shares = draft.key_results.map(shownProgress).filter((p): p is number => p !== null)
  const progress = shares.length ? shares.reduce((a, b) => a + b, 0) / shares.length : null

  /** Save the goal as edited; with a comment given (even empty), record a check-in after. */
  async function save() {
    if (!ready) return
    const writableLinks = sortIds(draft.investments.filter((l) => eligible.some((i) => i.item_id === l && i.can_write)))
    if (canLink && goal) {
      setBusy(true)
      setError(null)
      try {
        onSaved(await api.linkInvestments(version, goal.goal_id, writableLinks))
      } catch (e) {
        setError(errorText(e))
        setBusy(false)
      }
      return
    }
    const keyResults = draft.key_results.map(keyResultIn)
    const wrong = keyResults.find((k) => typeof k === 'string')
    if (typeof wrong === 'string') {
      setError(wrong)
      return
    }
    setBusy(true)
    setError(null)
    const body: GoalIn = {
      title: draft.title.trim(),
      description: draft.description.trim() || null,
      owner: draft.owner || null,
      kind: draft.kind,
      status: draft.status || null,
      contributions: draft.kind === 'strategic' ? draft.contributions : [],
      key_results: keyResults.filter((k) => typeof k !== 'string'),
      check_in: draft.check_in === null ? null : { comment: draft.check_in.trim() || null },
      investments: investmentsChanged ? writableLinks : null,
      ...(goal ? { expected: goal.row_version } : draft.level === 'entity' ? { entity: draft.unit } : { cost_center: draft.unit }),
    }
    try {
      onSaved(goal ? await api.changeGoal(version, goal.goal_id, body) : await api.addGoal(version, body))
    } catch (e) {
      setError(errorText(e))
      setBusy(false)
    }
  }

  async function remove() {
    if (!goal) return
    setBusy(true)
    setError(null)
    try {
      onSaved(await api.deleteGoal(version, goal.goal_id))
    } catch (e) {
      setError(errorText(e))
      setBusy(false)
    }
  }

  const levelLabel = draft.level === 'entity' ? t`Entity goal` : t`Goal`
  return (
    <>
      <div className="il-backdrop" role="presentation" onMouseDown={(e) => e.target === e.currentTarget && dismiss()}>
        <div
          className={`il-dialog gl-dialog lv-${draft.level === 'entity' ? 'entity' : 'goal'}`}
          role="dialog"
          aria-modal="true"
          aria-labelledby="gl-dialog-title"
          ref={dialogRef}
          tabIndex={-1}
          onKeyDown={keyDown}
        >
          <header className="il-head">
            <div>
              <div className="su-eyebrow gl-eyebrow">
                <span className="gl-dot" />
                {goal ? levelLabel : `FY ${board.round.fiscal_year}`}
              </div>
              <h3 id="gl-dialog-title">{goal ? goal.title : t`New goal`}</h3>
            </div>
            <button type="button" className="su-icon" aria-label={t`Close`} title={t`Close (Esc)`} disabled={busy} onClick={dismiss}>
              ×
            </button>
          </header>
          {error && <div className="su-note error">{error}</div>}

          <div className="il-body gl-scroll">
            <div className="gl-form">
              <fieldset className="gl-fieldset" disabled={readOnly || busy}>
                {!goal && (
                  <div className="gl-grid">
                    {board.entities.some((e) => e.can_write) && board.cost_centers.some((c) => c.can_write) && (
                      <div className="su-field">
                        {t({ message: 'Level', context: 'goal', comment: 'whether a goal is one of an entity or of a cost center' })}
                        <div
                          className="seg"
                          role="group"
                          aria-label={t({
                            message: 'Level',
                            context: 'goal',
                            comment: 'whether a goal is one of an entity or of a cost center',
                          })}
                        >
                          {(['entity', 'cost_center'] as const).map((l) => (
                            <button
                              key={l}
                              type="button"
                              aria-pressed={draft.level === l}
                              onClick={() => set({ level: l, unit: '', contributions: [], investments: [] })}
                            >
                              {l === 'entity' ? t`Entity goal` : t`Goal of a cost center`}
                            </button>
                          ))}
                        </div>
                      </div>
                    )}
                    <div className="su-field">
                      {draft.level === 'entity' ? t`Entity` : t`Cost center`}
                      <Select
                        label={draft.level === 'entity' ? t`Entity` : t`Cost center`}
                        value={draft.unit}
                        searchable
                        placeholder={t`Choose`}
                        onChange={(unit) => {
                          const owner = draft.level === 'cost_center' ? board.cost_centers.find((c) => c.code === unit)?.owner : undefined
                          set({ unit, contributions: [], investments: [], owner: draft.owner || owner || '' })
                        }}
                        options={(draft.level === 'entity' ? board.entities : board.cost_centers)
                          .filter((u) => u.can_write)
                          .map((u) => ({
                            value: u.code,
                            label: `${u.code} ${u.name}`,
                          }))}
                      />
                    </div>
                  </div>
                )}
                <label className="su-field">
                  {t`Title`}
                  <input
                    className="su-input gl-title"
                    value={draft.title}
                    maxLength={FIELD.title}
                    placeholder={t`e.g. Second service crew in Texas operational by Q3`}
                    onChange={(e) => set({ title: e.target.value })}
                    autoFocus={!goal}
                  />
                </label>
                <label className="su-field">
                  {t`Description`}
                  <textarea
                    className="su-input"
                    rows={2}
                    value={draft.description}
                    maxLength={FIELD.text}
                    onChange={(e) => set({ description: e.target.value })}
                  />
                </label>
                <div className="gl-grid">
                  <div className="su-field">
                    {t`Owner`}
                    <Select
                      label={t`Owner`}
                      value={draft.owner}
                      searchable
                      placeholder={t`Nobody yet`}
                      onChange={(owner) => set({ owner })}
                      options={[
                        { value: '', label: t`Nobody yet` },
                        ...(goal?.owner && !board.people.some((p) => p.login === goal.owner!.login)
                          ? [{ value: goal.owner.login, label: goal.owner.name, hint: t`${{ login: goal.owner.login }} (disabled)` }]
                          : []),
                        ...board.people.map((p) => ({ value: p.login, label: p.name, hint: p.login })),
                      ]}
                    />
                  </div>
                  <div className="su-field">
                    {t`Status`}
                    <Select
                      label={t`Status`}
                      value={draft.status}
                      placeholder={t`No status`}
                      onChange={(status) => set({ status })}
                      options={[
                        { value: '' as const, label: t`No status` },
                        ...STATUSES.map((s) => ({ value: s, label: STATUS[s], dot: `goal-${s}` })),
                      ]}
                    />
                  </div>
                </div>

                <div className="gl-block">
                  <div className="gl-block-head">
                    <strong>{t`Contributes to`}</strong>
                    <div className="seg" role="group" aria-label={t({ message: 'Kind', comment: 'strategic or operative goal' })}>
                      {(['strategic', 'operative'] as const).map((k) => (
                        <button key={k} type="button" aria-pressed={draft.kind === k} onClick={() => set({ kind: k })}>
                          {k === 'strategic' ? t`Strategic` : t`Operative`}
                        </button>
                      ))}
                    </div>
                  </div>
                  {draft.kind === 'operative' ? (
                    <p className="gl-note">{t`Operative goals contribute to no initiative.`}</p>
                  ) : (
                    <>
                      {draft.contributions.length === 0 && <p className="gl-note">{t`Not aligned yet.`}</p>}
                      {draft.contributions.map((c, n) => {
                        const entry = targets.find((x) => x.value === target(c))
                        const fallback = c.parent_goal_id != null ? goals.get(c.parent_goal_id) : undefined
                        return (
                          <div key={target(c)} className={`gl-contrib ${c.initiative_id != null ? 'to-initiative' : 'to-entity'}`}>
                            <span className="gl-contrib-name">
                              {entry?.label ?? fallback?.title ?? '–'}
                              <span className="ink-3">
                                {' '}
                                {entry?.hint ?? (fallback ? t`Entity goal ${{ entity_code: fallback.entity_code }}` : '')}
                              </span>
                            </span>
                            <div className="seg gl-weights" role="group" aria-label={t`Contribution`}>
                              {[1, 2, 3].map((w) => (
                                <button
                                  key={w}
                                  type="button"
                                  aria-pressed={c.weight === w}
                                  title={t`${{ weight: WEIGHT[w] }} contribution`}
                                  onClick={() =>
                                    set({ contributions: draft.contributions.map((x, i) => (i === n ? { ...x, weight: w } : x)) })
                                  }
                                >
                                  {WEIGHT[w]}
                                </button>
                              ))}
                            </div>
                            <button
                              type="button"
                              className="su-icon"
                              aria-label={t`Remove`}
                              title={t`Remove`}
                              onClick={() => set({ contributions: draft.contributions.filter((_, i) => i !== n) })}
                            >
                              ×
                            </button>
                          </div>
                        )
                      })}
                      {free.length > 0 && (
                        <Select
                          variant="action"
                          label={t`Add a contribution`}
                          value=""
                          placeholder={t`+ Contribution`}
                          searchable
                          onChange={(v) =>
                            set({
                              contributions: [
                                ...draft.contributions,
                                v.startsWith('i')
                                  ? { weight: 2, initiative_id: Number(v.slice(1)) }
                                  : { weight: 2, parent_goal_id: Number(v.slice(1)) },
                              ],
                            })
                          }
                          options={free}
                        />
                      )}
                    </>
                  )}
                </div>

                <GoalKeyResults
                  rows={draft.key_results}
                  readOnly={readOnly}
                  fiscalYear={board.round.fiscal_year}
                  onChange={(key_results) => set({ key_results })}
                />
              </fieldset>

              <fieldset className="gl-fieldset" disabled={busy}>
                <div className="gl-block">
                  <div className="gl-block-head">
                    <strong>{t`Investments`}</strong>
                    <span className="gl-money">{linked.length ? display(total) : ''}</span>
                  </div>
                  {!draft.unit ? (
                    <p className="gl-note">{draft.level === 'entity' ? t`Choose the entity first.` : t`Choose the cost center first.`}</p>
                  ) : eligible.length === 0 ? (
                    <p className="gl-note">{t`No investments of ${{ unit: draft.unit }} in ${{ name: board.round.name }}.`}</p>
                  ) : (
                    <ul className="gl-invest">
                      {eligible.map((i) => {
                        const elsewhere = i.goal_id != null && i.goal_id !== goal?.goal_id ? goals.get(i.goal_id) : undefined
                        return (
                          <li key={i.item_id} className={i.status === 'declined' ? 'declined' : undefined}>
                            <label>
                              <input
                                type="checkbox"
                                disabled={!i.can_write}
                                checked={draft.investments.includes(i.item_id)}
                                onChange={(e) =>
                                  set({
                                    investments: e.target.checked
                                      ? [...draft.investments, i.item_id]
                                      : draft.investments.filter((x) => x !== i.item_id),
                                  })
                                }
                              />
                              <span>
                                {i.name}
                                {i.kind === 'project' && <span className="ink-3">{t` · Large project`}</span>}
                                {draft.level === 'entity' && <span className="ink-3"> · {i.cost_center_code}</span>}
                                {elsewhere && <span className="gl-elsewhere">{` · ${t`Serves “${{ goal: elsewhere.title }}”`}`}</span>}
                              </span>
                            </label>
                            <span className="gl-inv-status">{i.status}</span>
                            <span className="num">{display(i.amount)}</span>
                          </li>
                        )
                      })}
                    </ul>
                  )}
                </div>
              </fieldset>

              {goal && (
                <fieldset className="gl-fieldset" disabled={readOnly || busy}>
                  <GoalCheckIns
                    checkIns={goal.check_ins}
                    people={new Map(board.people.map((p) => [p.login, p.name]))}
                    canCheckIn={!readOnly}
                    draft={draft.check_in}
                    status={draft.status}
                    progress={progress}
                    onToggle={(on) => {
                      setCheckInManual(true)
                      set({ check_in: on ? '' : null })
                    }}
                    onComment={(comment) => {
                      setCheckInManual(true)
                      set({ check_in: comment })
                    }}
                  />
                </fieldset>
              )}
            </div>
          </div>

          <footer className="il-foot">
            {goal?.can_delete && <ConfirmButton label={t`Delete`} confirmLabel={t`Delete goal`} disabled={busy} onConfirm={remove} />}
            <span className="su-hint">
              {goal?.changed_by
                ? t`Changed by ${{ value: board.people.find((p) => p.login === goal.changed_by)?.name ?? (goal.owner?.login === goal.changed_by ? goal.owner.name : goal.changed_by) }}, ${{ changed_at: DAY.format(new Date(goal.changed_at)) }}`
                : ''}
            </span>
            <button type="button" className="su-btn ghost" disabled={busy} onClick={dismiss}>
              {readOnly && !canLink ? t`Close` : t`Cancel`}
            </button>
            {(!readOnly || canLink) && (
              <button
                type="button"
                className="su-btn primary"
                disabled={!ready || busy || (goal !== null && !dirty)}
                onClick={() => void save()}
              >
                {busy ? t`Saving…` : canLink ? t`Save links` : goal ? t`Save goal` : t`Add goal`}
              </button>
            )}
          </footer>
        </div>
      </div>
      {guard}
    </>
  )
}
