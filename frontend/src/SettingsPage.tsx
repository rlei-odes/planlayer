import { plural, t } from '@lingui/core/macro'
import { Trans } from '@lingui/react/macro'
import { type ReactNode, useCallback, useEffect, useMemo, useState } from 'react'
import { api, type Signs, errorText } from './api'
import Connections from './Connections'
import PayKey from './PayKey'
import { detail, example, type NumberFormat } from './amounts'
import { NumberFormatFields } from './NumberFormat'
import { LANGUAGES } from './i18n'
import { LanguageDefault } from './Language'
import LoginSettingsCard from './LoginSettings'
import PageHeader from './PageHeader'
import SaveBar from './SaveBar'
import Schedules from './Schedules'

// Installation settings (E-12), for the admin: the sign convention of published amounts
// (ADR 0019), and the number format of users without one of their own. Plan values stay natural-positive in Planlayer and in `amount`; `amount_signed`
// follows the convention chosen here, by each account's role.

type Convention = Signs['convention']
type Note = { kind: 'ok' | 'error'; text: string }

const CONVENTIONS: { value: Convention; label: string; hint: string }[] = [
  { value: 'ledger', label: t`Ledger`, hint: t`debit positive, as the ERP books` },
  { value: 'result', label: t`Result`, hint: t`profit positive, as P&L reports read` },
]
// The sign per role, as in planlayer.domain.signs.
const SIGN: Record<Convention, Record<'cost' | 'revenue' | 'credit', 1 | -1>> = {
  ledger: { cost: 1, revenue: -1, credit: -1 },
  result: { cost: -1, revenue: 1, credit: 1 },
}
const EXAMPLE = 1000

type Section = 'login' | 'connections' | 'schedules' | 'paykey' | 'language' | 'numbers' | 'signs' | 'goals'
const SECTIONS: { value: Section; label: string; sub: string }[] = [
  { value: 'login', label: t`Login`, sub: t`Local accounts, OpenID Connect or LDAP.` },
  { value: 'connections', label: t`Connections`, sub: t`The databases Planlayer connects to.` },
  { value: 'schedules', label: t`Schedules`, sub: t`Scheduled sync, checks and backup.` },
  { value: 'paykey', label: t`Pay key`, sub: t`The key that encrypts salaries and the login’s client secret.` },
  ...(LANGUAGES.length > 1 ? [{ value: 'language' as const, label: t`Language`, sub: t`The installation’s default language.` }] : []),
  { value: 'numbers', label: t`Number format`, sub: t`The installation’s default format for amounts.` },
  { value: 'signs', label: t`Published signs`, sub: t`The sign of amounts in the published tables.` },
  { value: 'goals', label: t`Goals`, sub: t`Strategic initiatives and the goals of entities and cost centers.` },
]

export default function SettingsPage({
  initial,
  goals,
  onGoals,
}: {
  initial?: string | null
  goals: boolean
  onGoals: (on: boolean) => void
}) {
  // The tab a link asked for (Home's setup steps, a scheduled job), or the first. Back from an
  // OpenID Connect test, the Login tab shows its result.
  const first: Section = SECTIONS.find((s) => s.value === initial)?.value ?? 'login'
  const [section, setSection] = useState<Section>(first)
  // A tab stays mounted once opened, so its unsaved changes survive switching tabs; its button
  // shows a dot while it has them. Only the open tab's bar shows.
  const [visited, setVisited] = useState<Set<Section>>(() => new Set([first]))
  const [dirty, setDirty] = useState<Set<Section>>(new Set())
  const current = SECTIONS.find((s) => s.value === section) ?? SECTIONS[0]
  const open = (s: Section) => {
    setSection(s)
    setVisited((v) => new Set(v).add(s))
  }
  const reporter = useCallback(
    (s: Section) => (d: boolean) =>
      setDirty((prev) => {
        if (prev.has(s) === d) return prev
        const next = new Set(prev)
        if (d) next.add(s)
        else next.delete(s)
        return next
      }),
    [],
  )
  const [onLogin, onSchedules, onLanguage, onNumbers, onSigns] = useMemo(
    () => [reporter('login'), reporter('schedules'), reporter('language'), reporter('numbers'), reporter('signs')],
    [reporter],
  )
  const tab = (s: Section, body: ReactNode) =>
    visited.has(s) && (
      <div key={s} className="su-panel" hidden={section !== s}>
        {body}
      </div>
    )
  return (
    <div className="su st-settings">
      <PageHeader
        eyebrow={t`Settings`}
        title={current.label}
        sub={current.sub}
        tabs={
          <div className="seg" role="group" aria-label={t`Section`}>
            {SECTIONS.map((s) => (
              <button key={s.value} type="button" aria-pressed={section === s.value} onClick={() => open(s.value)}>
                {s.label}
                {dirty.has(s.value) && <span className="set-dirty" title={t`Unsaved changes`} />}
              </button>
            ))}
          </div>
        }
      />
      {tab('login', <LoginSettingsCard onDirty={onLogin} />)}
      {tab('connections', <Connections />)}
      {tab('schedules', <Schedules onDirty={onSchedules} />)}
      {tab('paykey', <PayKey />)}
      {tab('language', <LanguageDefault onDirty={onLanguage} />)}
      {tab('numbers', <NumberDefault onDirty={onNumbers} />)}
      {tab('signs', <PublishedSigns onDirty={onSigns} />)}
      {tab('goals', <GoalsSwitch on={goals} onChange={onGoals} />)}
    </div>
  )
}

