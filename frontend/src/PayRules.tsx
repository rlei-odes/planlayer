import { plural, t } from '@lingui/core/macro'
import { useCallback, useEffect, useState } from 'react'
import { format, formatNumber, number, parse, parseNumber } from './amounts'
import { api, type Me, type PayRule, type PayRules as Rules, type PayRulesPage, errorText } from './api'
import Select from './Select'
import { FIELD, LIMIT } from './limits'
import { useUnsaved } from './unsaved'
import { useCloseGuard } from './closeGuard'
import { LOCALE } from './locale'

// The round's personnel cost rules (ADR 0022), for HR and controllers: an account per staff type
// and whether its amounts are typed; yearly extras, raises, long-service awards and
// contributions, each with its account and optionally one entity; the bonus account; and the
// minimum group size below which a total would show someone's pay.

type Kind = PayRule['kind']
const KIND: Record<Kind, { label: string; hint: string }> = {
  extra: { label: t`Yearly extra`, hint: t`e.g. a 13th salary or holiday pay, spread over the year` },
  raise: { label: t`Raise`, hint: t`a percentage on base pay and extras, from a month` },
  award: { label: t`Long-service award`, hint: t`paid in the month someone completes n years` },
  contribution: { label: t`Contribution`, hint: t`a rate on gross pay, up to a monthly ceiling` },
}
const KINDS: Kind[] = ['extra', 'raise', 'award', 'contribution']
const MONTH_YEAR = new Intl.DateTimeFormat(LOCALE, { month: 'short', year: 'numeric', timeZone: 'UTC' })
const SAFE_MIN = 3

/** A rule's terms in one line. */
function terms(r: PayRule): string {
  switch (r.kind) {
    case 'extra': {
      const n = Number(r.salaries)
      return plural(n, {
        one: `# salary a year (${{ percent: number((n * 100) / 12, 2, 2) }} % of base pay)`,
        other: `# salaries a year (${{ percent: number((n * 100) / 12, 2, 2) }} % of base pay)`,
      })
    }
    case 'raise':
      return t`${{ percent: number(Number(r.percent), 4) }} % from ${{ month: r.starts ? MONTH_YEAR.format(new Date(r.starts)) : '–' }}`
    case 'contribution':
      return `${number(Number(r.percent), 4)} %${r.ceiling ? ` ${t`up to ${{ ceiling: format(r.ceiling) }} a month`}` : `, ${t`no ceiling`}`}`
    case 'award':
      return r.steps
        .map(
          (s) =>
            `${t({ message: `${{ years: s.years }} y`, comment: 'years of service, as short as possible' })}: ${s.salaries ? plural({ salaries: Number(s.salaries) }, { one: '# salary', other: '# salaries' }) : format(s.amount ?? null)}`,
        )
        .join(' · ')
  }
}

