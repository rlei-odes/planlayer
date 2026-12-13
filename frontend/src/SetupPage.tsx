import { useCallback, useEffect, useMemo, useState } from 'react'
import { leave } from './unsaved'
import { api, type MemberRow, type Version, errorText } from './api'
import SaveBar from './SaveBar'
import PageHeader from './PageHeader'
import PlannerPreview from './PlannerPreview'
import WorkforcePreview from './WorkforcePreview'
import { AccountsTab, CostCentersTab } from './ScopeTabs'
import { plannedOf } from './scope'
import { AccountSetsTab } from './SetupAccountSets'
import { CapacityTab } from './SetupCapacity'
import type { Profile, Scope, SetupDraft, SetupView } from './setupTypes'
import { ClearingNeeded, locked, setupApi } from './setupShared'
import ClearingNotice from './SetupClearing'
import type { ClearingOut } from './schema'
import { Comparisons, EntryForms } from './SetupForms'
import { Profiles } from './SetupProfiles'
import { Capex } from './SetupCapex'
import { SalesSetup } from './SetupSales'
import { Workforce } from './SetupWorkforce'
import { CreatedFrom, ForecastActuals, NewRoundCard, PeriodFields } from './SetupRound'
import { Modules } from './SetupModules'
import { Review } from './SetupReview'
import RoundPrep, { type PrepPage } from './RoundPrep'
import { Rail, StepHead, Was } from './SetupRail'
import {
  type Context,
  differences,
  type ModuleId,
  moduleOn,
  referenceRound,
  STEPS,
  type StepId,
  summary,
  warnings,
  was,
} from './setupGuide'

// The round setup (E-03, ADR 0007, ADR 0014) as a guided process: round-wide steps, the modules
// the round plans, a step per module, and a review. Every step edits one draft, saved at once:
// in an open round the save first answers what it would clear, so steps never save on their own.

type CostCenterTab = 'forms' | 'accounts' | 'sets'

const CC_TABS: { tab: CostCenterTab; label: string }[] = [
  { tab: 'forms', label: 'Forms & columns' },
  { tab: 'accounts', label: 'Accounts' },
  { tab: 'sets', label: 'Account sets' },
]