/** The sign convention of published amounts (ADR 0019). */
function PublishedSigns({ onDirty }: { onDirty: (dirty: boolean) => void }) {
  const [signs, setSigns] = useState<Signs | null>(null)
  const [choice, setChoice] = useState<Convention | null>(null)
  const [note, setNote] = useState<Note | null>(null)
  const [saving, setSaving] = useState(false)
  const [saveError, setSaveError] = useState<string | null>(null)
  const changed = !!signs && !!choice && choice !== signs.convention
  useEffect(() => onDirty(changed), [changed, onDirty])

  useEffect(() => {
    api.signs().then(
      (s) => {
        setSigns(s)
        setChoice(s.convention)
      },
      (e: unknown) => setNote({ kind: 'error', text: errorText(e) }),
    )
  }, [])

  if (!signs || !choice) return note ? <div className="su-note error">{note.text}</div> : null

  async function save() {
    if (!choice) return
    setSaving(true)
    setSaveError(null)
    try {
      setSigns(await api.setSigns(choice))
      setNote({ kind: 'ok', text: t`Saved. Published rounds take it on their next publish run.` })
    } catch (e) {
      setSaveError(errorText(e))
    } finally {
      setSaving(false)
    }
  }

  const fmt = (n: number) => detail(n.toFixed(2))
  const roles = [
    { role: 'cost' as const, label: t`Cost`, count: signs.cost_accounts },
    { role: 'revenue' as const, label: t`Revenue`, count: signs.revenue_accounts },
    { role: 'credit' as const, label: t`Credit`, count: signs.credit_accounts },
  ]

  return (
    <div className="su-card">
      <h3>{t`Convention`}</h3>
      <p className="su-hint">
        <Trans>
          How <code>amount_signed</code> is signed in the published tables. <code>amount</code> stays positive. Applies from each round's
          next publish run.
        </Trans>
      </p>
      <div className="su-row fw-gap">
        <div className="seg" role="group" aria-label={t`Sign convention`}>
          {CONVENTIONS.map((c) => (
            <button
              key={c.value}
              type="button"
              aria-pressed={choice === c.value}
              title={c.hint}
              onClick={() => {
                setChoice(c.value)
                setNote(null)
              }}
            >
              {c.label}
            </button>
          ))}
        </div>
        <span className="ink-3">{CONVENTIONS.find((c) => c.value === choice)?.hint}</span>
      </div>

      <div className="tbl-card fw-gap set-roles">
        <table className="tbl">
          <thead>
            <tr>
              <th>{t`Role`}</th>
              <th className="right">{t`Accounts`}</th>
              <th className="right" title={t`As stored and published in amount`}>
                amount
              </th>
              <th className="right">amount_signed</th>
            </tr>
          </thead>
          <tbody>
            {roles.map((r) => (
              <tr key={r.role}>
                <td>{r.label}</td>
                <td className="num">{r.count}</td>
                <td className="num ink-3">{fmt(EXAMPLE)}</td>
                <td className="num">{fmt(EXAMPLE * SIGN[choice][r.role])}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {signs.credits.length > 0 && (
        <details className="fw-gap">
          <summary className="ink-2">{t`Credit accounts (${{ count: signs.credits.length }})`}</summary>
          <p className="set-list">
            {signs.credits.map((a) => (
              <span key={a.code} className="su-chip">
                <span className="code">{a.code}</span>
                {a.name}
              </span>
            ))}
          </p>
        </details>
      )}
      {signs.untyped.length > 0 && (
        <div className="su-note warn fw-gap">
          {plural(
            { count: signs.untyped.length },
            { one: '# account without a type, signed as costs:', other: '# accounts without a type, signed as costs:' },
          )}{' '}
          {signs.untyped
            .slice(0, 12)
            .map((a) => a.code)
            .join(', ')}
          {signs.untyped.length > 12 ? ', …' : ''}
        </div>
      )}
      {note && <div className={`su-note ${note.kind} fw-gap`}>{note.text}</div>}
      <SaveBar
        dirty={changed}
        label={t`Unsaved change to the published signs`}
        saving={saving}
        error={saveError}
        onDiscard={() => {
          setChoice(signs.convention)
          setSaveError(null)
        }}
        onSave={() => void save()}
      />
    </div>
  )
}

/** The installation's number format; a user's own choice in the top bar overrides it. */
function NumberDefault({ onDirty }: { onDirty: (dirty: boolean) => void }) {
  const [saved, setSaved] = useState<NumberFormat | null>(null)
  const [draft, setDraft] = useState<NumberFormat | null>(null)
  const [note, setNote] = useState<Note | null>(null)
  const [saving, setSaving] = useState(false)
  const [saveError, setSaveError] = useState<string | null>(null)
  const changed = !!saved && !!draft && JSON.stringify(saved) !== JSON.stringify(draft)
  useEffect(() => onDirty(changed), [changed, onDirty])

  useEffect(() => {
    api.me().then(
      (m) => {
        setSaved(m.number_default)
        setDraft(m.number_default)
      },
      (e: unknown) => setNote({ kind: 'error', text: errorText(e) }),
    )
  }, [])

  if (!saved || !draft) return note ? <div className="su-note error">{note.text}</div> : null

  async function save() {
    if (!draft) return
    setSaving(true)
    setSaveError(null)
    try {
      const next = await api.setDefaultNumberFormat(draft)
      setSaved(next)
      setDraft(next)
      setNote({ kind: 'ok', text: t`Saved. Users without a choice of their own see it on their next page load.` })
    } catch (e) {
      setSaveError(errorText(e))
    } finally {
      setSaving(false)
    }
  }

  return (
    <div className="su-card">
      <p className="su-hint">{t`The default for every user; each user may choose their own in the top bar. Display only.`}</p>
      <NumberFormatFields
        value={draft}
        onChange={(f) => {
          setDraft(f)
          setNote(null)
        }}
      />
      <p className="nf-example">{example(draft)}</p>
      {note && <div className={`su-note ${note.kind} fw-gap`}>{note.text}</div>}
      <SaveBar
        dirty={changed}
        label={t`Unsaved changes to the number format`}
        saving={saving}
        error={saveError}
        onDiscard={() => {
          setDraft(saved)
          setSaveError(null)
        }}
        onSave={() => void save()}
      />
    </div>
  )
}

/** Goals and initiatives on or off for every user (ADR 0042); off hides them, their data stays. */
function GoalsSwitch({ on, onChange }: { on: boolean; onChange: (on: boolean) => void }) {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  async function set(next: boolean) {
    setBusy(true)
    setError(null)
    try {
      onChange((await api.setGoalsOn(next)).on)
    } catch (e) {
      setError(errorText(e))
    } finally {
      setBusy(false)
    }
  }
  return (
    <div className="su-card">
      <h3>{t`Goals`}</h3>
      {error && <div className="su-note error">{error}</div>}
      <div className="su-row fw-gap">
        <div className="seg" role="group" aria-label={t`Goals`}>
          {[false, true].map((v) => (
            <button
              key={String(v)}
              type="button"
              aria-pressed={on === v}
              disabled={busy}
              onClick={() => {
                if (v !== on) void set(v)
              }}
            >
              {v ? t`On` : t`Off`}
            </button>
          ))}
        </div>
      </div>
    </div>
  )
}