export default function PayRules({ version, me, onSaved }: { version: string; me: Me; onSaved: () => void }) {
  const [page, setPage] = useState<PayRulesPage | null>(null)
  const [draft, setDraft] = useState<Rules | null>(null)
  const [editing, setEditing] = useState<{ index: number | null; rule: PayRule } | null>(null)
  const [message, setMessage] = useState<{ kind: 'error' | 'ok'; text: string } | null>(null)
  const [busy, setBusy] = useState(false)

  const load = useCallback(() => {
    api.payRules(version).then(
      (p) => {
        setPage(p)
        setDraft(p.rules)
      },
      (e: unknown) => setMessage({ kind: 'error', text: errorText(e) }),
    )
  }, [version])
  useEffect(load, [load])
  const dirty = !!page && !!draft && JSON.stringify(draft) !== JSON.stringify(page.rules)
  useUnsaved(dirty)

  if (!page || !draft) return message ? <div className="su-note error">{message.text}</div> : null

  const editable = page.on && page.may_edit
  const accounts = page.accounts.map((a) => ({ value: a.code, label: `${a.code} ${a.name}` }))
  const accountName = Object.fromEntries(page.accounts.map((a) => [a.code, a.name]))
  const entityName = Object.fromEntries(page.entities.map((e) => [e.code, e.name]))

  async function save() {
    if (!draft) return
    setBusy(true)
    try {
      const saved = await api.savePayRules(version, draft)
      setPage(saved)
      setDraft(saved.rules)
      setMessage({ kind: 'ok', text: t`Rules saved; every cost center’s totals are recomputed.` })
      onSaved()
    } catch (e) {
      setMessage({ kind: 'error', text: errorText(e) })
    } finally {
      setBusy(false)
    }
  }

  const minLow = draft.min_group < SAFE_MIN

  return (
    <>
      {message && <div className={`su-note ${message.kind === 'error' ? 'error' : 'ok'}`}>{message.text}</div>}

      <section className={`su-card pc-module${page.on ? ' on' : ''}`}>
        <div>
          <strong>{page.on ? t`On` : t`Off`}</strong>
          <span className="su-hint">
            {page.workforce_positions
              ? page.on
                ? t`Positions carry pay; their costs go to the accounts below, on the cost center charged.`
                : t`Switched on in the round’s setup.`
              : t`Needs workforce planning by positions.`}
          </span>
        </div>
      </section>

      {page.on && (
        <>
          <section className="su-card">
            <div className="fw-card-head">
              <h3>{t`Staff types`}</h3>
              <span className="su-hint">
                {t`Salaried: pay is calculated with the rules. Amount: a monthly amount is entered per position (freelancers, agency, hourly paid), nothing added.`}
              </span>
            </div>
            <div className="tbl-scroll">
              <table className="tbl pc-types">
                <thead>
                  <tr>
                    <th>{t`Staff type`}</th>
                    <th>{t`Account`}</th>
                    <th>{t`Pay`}</th>
                  </tr>
                </thead>
                <tbody>
                  {draft.staff_types.map((entry, i) => {
                    const set = (patch: Partial<typeof entry>) =>
                      setDraft({ ...draft, staff_types: draft.staff_types.map((x, j) => (j === i ? { ...x, ...patch } : x)) })
                    return (
                      <tr key={entry.code}>
                        <td>
                          <span className="pl-code">{entry.code}</span> {entry.name}
                          {entry.external && <span className="wf-ext">{t`external`}</span>}
                        </td>
                        <td className="pc-account">
                          <Select
                            label={t`Account of ${{ staff_type: entry.name ?? '' }}`}
                            value={entry.account ?? ''}
                            onChange={(v) => set({ account: v || null })}
                            searchable
                            disabled={!editable}
                            options={[{ value: '', label: t`Not costed` }, ...accounts]}
                          />
                        </td>
                        <td>
                          <div className="seg" role="group" aria-label={t`Pay of ${{ staff_type: entry.name ?? '' }}`}>
                            {(
                              [
                                [false, t`Salaried`],
                                [true, t`Amount`],
                              ] as const
                            ).map(([typed, label]) => (
                              <button
                                key={String(typed)}
                                type="button"
                                aria-pressed={entry.typed === typed}
                                disabled={!editable || !entry.account}
                                onClick={() => set({ typed })}
                              >
                                {label}
                              </button>
                            ))}
                          </div>
                        </td>
                      </tr>
                    )
                  })}
                </tbody>
              </table>
            </div>
            {draft.staff_types.some((entry) => !entry.account) && (
              <p className="su-hint pc-warn">{t`Staff types without an account aren’t costed: their positions add nothing.`}</p>
            )}
          </section>

          <section className="su-card">
            <div className="fw-card-head">
              <h3>{t`Rules`}</h3>
              <span className="su-hint">{t`On salaried positions. A rule for one entity applies to its cost centers only.`}</span>
              <span className="cp-grow" />
              {editable && (
                <span className="btn-row">
                  {KINDS.map((k) => (
                    <button
                      key={k}
                      type="button"
                      className="su-btn sm"
                      title={KIND[k].hint}
                      onClick={() =>
                        setEditing({
                          index: null,
                          rule: {
                            kind: k,
                            name: k === 'extra' ? t`13th salary` : '',
                            account: '',
                            entity: null,
                            salaries: k === 'extra' ? '1' : null,
                            percent: null,
                            ceiling: null,
                            starts: k === 'raise' ? page.periods[0] : null,
                            steps: k === 'award' ? [{ years: 10, salaries: '1', amount: null }] : [],
                          },
                        })
                      }
                    >
                      <span className="pl-plus">+</span> {KIND[k].label}
                    </button>
                  ))}
                </span>
              )}
            </div>
            {draft.rules.length === 0 ? (
              <p className="su-hint wf-empty">{t`No rules: salaried positions cost their monthly salary only.`}</p>
            ) : (
              <div className="tbl-scroll">
                <table className="tbl pc-rules">
                  <thead>
                    <tr>
                      <th>{t`Rule`}</th>
                      <th>{t({ message: 'Terms', comment: 'what a pay rule grants: percentage, amount, from when' })}</th>
                      <th>{t`Account`}</th>
                      <th>{t`Entity`}</th>
                      <th />
                    </tr>
                  </thead>
                  <tbody>
                    {draft.rules.map((r, i) => (
                      <tr key={i}>
                        <td>
                          <strong>{r.name}</strong>
                          <span className="muted"> · {KIND[r.kind].label}</span>
                        </td>
                        <td>{terms(r)}</td>
                        <td title={`${r.account} ${accountName[r.account] ?? ''}`}>
                          <span className="pl-code">{r.account}</span> {accountName[r.account] ?? ''}
                        </td>
                        <td className={r.entity ? undefined : 'muted'} title={r.entity ? entityName[r.entity] : undefined}>
                          {r.entity ?? t`all`}
                        </td>
                        <td className="right">
                          {editable && (
                            <span className="btn-row">
                              <button type="button" className="su-btn ghost sm" onClick={() => setEditing({ index: i, rule: r })}>
                                {t`Edit`}
                              </button>
                              <button
                                type="button"
                                className="su-btn ghost sm danger"
                                onClick={() => setDraft({ ...draft, rules: draft.rules.filter((_, j) => j !== i) })}
                              >
                                {t`Remove`}
                              </button>
                            </span>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>

          <section className="su-card pc-settings">
            <label className="su-field">
              {t`Bonus account`}
              <Select
                label={t`Bonus account`}
                value={draft.bonus_account ?? ''}
                onChange={(v) => setDraft({ ...draft, bonus_account: v || null })}
                searchable
                disabled={!editable}
                options={[{ value: '', label: t`No bonus` }, ...accounts]}
              />
              <span className="su-hint">{t`Bonuses are yearly amounts per position, spread over the months worked.`}</span>
            </label>
            <div className="su-field">
              {t`Review`}
              <div className="seg" role="group" aria-label={t`Review`}>
                {(
                  [
                    [true, t`Before approval`],
                    [false, t`Off`],
                  ] as const
                ).map(([on, label]) => (
                  <button
                    key={String(on)}
                    type="button"
                    aria-pressed={draft.review_required === on}
                    disabled={!editable || !me.is_hr}
                    onClick={() => setDraft({ ...draft, review_required: on })}
                  >
                    {label}
                  </button>
                ))}
              </div>
              <span className="su-hint">
                {draft.review_required
                  ? t`A cost center is approved once HR has confirmed its pay. Set by HR.`
                  : t`Approval doesn’t wait for HR. HR still hands each cost center’s pay over. Set by HR.`}
              </span>
            </div>
            <label className="su-field pc-min">
              {t`Minimum group size`}
              <input
                className={`su-input num${minLow ? ' pc-low' : ''}`}
                type="number"
                min={1}
                value={draft.min_group}
                disabled={!editable || !me.is_hr}
                onChange={(e) => setDraft({ ...draft, min_group: Math.max(1, Number(e.target.value) || 1) })}
              />
              <span className={`su-hint${minLow ? ' pc-low' : ''}`}>
                {minLow
                  ? t`Below ${SAFE_MIN}, a total can show one or two people’s pay to everyone who reads the cost center.`
                  : t`Positions an account on a cost center needs before others see its total. Set by HR.`}
              </span>
            </label>
          </section>

          {editable && (
            <div className="pc-savebar">
              <span className="su-hint">{dirty ? t`Unsaved changes to the rules.` : t`The rules are saved.`}</span>
              <button type="button" className="su-btn ghost" disabled={!dirty || busy} onClick={() => setDraft(page.rules)}>
                {t`Discard`}
              </button>
              <button type="button" className="su-btn primary" disabled={!dirty || busy} onClick={() => void save()}>
                {busy ? t`Saving…` : t`Save rules`}
              </button>
            </div>
          )}
        </>
      )}

      {editing && (
        <RuleDialog
          rule={editing.rule}
          page={page}
          onClose={() => setEditing(null)}
          onDone={(rule) => {
            const rules = [...draft.rules]
            if (editing.index === null) rules.push(rule)
            else rules[editing.index] = rule
            setDraft({ ...draft, rules })
            setEditing(null)
          }}
        />
      )}
    </>
  )
}

function RuleDialog({
  rule,
  page,
  onClose,
  onDone,
}: {
  rule: PayRule
  page: PayRulesPage
  onClose: () => void
  onDone: (rule: PayRule) => void
}) {
  // The rule's numbers in the user's separators, as typed numbers are read back: a stored
  // "1.224" would read as 1224 for a user of 1.234,56.
  const shown = (v: string | null | undefined) => (v ? formatNumber(v) : null)
  const asTyped = (x: PayRule): PayRule => ({
    ...x,
    percent: shown(x.percent),
    ceiling: shown(x.ceiling),
    steps: x.steps.map((s) => ({ ...s, salaries: shown(s.salaries), amount: shown(s.amount) })),
  })
  const [r, setR] = useState<PayRule>(() => asTyped(rule))
  // A yearly extra is typed as salaries per year or as a percentage of base pay; it is stored as
  // salaries (ADR 0022): 10.2 % is 1.224 salaries.
  const [extraAs, setExtraAs] = useState<'salaries' | 'percent'>('salaries')
  const [extraText, setExtraText] = useState(formatNumber(rule.salaries ?? null))
  // As typed in the user's number format (2,5 or 2.5); the rule is sent in plain decimals.
  const canonical = (s: string | null | undefined) => (s && s.trim() ? parseNumber(s) : null)
  const number = (s: string | null | undefined) => {
    const v = canonical(s)
    return v ? Number(v) : null
  }
  const extra = number(extraText)
  const salaries = extra === null ? null : extraAs === 'salaries' ? extra : (extra * 12) / 100
  const ceiling = r.ceiling ? parse(r.ceiling) : null
  const kind = KIND[r.kind]
  const dirty = JSON.stringify(r) !== JSON.stringify(asTyped(rule)) || extraText !== formatNumber(rule.salaries ?? null)
  const { request: dismiss, keyDown, guard, dialogRef } = useCloseGuard(dirty, onClose)

  const valid =
    r.name.trim() !== '' &&
    r.account !== '' &&
    (r.kind !== 'extra' || (salaries !== null && salaries > 0)) &&
    (!['raise', 'contribution'].includes(r.kind) || (number(r.percent) ?? 0) > 0) &&
    (r.kind !== 'contribution' || ceiling !== undefined) &&
    (r.kind !== 'award' ||
      (r.steps.length > 0 &&
        r.steps.every((s) => s.years > 0 && ((number(s.salaries) ?? 0) > 0 || Number(parse(s.amount ?? '') ?? 0) > 0)) &&
        new Set(r.steps.map((s) => s.years)).size === r.steps.length))

  function done() {
    onDone({
      ...r,
      name: r.name.trim(),
      salaries: r.kind === 'extra' && salaries !== null ? salaries.toFixed(4) : null,
      ceiling: r.kind === 'contribution' && ceiling ? ceiling : null,
      percent: canonical(r.percent) ?? null,
      steps: r.steps.map((s) => ({ ...s, salaries: canonical(s.salaries) ?? null, amount: s.amount ? (parse(s.amount) ?? null) : null })),
    })
  }

  const accounts = page.accounts.map((a) => ({ value: a.code, label: `${a.code} ${a.name}` }))

  return (
    <>
      <div className="il-backdrop" role="presentation" onMouseDown={(e) => e.target === e.currentTarget && dismiss()}>
        <form
          className="il-dialog pc-dialog"
          role="dialog"
          aria-modal="true"
          aria-labelledby="pc-rule-title"
          ref={dialogRef}
          tabIndex={-1}
          onKeyDown={keyDown}
          onSubmit={(e) => {
            e.preventDefault()
            if (valid) done()
          }}
        >
          <header className="il-head">
            <div>
              <div className="su-eyebrow">{kind.label}</div>
              <h3 id="pc-rule-title">{r.name.trim() || kind.label}</h3>
              <div className="ink-3 il-sub">{kind.hint}</div>
            </div>
            <button type="button" className="su-icon" aria-label={t`Close`} title={t`Close (Esc)`} onClick={dismiss}>
              ×
            </button>
          </header>
          <div className="il-body pc-dialog-body">
            <div className="pc-grid">
              <label className="su-field">
                {t`Name`}
                <input
                  maxLength={FIELD.title}
                  className="su-input"
                  value={r.name}
                  autoFocus
                  onChange={(e) => setR({ ...r, name: e.target.value })}
                />
              </label>
              <div className="su-field">
                {t`Account`}
                <Select
                  label={t`Account`}
                  value={r.account}
                  onChange={(v) => setR({ ...r, account: v })}
                  searchable
                  placeholder={t`Choose`}
                  options={accounts}
                />
              </div>
              <div className="su-field">
                {t`Entity`}
                <Select
                  label={t`Entity`}
                  value={r.entity ?? ''}
                  onChange={(v) => setR({ ...r, entity: v || null })}
                  options={[
                    { value: '', label: t`All entities` },
                    ...page.entities.map((e) => ({ value: e.code, label: `${e.code} ${e.name}` })),
                  ]}
                />
              </div>
            </div>

            {r.kind === 'extra' && (
              <div className="pc-grid pc-extra">
                <div className="su-field">
                  {t`Entered as`}{' '}
                  <div className="seg" role="group" aria-label={t`Entered as`}>
                    {(
                      [
                        ['salaries', t`Salaries per year`],
                        ['percent', t`% of base pay`],
                      ] as const
                    ).map(([value, label]) => (
                      <button
                        key={value}
                        type="button"
                        aria-pressed={extraAs === value}
                        onClick={() => {
                          if (value === extraAs) return
                          if (extra !== null)
                            setExtraText(String(+(value === 'percent' ? (extra * 100) / 12 : (extra * 12) / 100).toFixed(4)))
                          setExtraAs(value)
                        }}
                      >
                        {label}
                      </button>
                    ))}
                  </div>
                </div>
                <label className="su-field">
                  {extraAs === 'salaries' ? t`Salaries per year` : t`Percent of base pay`}
                  <input
                    maxLength={LIMIT.number}
                    className="su-input num"
                    inputMode="decimal"
                    value={extraText}
                    onChange={(e) => setExtraText(e.target.value)}
                  />
                  <span className="su-hint">
                    {salaries !== null
                      ? plural(
                          { count: +salaries.toFixed(4) },
                          {
                            one: `# salary a year = ${{ value: ((salaries * 100) / 12).toFixed(2) }} % of base pay, a twelfth each month`,
                            other: `# salaries a year = ${{ value: ((salaries * 100) / 12).toFixed(2) }} % of base pay, a twelfth each month`,
                          },
                        )
                      : t`e.g. 1 for a 13th salary, 0.5 for half of one; 10.2 % for Norway’s holiday pay`}
                  </span>
                </label>
              </div>
            )}

            {(r.kind === 'raise' || r.kind === 'contribution') && (
              <div className="pc-grid">
                <label className="su-field">
                  {r.kind === 'raise' ? 'Raise %' : 'Rate %'}
                  <input
                    maxLength={LIMIT.number}
                    className="su-input num"
                    inputMode="decimal"
                    value={r.percent ?? ''}
                    onChange={(e) => setR({ ...r, percent: e.target.value || null })}
                  />
                </label>
                {r.kind === 'raise' ? (
                  <div className="su-field">
                    {t`From`}
                    <Select
                      label={t`From`}
                      value={r.starts ?? ''}
                      onChange={(v) => setR({ ...r, starts: v })}
                      options={page.periods.map((p) => ({ value: p, label: MONTH_YEAR.format(new Date(p)) }))}
                    />
                    <span className="su-hint">{t`On base pay and yearly extras; several raises compound.`}</span>
                  </div>
                ) : (
                  <label className="su-field">
                    {t`Monthly ceiling`} <span className="ink-3">{t`(optional)`}</span>
                    <input
                      maxLength={LIMIT.number}
                      className={`su-input num${ceiling === undefined ? ' invalid' : ''}`}
                      inputMode="decimal"
                      value={r.ceiling ?? ''}
                      placeholder={t`none`}
                      onChange={(e) => setR({ ...r, ceiling: e.target.value || null })}
                    />
                    <span className="su-hint">{t`Pay above it bears no contribution, per person and month (pro rata in part months).`}</span>
                  </label>
                )}
              </div>
            )}

            {r.kind === 'award' && (
              <div className="su-field">
                {t`Steps`}
                <table className="tbl pc-steps">
                  <thead>
                    <tr>
                      <th className="num">{t`Years of service`}</th>
                      <th className="num">{t`Salaries`}</th>
                      <th className="num">{t`or amount`}</th>
                      <th />
                    </tr>
                  </thead>
                  <tbody>
                    {r.steps.map((s, i) => {
                      const set = (patch: Partial<typeof s>) =>
                        setR({ ...r, steps: r.steps.map((x, j) => (j === i ? { ...x, ...patch } : x)) })
                      return (
                        <tr key={i}>
                          <td>
                            <input
                              className="su-input num"
                              type="number"
                              min={1}
                              value={s.years}
                              onChange={(e) => set({ years: Number(e.target.value) })}
                            />
                          </td>
                          <td>
                            <input
                              maxLength={LIMIT.number}
                              className="su-input num"
                              inputMode="decimal"
                              value={s.salaries ?? ''}
                              onChange={(e) => set({ salaries: e.target.value || null, amount: e.target.value ? null : s.amount })}
                            />
                          </td>
                          <td>
                            <input
                              maxLength={LIMIT.number}
                              className="su-input num"
                              inputMode="decimal"
                              value={s.amount ?? ''}
                              onChange={(e) => set({ amount: e.target.value || null, salaries: e.target.value ? null : s.salaries })}
                            />
                          </td>
                          <td>
                            <button
                              type="button"
                              className="su-btn ghost sm danger"
                              onClick={() => setR({ ...r, steps: r.steps.filter((_, j) => j !== i) })}
                            >
                              {t`Remove`}
                            </button>
                          </td>
                        </tr>
                      )
                    })}
                  </tbody>
                </table>
                <button
                  type="button"
                  className="su-btn sm pc-add-step"
                  onClick={() =>
                    setR({ ...r, steps: [...r.steps, { years: (r.steps.at(-1)?.years ?? 0) + 15, salaries: '1', amount: null }] })
                  }
                >
                  <span className="pl-plus">+</span> {t`Step`}
                </button>
                <span className="su-hint">
                  {t`Paid in the month of the entry date’s anniversary; positions without an entry date get none.`}
                </span>
              </div>
            )}
          </div>
          <footer className="il-foot">
            <span className="su-hint">{t`Saved with the rules.`}</span>
            <button type="button" className="su-btn ghost" onClick={dismiss}>
              {t`Cancel`}
            </button>
            <button type="submit" className="su-btn primary" disabled={!valid}>
              {t`Done`}
            </button>
          </footer>
        </form>
      </div>
      {guard}
    </>
  )
}