export default function SetupPage({
  rounds,
  code,
  onRoundsChanged,
  onGo,
}: {
  rounds: Version[]
  code: string
  onRoundsChanged: (select?: string) => void
  onGo: (round: string, page: PrepPage) => void
}) {
  const [view, setView] = useState<SetupView | null>(null)
  const [draft, setDraft] = useState<SetupDraft | null>(null)
  const [accounts, setAccounts] = useState<MemberRow[]>([])
  const [staffTypes, setStaffTypes] = useState<MemberRow[]>([])
  const [staffCategories, setStaffCategories] = useState<MemberRow[]>([])
  const [profiles, setProfiles] = useState<Profile[]>([])
  const [note, setNote] = useState<{ kind: 'ok' | 'error' | 'warn'; text: string } | null>(null)
  const [creating, setCreating] = useState(false)
  const [justCreated, setJustCreated] = useState<string | null>(null)
  const [saving, setSaving] = useState(false)
  // A refused save shows in the save bar, which is on screen wherever the page is scrolled, for
  // as long as the draft it refused is unchanged.
  const [refused, setRefused] = useState<{ draft: SetupDraft; text: string } | null>(null)
  const saveError = refused && refused.draft === draft ? refused.text : null
  // A save that clears plan values in an open round, to confirm, for as long as its draft is
  // unchanged.
  const [toClear, setToClear] = useState<{ draft: SetupDraft; clearing: ClearingOut } | null>(null)
  const clearing = toClear && toClear.draft === draft ? toClear.clearing : null
  const clearingLocked = clearing ? locked(clearing).length > 0 : false
  const [step, setStep] = useState<StepId>('round')
  const [ccTab, setCcTab] = useState<CostCenterTab>('forms')
  const [scope, setScope] = useState<Scope | null>(null)
  // The previous round the setup is compared with (setupGuide.referenceRound), and its setup.
  const [reference, setReference] = useState<SetupView | null>(null)
  // The round whose Capacity is turned on with no productive cost center yet: nothing in the
  // draft says so.
  const [capacityShownFor, setCapacityShownFor] = useState<string | null>(null)
  const capacityShown = capacityShownFor === code
  const setCapacityShown = (on: boolean) => setCapacityShownFor(on ? code : null)

  const loadProfiles = useCallback(() => setupApi.profiles().then(setProfiles), [])

  useEffect(() => {
    void loadProfiles()
    api.members('accounts').then(setAccounts, () => setAccounts([]))
    // The workforce preview names real staff types and categories where there are any.
    api.members('staff_types').then(setStaffTypes, () => setStaffTypes([]))
    api.members('staff_categories').then(setStaffCategories, () => setStaffCategories([]))
  }, [loadProfiles])

  useEffect(() => {
    if (!code) return
    setupApi.get(code).then(
      (v) => {
        setView(v)
        setDraft(v.setup)
        setNote(null)
      },
      (e: unknown) => setNote({ kind: 'error', text: String(e) }),
    )
    setupApi.scope(code).then(setScope, (e: unknown) => setNote({ kind: 'error', text: String(e) }))
  }, [code])

  const referenceCode = view ? (referenceRound(rounds, view.round, view.copied_from)?.code ?? null) : null
  useEffect(() => {
    if (!referenceCode) return
    setupApi
      .get(referenceCode)
      .then(setReference, (e: unknown) => setNote({ kind: 'error', text: `The previous round’s setup couldn’t be read: ${String(e)}` }))
  }, [referenceCode])

  const dirty = useMemo(() => !!view && !!draft && JSON.stringify(view.setup) !== JSON.stringify(draft), [view, draft])
  const versionNames = useMemo(() => Object.fromEntries(rounds.map((r) => [r.code, r.name])), [rounds])

  // The setups compared, with the cost centers planned filled in from the scope: a loaded setup
  // leaves them out (null: unchanged).
  const guide = useMemo(() => {
    if (!view || !draft) return null
    const plannedNow = scope
      ? scope.cost_centers
          .filter((r) => !r.is_group && r.planned)
          .map((r) => r.code)
          .sort()
      : null
    const withPlanned = (d: SetupDraft) => ({ ...d, planned_cost_centers: d.planned_cost_centers ?? plannedNow })
    const ctx: Context = {
      rounds,
      plannedBefore: view.enabled_cost_centers,
      actualsAvailable: view.actuals_available,
      capacityShown,
      profileNames: Object.fromEntries(profiles.map((p) => [p.code, p.name])),
    }
    const saved = withPlanned(view.setup)
    const current = withPlanned(draft)
    const ref =
      reference && reference.round.code === referenceCode
        ? {
            name: reference.round.name,
            setup: reference.setup,
            ctx: { ...ctx, plannedBefore: reference.enabled_cost_centers, capacityShown: false },
          }
        : null
    // A round's dates belong to its year: the previous round's always differ.
    const refDiffs = ref ? differences(ref.setup, current, ctx, ref.ctx).filter((d) => d.step !== 'round' || d.what === 'Planned by') : null
    return {
      ctx,
      changes: differences(saved, current, ctx),
      warnings: warnings(draft, ctx),
      ref,
      refDiffs,
    }
  }, [view, draft, scope, rounds, capacityShown, reference, referenceCode, profiles])

  async function save(clearValues: boolean) {
    if (!draft || !view) return
    setSaving(true)
    try {
      await setupApi.save(view.round.code, draft, clearValues)
      setToClear(null)
      const [fresh, freshScope] = await Promise.all([setupApi.get(view.round.code), setupApi.scope(view.round.code)])
      setView(fresh)
      setDraft(fresh.setup)
      setScope(freshScope)
      setNote({ kind: 'ok', text: 'Setup saved. Planners see it on their next load.' })
      onRoundsChanged()
    } catch (e) {
      if (e instanceof ClearingNeeded) {
        setToClear({ draft, clearing: e.clearing })
        setRefused(null)
      } else setRefused({ draft, text: errorText(e) })
    } finally {
      setSaving(false)
    }
  }

  /** A module on or off. On starts from the saved settings, else the previous round's. */
  function setModule(m: ModuleId, on: boolean) {
    if (!draft || !view) return
    const saved = view.setup
    const prev = reference?.setup
    switch (m) {
      case 'cost_center_planning':
        return
      case 'capacity': {
        setCapacityShown(on)
        // Without saved ones, it starts with the planned cost centers that own work centers.
        const owners = scope
          ? scope.cost_centers.filter((r) => r.work_centers && plannedOf(draft, scope.cost_centers).has(r.code)).map((r) => r.code)
          : []
        setDraft({
          ...draft,
          capacity_work_centers: on ? (saved.capacity_work_centers?.length ? saved.capacity_work_centers : owners) : [],
          capacity_workforce: on && draft.workforce_mode === 'positions' ? (saved.capacity_workforce ?? []) : [],
        })
        return
      }
      case 'workforce': {
        const mode = on ? (saved.workforce_mode ?? prev?.workforce_mode ?? 'fte') : null
        setDraft({
          ...draft,
          workforce_mode: mode,
          personnel_costs: mode === 'positions' && !!(saved.workforce_mode ? saved.personnel_costs : prev?.personnel_costs),
          capacity_workforce: mode === 'positions' ? draft.capacity_workforce : [],
        })
        return
      }
      case 'capex':
        setDraft({ ...draft, capex: on ? (saved.capex ?? prev?.capex ?? { project_threshold: null, cash_out: false }) : null })
        return
      case 'sales':
        setDraft({
          ...draft,
          sales: on
            ? (saved.sales ??
              prev?.sales ?? {
                entities: [],
                outer: 'business_line',
                inner: null,
                figures: ['sales'],
                detail_rule: 'share',
                detail_value: '80',
                // Last year's actuals; a forecast also the year to date.
                comparisons: [{ kind: 'prior_year_actuals' }, ...(draft.actuals_through ? [{ kind: 'actuals' as const }] : [])],
              })
            : null,
        })
    }
  }

  const round = view?.round
  const ready = !creating && view && draft && round && guide
  const sourceName = scope?.source_round ? (versionNames[scope.source_round] ?? scope.source_round) : null
  const refName = guide?.ref?.name
  const wasOf = (s: StepId, what: string) => <Was round={refName} value={was(guide?.refDiffs ?? null, s, what)} />
  const stepWarnings = (s: StepId) =>
    (guide?.warnings ?? []).filter((w) => w.step === s).map((w) => (w.how ? `${w.text} ${w.how}` : w.text))
  const isOn = (m: ModuleId) => (draft ? moduleOn(draft, m, capacityShown) : false)

  const rail = guide
    ? STEPS.map((s) => ({
        id: s.id,
        label: s.label,
        summary:
          s.id === 'review'
            ? guide.changes.length
              ? `${guide.changes.length} unsaved`
              : 'Nothing to save'
            : draft
              ? summary(s.id, draft, guide.ctx)
              : '',
        off: !!s.module && !isOn(s.module),
        changed: guide.changes.some((d) => d.step === s.id) || (s.id === 'review' && guide.changes.length > 0),
        warn: guide.warnings.filter((w) => w.step === s.id).length,
      }))
    : []
  // The next step, skipping modules that are off.
  const next = rail.slice(rail.findIndex((s) => s.id === step) + 1).find((s) => !s.off)
  // Cost center planning's tabs come before the next step.
  const nextTab = step === 'cost_center_planning' ? CC_TABS[CC_TABS.findIndex((t) => t.tab === ccTab) + 1] : undefined

  function moduleHead(m: ModuleId, title: string, hint: string) {
    const prev = guide?.ref ? moduleOn(guide.ref.setup, m) : null
    return (
      <StepHead
        title={title}
        hint={hint}
        warnings={stepWarnings(m)}
        module={{
          on: isOn(m),
          fixed: m === 'cost_center_planning',
          onChange: (on) => setModule(m, on),
          // The head says only whether the previous round planned the module; its settings'
          // differences show on their cards.
          was: prev !== null && prev !== isOn(m) && <Was round={refName} value={prev ? 'On' : 'Off'} />,
        }}
      />
    )
  }

  const offCard = (
    <section className="su-card sg-off">
      <p className="su-hint">Not planned in this round. Switch it on to set it up.</p>
    </section>
  )

  function stepBody() {
    if (!view || !draft || !round || !guide) return null
    switch (step) {
      case 'round':
        return (
          <>
            <StepHead
              title="Round"
              hint={`${round.kind === 'budget' ? 'Budget' : 'Forecast'} for fiscal year ${round.fiscal_year}, status ${round.status}. Its periods and deadline.`}
              warnings={stepWarnings('round')}
            />
            <section className="su-card">
              <CreatedFrom view={view} sourceName={view.copied_from ? (versionNames[view.copied_from] ?? view.copied_from) : null} />
              <div className="su-body su-row">
                <label className="su-field">
                  Deadline
                  <input
                    className="su-input"
                    type="date"
                    value={draft.deadline ?? ''}
                    onChange={(e) => setDraft({ ...draft, deadline: e.target.value || null })}
                  />
                </label>
                <PeriodFields
                  kind={round.kind}
                  periods={view.periods}
                  grain={draft.grain ?? 'month'}
                  through={draft.actuals_through ?? null}
                  latest={view.latest_actuals}
                  onChange={(grain, actuals_through) => setDraft({ ...draft, grain, actuals_through })}
                />
                {wasOf('round', 'Planned by')}
              </div>
              {round.status === 'setup' && (
                <div className="su-note warn">
                  Planners can’t enter values until the round is opened: under Review &amp; save once saved, or on Home.
                </div>
              )}
              {round.kind === 'forecast' && (
                <ForecastActuals
                  view={view}
                  through={draft.actuals_through ?? null}
                  onRefreshed={() => void setupApi.get(view.round.code).then(setView)}
                />
              )}
            </section>
          </>
        )
      case 'cost_centers':
        return (
          <>
            <StepHead
              title="Cost centers"
              hint="The cost centers this round plans. Every module plans the same ones."
              warnings={stepWarnings('cost_centers')}
            >
              {wasOf('cost_centers', 'Cost centers planned')}
            </StepHead>
            {scope && (
              <CostCentersTab
                draft={draft}
                setDraft={setDraft}
                rows={scope.cost_centers}
                fiscalYear={round.fiscal_year}
                sourceName={sourceName}
              />
            )}
          </>
        )
      case 'modules':
        return (
          <>
            <StepHead
              title="Modules"
              hint="What this round plans besides costs. Each module that is on has a step of its own."
              warnings={[]}
            />
            <Modules
              draft={draft}
              saved={view.setup}
              ctx={guide.ctx}
              savedCtx={guide.ctx}
              reference={guide.ref}
              onToggle={setModule}
              onOpen={(m) => setStep(m)}
            />
          </>
        )
      case 'cost_center_planning':
        return (
          <>
            {moduleHead(
              'cost_center_planning',
              'Cost center planning',
              'Costs per cost center and account: how planners enter them, next to which columns, on which accounts.',
            )}
            <div className="seg sg-tabs" role="tablist" aria-label="Cost center planning">
              {CC_TABS.map((t) => (
                <button key={t.tab} type="button" role="tab" aria-selected={ccTab === t.tab} onClick={() => setCcTab(t.tab)}>
                  {t.label}
                </button>
              ))}
            </div>
            {ccTab === 'forms' && (
              <div className="su-layout">
                <div className="su-col">
                  <EntryForms
                    draft={draft}
                    setDraft={setDraft}
                    accounts={accounts}
                    profiles={profiles}
                    rounds={rounds}
                    current={code}
                    was={
                      <>
                        {wasOf('cost_center_planning', 'Default entry form')}
                        {was(guide.refDiffs, 'cost_center_planning', 'Entry form exceptions') !== null && (
                          <Was round={refName} value="other exceptions" />
                        )}
                      </>
                    }
                  />
                  <Comparisons
                    columns={draft.comparisons}
                    onChange={(comparisons) => setDraft({ ...draft, comparisons })}
                    actualsThrough={draft.actuals_through}
                    rounds={rounds}
                    current={code}
                    actuals={view.actuals_available}
                    periods={view.periods}
                    latest={view.latest_actuals ?? null}
                    was={wasOf('cost_center_planning', 'Comparison columns')}
                  />
                  <Profiles
                    profiles={profiles}
                    periods={view.periods}
                    fiscalYear={round.fiscal_year}
                    onChanged={() => void loadProfiles()}
                  />
                </div>
                <PlannerPreview
                  draft={draft}
                  accounts={accounts}
                  profiles={profiles}
                  versionNames={versionNames}
                  roundName={round.name}
                  fiscalYear={round.fiscal_year}
                  periods={view.periods}
                  sampleCostCenter={view.sample_cost_center}
                  actualsAvailable={view.actuals_available}
                  forecast={round.kind === 'forecast'}
                />
              </div>
            )}
            {ccTab === 'accounts' && scope && (
              <div className="su-scope">
                <AccountsTab
                  draft={draft}
                  setDraft={setDraft}
                  rows={scope.accounts}
                  fiscalYear={round.fiscal_year}
                  sourceName={sourceName}
                  was={
                    <>
                      {wasOf('cost_center_planning', 'Account groups planned')}
                      {was(guide.refDiffs, 'cost_center_planning', 'Accounts not planned') !== null && (
                        <Was round={refName} value={`${guide.ref?.setup.not_planned_accounts.length ?? 0} not planned`} />
                      )}
                    </>
                  }
                />
              </div>
            )}
            {ccTab === 'sets' && scope && (
              <div className="su-scope">
                <AccountSetsTab
                  draft={draft}
                  setDraft={setDraft}
                  rows={scope.cost_centers}
                  sourceName={sourceName}
                  was={
                    was(guide.refDiffs, 'cost_center_planning', 'Account sets') !== null && (
                      <Was round={refName} value={(guide.ref?.setup.account_sets ?? []).map((s) => s.name).join(', ') || 'none'} />
                    )
                  }
                />
              </div>
            )}
          </>
        )
      case 'capacity':
        return (
          <>
            {moduleHead('capacity', 'Capacity', 'Hours of productive cost centers, credited to their activity accounts.')}
            {isOn('capacity') && (wasOf('capacity', 'Work center capacity') || null)}
            {isOn('capacity')
              ? scope && (
                  <div className="su-scope">
                    <CapacityTab
                      draft={draft}
                      setDraft={setDraft}
                      rows={scope.cost_centers}
                      fiscalYear={round.fiscal_year}
                      sourceName={sourceName}
                      onOpenWorkforce={() => setStep('workforce')}
                    />
                  </div>
                )
              : offCard}
          </>
        )
      case 'workforce':
        return (
          <>
            {moduleHead(
              'workforce',
              'Workforce',
              'FTE and headcount per cost center by staff type and category, as month-end levels. Cost center owners and their deputies plan it next to their costs, under the same status.',
            )}
            {isOn('workforce') ? (
              <div className="su-layout">
                <div className="su-col">
                  <Workforce
                    draft={draft}
                    setDraft={setDraft}
                    saved={view.setup.workforce_mode ?? null}
                    savedPersonnel={!!view.setup.personnel_costs}
                    round={round}
                    onNote={setNote}
                    was={
                      <>
                        {wasOf('workforce', 'Mode')}
                        {was(guide.refDiffs, 'workforce', 'Personnel costs') !== null && (
                          <Was
                            round={refName}
                            value={`personnel costs ${was(guide.refDiffs, 'workforce', 'Personnel costs')?.toLowerCase()}`}
                          />
                        )}
                      </>
                    }
                  />
                </div>
                <WorkforcePreview
                  draft={draft}
                  roundName={round.name}
                  fiscalYear={round.fiscal_year}
                  periods={view.periods}
                  sampleCostCenter={view.sample_cost_center}
                  versionNames={versionNames}
                  staffTypes={staffTypes}
                  staffCategories={staffCategories}
                />
              </div>
            ) : (
              offCard
            )}
          </>
        )
      case 'capex':
        return (
          <>
            {moduleHead(
              'capex',
              'Capex',
              'Investments per cost center as one list, confirmed by approvers above the cost center and by controllers.',
            )}
            {isOn('capex') ? <Capex draft={draft} setDraft={setDraft} round={round} was={wasOf('capex', 'Settings')} /> : offCard}
            {!isOn('capex') && view.setup.capex != null && (
              <div className="su-note warn">The save is refused while the round has investments.</div>
            )}
          </>
        )
      case 'sales':
        return (
          <>
            {moduleHead('sales', 'Sales', 'Sales and order intake per entity, on lines by business line, customer, product or country.')}
            {isOn('sales') ? (
              <SalesSetup
                draft={draft}
                setDraft={setDraft}
                was={wasOf('sales', 'Settings')}
                profiles={profiles}
                periods={view.periods}
                fiscalYear={round.fiscal_year}
                onProfilesChanged={() => void loadProfiles()}
                comparisons={{
                  rounds,
                  current: code,
                  actuals: view.actuals_available,
                  latest: view.latest_actuals ?? null,
                  was: wasOf('sales', 'Comparison columns'),
                }}
              />
            ) : (
              offCard
            )}
            {!isOn('sales') && view.setup.sales != null && (
              <div className="su-note warn">The save is refused while the round has sales plan values.</div>
            )}
          </>
        )
      case 'review':
        return (
          <>
            <StepHead
              title="Review & save"
              hint="The round step by step, what the draft changes, and how it differs from the previous round."
              warnings={[]}
            />
            <Review
              steps={rail}
              changes={guide.changes}
              warnings={guide.warnings}
              reference={guide.ref && guide.refDiffs ? { name: guide.ref.name, diffs: guide.refDiffs } : null}
              status={round.status}
              saving={saving}
              saveLabel={clearing && !clearingLocked ? 'Clear and save' : 'Save setup'}
              onOpen={setStep}
              onSave={() => void save(!!clearing && !clearingLocked)}
            />
            {round.status === 'setup' && !dirty && (
              <RoundPrep
                round={round}
                here="setup"
                onGo={onGo}
                onOpened={() => {
                  onRoundsChanged()
                  void setupApi.get(round.code).then(setView)
                }}
              />
            )}
          </>
        )
    }
  }

  return (
    <div className="su">
      <PageHeader
        eyebrow="Round setup"
        title={creating ? 'New planning round' : round ? round.name : 'Planning rounds'}
        actions={
          !creating && (
            <button type="button" className="su-btn primary" onClick={() => leave(() => setCreating(true))}>
              New round
            </button>
          )
        }
      />

      {/* Creating a round is a step of its own: what the new round takes from an earlier one.
          Its steps are set up afterwards, on the round itself. */}
      {creating && (
        <NewRoundCard
          rounds={rounds}
          onCancel={() => setCreating(false)}
          onCreated={(created) => {
            setCreating(false)
            setJustCreated(created)
            setStep('round')
            onRoundsChanged(created)
          }}
        />
      )}
      {!creating && justCreated === code && (
        <div className="su-note ok">
          Round created, in status setup: planners don’t see it yet. Go through its steps; all of it stays changeable until you open the
          round on the status page.
        </div>
      )}
      {!creating && note && <div className={`su-note ${note.kind}`}>{note.text}</div>}

      {ready && (
        <div className="sg">
          <Rail steps={rail} current={step} onPick={setStep} />
          <div className="sg-main">
            {stepBody()}
            {nextTab ? (
              <div className="sg-next">
                <button
                  type="button"
                  className="su-btn"
                  onClick={() => {
                    setCcTab(nextTab.tab)
                    window.scrollTo(0, 0)
                  }}
                >
                  Next: {nextTab.label}
                </button>
              </div>
            ) : (
              next && (
                <div className="sg-next">
                  <button
                    type="button"
                    className="su-btn"
                    onClick={() => {
                      setStep(next.id)
                      setCcTab('forms')
                      window.scrollTo(0, 0)
                    }}
                  >
                    Next: {next.label}
                  </button>
                </div>
              )
            )}
          </div>
        </div>
      )}

      <SaveBar
        dirty={dirty && !creating}
        label={`Unsaved changes to ${round?.name}`}
        saving={saving}
        error={saveError}
        notice={clearing && <ClearingNotice clearing={clearing} />}
        saveLabel={clearing && !clearingLocked ? 'Clear and save' : 'Save setup'}
        onDiscard={() => {
          if (!view) return
          setDraft(view.setup)
          setCapacityShown(false)
        }}
        onSave={() => void save(!!clearing && !clearingLocked)}
      />
    </div>
  )
}
