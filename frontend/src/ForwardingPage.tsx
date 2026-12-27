import { plural, t } from '@lingui/core/macro'
import { type ClipboardEvent, type KeyboardEvent, useCallback, useEffect, useRef, useState } from 'react'
import { detail, display, format, formatNumber, number as shownNumber, parseNumber, totalAbove } from './amounts'
import { api, type AccountCheck, type Forwarding, type ForwardingIn, type ForwardingPage as Page, errorText } from './api'
import PageHeader from './PageHeader'
import Select, { type Option } from './Select'
import { useCloseGuard } from './closeGuard'
import TreePicker from './TreePicker'
import { FIELD, LIMIT } from './limits'
import { useUnsaved } from './unsaved'

// Cost forwarding (ADR 0018), for the controller: a round's forwardings in a table, each edited
// with its receivers in a dialog. Saving recomputes every forwarding of the round; the charges and
// credits then show on the cost centers' sheets, read only.

type Method = Forwarding['method']
type Shares = NonNullable<Forwarding['shares']>
type Note = { kind: 'ok' | 'error'; text: string }
type Receiver = { cc: string; quantity: string }
type Draft = {
  original: string | null // the forwarding's code before this edit; null: a new one
  code: string
  name: string
  method: Method
  source: string
  shares: Shares
  amount: string
  rate: string
  unit: string
  group: string
  chargeCode: string
  chargeName: string
  creditCode: string
  creditName: string
  receivers: Receiver[]
  // Account codes follow the forwarding's code, and names its name, until they are typed in.
  codesTyped: boolean
  namesTyped: boolean
}

const METHODS: { value: Method; label: string; hint: string }[] = [
  {
    value: 'full',
    label: t`All costs`,
    hint: t`what is left on the source (its planned costs and charges received, less its credits), split by shares`,
  },
  { value: 'fixed', label: t`Fixed amount`, hint: t`a year amount, split by shares` },
  { value: 'rate', label: t`Rate × quantity`, hint: t`a rate per unit, times each receiver’s quantity` },
]
const METHOD_LABEL: Record<Method, string> = { full: t`All costs`, fixed: t`Fixed amount`, rate: t`Rate × quantity` }

/** The accounts a forwarding proposes: ALOC-<code> charges, ALOC-<code>-CR credits. */
function accountCodes(code: string): { chargeCode: string; creditCode: string } {
  const c = code.trim()
  return c ? { chargeCode: `ALOC-${c}`, creditCode: `ALOC-${c}-CR` } : { chargeCode: '', creditCode: '' }
}

/** The account group most of the round's forwardings use, when one leads and still exists;
 * none on a tie, as with no forwardings (as a capacity line's rate). */
function mostUsedGroup(page: Page): string {
  const counts = new Map<string, number>()
  for (const f of page.forwardings) if (f.group_code) counts.set(f.group_code, (counts.get(f.group_code) ?? 0) + 1)
  const ranked = [...counts].filter(([code]) => page.groups.some((g) => g.code === code)).sort((a, b) => b[1] - a[1])
  return ranked.length > 0 && (ranked.length === 1 || ranked[0][1] > ranked[1][1]) ? ranked[0][0] : ''
}

function newDraft(group = ''): Draft {
  return {
    original: null,
    code: '',
    name: '',
    method: 'full',
    source: '',
    shares: 'percent',
    amount: '',
    rate: '',
    unit: '',
    group,
    chargeCode: '',
    chargeName: '',
    creditCode: '',
    creditName: '',
    receivers: [],
    codesTyped: false,
    namesTyped: false,
  }
}

function draftOf(f: Forwarding): Draft {
  return {
    original: f.code,
    code: f.code,
    name: f.name,
    method: f.method,
    source: f.source_code,
    shares: f.shares ?? 'percent',
    amount: f.amount === null ? '' : format(f.amount),
    rate: formatNumber(f.rate ?? null),
    unit: f.unit ?? '',
    group: f.group_code ?? '',
    chargeCode: f.charge_account.code,
    chargeName: f.charge_account.name,
    creditCode: f.credit_account.code,
    creditName: f.credit_account.name,
    receivers: f.receivers.map((r) => ({ cc: r.cost_center_code, quantity: formatNumber(r.quantity) })),
    codesTyped: true,
    namesTyped: true,
  }
}

function body(d: Draft): ForwardingIn {
  return {
    code: d.code.trim(),
    name: d.name.trim(),
    method: d.method,
    source_code: d.source,
    group_code: d.group,
    charge_account: { code: d.chargeCode.trim(), name: d.chargeName.trim() },
    credit_account: { code: d.creditCode.trim(), name: d.creditName.trim() },
    receivers: d.receivers.map((r) => ({ cost_center_code: r.cc, quantity: number(r.quantity) })),
    shares: d.method === 'rate' ? null : d.shares,
    amount: d.method === 'fixed' ? number(d.amount) : null,
    rate: d.method === 'rate' ? number(d.rate) : null,
    unit: d.method === 'rate' ? d.unit.trim() || null : null,
  }
}

/** A typed number as the API takes it, read by the user's separators (amounts.ts); what isn't a
 * number goes as typed, for the server to refuse. */
function number(raw: string): string {
  return parseNumber(raw) ?? raw.trim()
}

/** Whether a typed quantity is the stored one ("120" and "120.0000" are; a blank is none). */
function same(stored: string, typed: string): boolean {
  return typed.trim() !== '' && Number(stored) === Number(number(typed))
}

/** The first column of what a spreadsheet copied: lines of the plain text, whatever line breaks
 * it uses (LibreOffice, Excel, Google Sheets differ), or the rows of its HTML table. */
function pastedColumn(data: DataTransfer): string[] {
  const text = data.getData('text/plain').replace(/(\r\n|\r|\n)$/, '')
  const lines = text.split(/\r\n|\r|\n/).map((l) => l.split('\t')[0].trim())
  if (lines.length > 1) return lines
  const html = data.getData('text/html')
  if (!html) return lines
  const rows = new DOMParser().parseFromString(html, 'text/html').querySelectorAll('tr')
  return Array.from(rows, (tr) => tr.querySelector('td, th')?.textContent?.trim() ?? '')
}

/** Whether a draft differs from the one it started as; the account fields following the code and
 * name don't count on their own. */
function changed(d: Draft, base: Draft): boolean {
  const key = ({ codesTyped: _c, namesTyped: _n, ...rest }: Draft) => JSON.stringify(rest)
  return key(d) !== key(base)
}

/** Percentages that add up to more than 100. */
function overHundred(d: Draft): boolean {
  return (
    d.method !== 'rate' &&
    d.shares === 'percent' &&
    totalAbove(
      d.receivers.map((r) => r.quantity),
      100,
    )
  )
}

/** For a forwarding of all costs: the cost centers whose own forwardings of all costs lead,
 * step by step, back to its source. Charging one of them would be a circle; the save refuses it. */
function leadsBack(d: Draft, forwardings: Forwarding[]): string[] {
  if (d.method !== 'full' || !d.source) return []
  const full = forwardings.filter((f) => f.method === 'full' && f.code !== d.original)
  const found = new Set<string>()
  const todo = [d.source]
  while (todo.length > 0) {
    const cc = todo.pop() as string
    for (const f of full)
      if (!found.has(f.source_code) && f.receivers.some((r) => r.cost_center_code === cc)) {
        found.add(f.source_code)
        todo.push(f.source_code)
      }
  }
  return [...found]
}

type Lookup = AccountCheck | { error: string } | null

/** What an account code stands for, looked up shortly after it is typed: an existing account
 * (its name and group) or a new one, and why it can't serve, as the save will see it. Null while
 * there is no code or the answer is pending; an answer for an older code is dropped. */
function useAccountCheck(version: string, code: string, forwarding: string | null): Lookup {
  const [found, setFound] = useState<{ code: string; answer: Lookup }>({ code: '', answer: null })
  const typed = code.trim()
  useEffect(() => {
    if (!typed) return
    let current = true
    const timer = setTimeout(() => {
      api.forwardingAccount(version, typed, forwarding).then(
        (answer) => current && setFound({ code: typed, answer }),
        (e: unknown) => current && setFound({ code: typed, answer: { error: errorText(e) } }),
      )
    }, 300)
    return () => {
      current = false
      clearTimeout(timer)
    }
  }, [version, typed, forwarding])
  return typed && found.code === typed ? found.answer : null
}

/** An existing account that may serve: the lookup's answer, else null. */
function existing(c: Lookup): AccountCheck | null {
  return c !== null && 'code' in c && c.name !== null && !c.refused ? c : null
}

/** A forwarding account: its code, its name (the existing account's, read only, or a new one's),
 * and below them what the code stands for. */
function AccountField(p: {
  label: string
  code: string
  name: string
  check: Lookup
  group: string // the group a new account goes into, by name; blank while none is chosen
  onCode: (code: string) => void
  onName: (name: string) => void
}) {
  const found = p.check !== null && 'code' in p.check && p.check.name !== null ? p.check : null
  const hint =
    !p.code.trim() || p.check === null
      ? ''
      : 'error' in p.check
        ? p.check.error
        : p.check.refused
          ? p.check.refused
          : found
            ? [
                found.group_name ? t`Existing account in ${{ group: found.group_name }}` : t`Existing account in no group`,
                found.actuals ? t`has actuals` : '',
              ]
                .filter(Boolean)
                .join(' · ')
            : p.group
              ? t`New account in ${{ group: p.group }}`
              : t`New account: choose its account group`
  const wrong = p.check !== null && ('error' in p.check || !!p.check.refused)
  return (
    <div className="su-field">
      {p.label}
      <span className="fw-account">
        <input
          maxLength={FIELD.code}
          className="su-input fw-acc-code"
          value={p.code}
          onChange={(e) => p.onCode(e.target.value)}
          aria-label={t`${{ label: p.label }}: code`}
        />
        {found ? (
          <input
            maxLength={FIELD.title}
            className="su-input"
            value={found.name ?? ''}
            readOnly
            tabIndex={-1}
            aria-label={t`${{ label: p.label }}: name`}
            title={t`The existing account’s name`}
          />
        ) : (
          <input
            maxLength={FIELD.title}
            className="su-input"
            value={p.name}
            onChange={(e) => p.onName(e.target.value)}
            aria-label={t`${{ label: p.label }}: name`}
            placeholder={t`Name of the new account`}
          />
        )}
      </span>
      <span className={`fw-acc-hint${wrong ? ' fw-over' : ' ink-3'}`}>{hint}</span>
    </div>
  )
}

// Display only: previews before saving. Stored values come from the server (T-12).
function value(raw: string): number {
  const n = Number(number(raw))
  return Number.isFinite(n) ? n : 0
}
function money(n: number): string {
  return detail(n.toFixed(2))
}
function pct(n: number): string {
  return `${shownNumber(n, 2)} %`
}

/** What each receiver gets in the year, as far as the page can tell before saving. */
function previews(d: Draft, sourceCosts: number | null): (number | null)[] {
  const total = d.receivers.reduce((s, r) => s + value(r.quantity), 0)
  return d.receivers.map((r) => {
    const q = value(r.quantity)
    if (d.method === 'rate') return q * value(d.rate)
    const base = d.method === 'fixed' ? value(d.amount) : sourceCosts
    if (base === null) return null
    if (d.shares === 'percent') return (base * q) / 100
    return total > 0 ? (base * q) / total : 0
  })
}

export default function ForwardingPage({ version }: { version: string }) {
  const [page, setPage] = useState<Page | null>(null)
  const [draft, setDraft] = useState<Draft | null>(null)
  const [base, setBase] = useState<Draft | null>(null) // the draft as opened or last saved
  const [note, setNote] = useState<Note | null>(null)
  const [saveError, setSaveError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [confirmDelete, setConfirmDelete] = useState(false)

  const load = useCallback(() => {
    api.forwarding(version).then(setPage, (e: unknown) => setNote({ kind: 'error', text: errorText(e) }))
  }, [version])
  useEffect(load, [load])
  const dirty = draft !== null && base !== null && changed(draft, base)
  useUnsaved(dirty)

  if (!page) return note ? <div className="su-note error">{note.text}</div> : null
  const editable = page.lock_reason === null
  const names = new Map(page.cost_centers.map((c) => [c.code, c.name]))

  function open(d: Draft | null) {
    setDraft(d)
    setBase(d)
    setConfirmDelete(false)
    setNote(null)
    setSaveError(null)
  }

  async function save() {
    if (!draft) return
    setBusy(true)
    try {
      const b = body(draft)
      const next = draft.original === null ? await api.createForwarding(version, b) : await api.changeForwarding(version, draft.original, b)
      setPage(next)
      open(null)
      setNote({
        kind: 'ok',
        text: t`${{ code: b.code }} saved. Every forwarding of ${{ version_name: next.version_name }} was recomputed; the sheets show the result.`,
      })
    } catch (e) {
      setSaveError(errorText(e))
    } finally {
      setBusy(false)
    }
  }

  async function remove() {
    if (!draft?.original) return
    setBusy(true)
    try {
      setPage(await api.deleteForwarding(version, draft.original))
      const deleted = draft.original
      open(null)
      setNote({ kind: 'ok', text: t`${deleted} deleted, with its charges and credits.` })
    } catch (e) {
      setSaveError(errorText(e))
    } finally {
      setBusy(false)
      setConfirmDelete(false)
    }
  }

  return (
    <div className="su fw">
      <PageHeader
        eyebrow={page.version_name}
        title={t`Cost forwarding`}
        actions={
          editable && (
            <button type="button" className="su-btn primary" onClick={() => open(newDraft(mostUsedGroup(page)))}>
              {t`+ New forwarding`}
            </button>
          )
        }
      />

      {page.lock_reason && <div className="su-note warn fw-gap">{t`Read only: ${{ reason: page.lock_reason }}.`}</div>}
      {page.closed_months > 0 && (
        <div className="su-note fw-gap">
          {plural(
            { count: page.closed_months },
            {
              one: 'This forecast’s first month is closed: forwarding writes the open months only.',
              other: 'This forecast’s first # months are closed: forwarding writes the open months only.',
            },
          )}
        </div>
      )}
      {note && <div className={`su-note ${note.kind} fw-gap`}>{note.text}</div>}

      {page.forwardings.length === 0 ? (
        <div className="su-card fw-empty ink-3">{t`No forwardings in this round.`}</div>
      ) : (
        <div className="tbl-card">
          <div className="tbl-scroll">
            <table className="tbl fw-list">
              <thead>
                <tr>
                  <th>{t`Forwarding`}</th>
                  <th>{t`Method`}</th>
                  <th>{t`Source`}</th>
                  <th>{t`Basis`}</th>
                  <th className="right">{t`Receivers`}</th>
                  <th className="right">{t`Passed on`}</th>
                  <th>{t`Accounts`}</th>
                </tr>
              </thead>
              <tbody>
                {page.forwardings.map((f) => (
                  <tr key={f.code} onClick={() => open(draftOf(f))}>
                    <td>
                      <button
                        type="button"
                        className="tbl-open"
                        onClick={(e) => {
                          e.stopPropagation()
                          open(draftOf(f))
                        }}
                      >
                        <span className="code">{f.code}</span>
                        {f.name}
                      </button>
                    </td>
                    <td>{METHOD_LABEL[f.method]}</td>
                    <td>
                      <span className="code">{f.source_code}</span>
                      {f.source_name}
                    </td>
                    <td className="ink-2">
                      {f.method === 'rate'
                        ? t`${{ rate: formatNumber(f.rate) }} per ${{ unit: f.unit || t`unit` }} and year`
                        : f.method === 'fixed'
                          ? f.shares === 'percent'
                            ? t`${{ amount: format(f.amount) }} a year, percentages`
                            : t`${{ amount: format(f.amount) }} a year, portions`
                          : f.shares === 'percent'
                            ? t`percentages`
                            : t`portions`}
                    </td>
                    <td className="num">{f.receivers.length}</td>
                    <td className="num">{display(f.passed_on) || '–'}</td>
                    <td className="ink-3">
                      {f.charge_account.code} / {f.credit_account.code}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {page.sources.length > 0 && (
        <div className="tbl-card fw-gap">
          <div className="fw-card-head fw-sources-head">
            <h3>{t`Sources`}</h3>
            <p className="su-hint">{t`Cost centers that forward costs. Planned costs include charges received.`}</p>
          </div>
          <div className="tbl-scroll">
            <table className="tbl">
              <thead>
                <tr>
                  <th>{t`Source`}</th>
                  <th className="right">{t`Planned costs`}</th>
                  <th className="right" title={t`Revenue and capacity credits`}>
                    {t`Other credits`}
                  </th>
                  <th className="right">{t`Passed on`}</th>
                  <th className="right">{t`Remaining`}</th>
                </tr>
              </thead>
              <tbody>
                {page.sources.map((s) => (
                  <tr key={s.cost_center_code}>
                    <td>
                      <span className="code">{s.cost_center_code}</span>
                      {s.cost_center_name}
                    </td>
                    <td className="num">{display(s.costs) || '–'}</td>
                    <td className="num">{display(s.other_credits) || '–'}</td>
                    <td className="num">{display(s.passed_on) || '–'}</td>
                    <td className={`num${s.remaining && s.remaining.startsWith('-') ? ' fw-over' : ''}`}>{display(s.remaining) || '–'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {draft && (
        <Editor
          page={page}
          draft={draft}
          names={names}
          editable={editable}
          busy={busy}
          dirty={dirty}
          error={saveError}
          confirmDelete={confirmDelete}
          onChange={setDraft}
          onSave={() => void save()}
          onClose={() => open(null)}
          onDelete={() => (confirmDelete ? void remove() : setConfirmDelete(true))}
        />
      )}
    </div>
  )
}

function Editor(p: {
  page: Page
  draft: Draft
  names: Map<string, string>
  editable: boolean
  busy: boolean
  dirty: boolean
  error: string | null
  confirmDelete: boolean
  onChange: (d: Draft) => void
  onSave: () => void
  onClose: () => void
  onDelete: () => void
}) {
  const { page, draft: d, editable } = p
  const set = (change: Partial<Draft>) => p.onChange({ ...d, ...change })
  const ccOptions: Option[] = page.cost_centers.map((c) => ({ value: c.code, label: `${c.code} ${c.name}` }))
  const groupOptions: Option[] = page.groups.map((g) => ({
    value: g.code,
    label: g.name,
    hint: g.code,
    depth: g.depth,
    strong: g.depth === 0,
  }))
  const saved = page.forwardings.find((f) => f.code === d.original)
  const source = page.sources.find((s) => s.cost_center_code === d.source)
  const sourceCosts = source?.costs ? Number(source.costs) : null
  const preview = previews(d, sourceCosts)
  const [picking, setPicking] = useState(false)
  const cells = useRef<(HTMLInputElement | null)[]>([])
  const pastedInto = useRef<number | null>(null) // a cell the browser is pasting into
  const listed = new Set(d.receivers.map((r) => r.cc))
  // Not allowed as receivers: the source itself, and for all costs, the cost centers that pass
  // theirs on back to the source (a circle, ADR 0018).
  const excluded = new Set([d.source, ...leadsBack(d, page.forwardings)])
  const total = d.receivers.reduce((s, r) => s + value(r.quantity), 0)
  const quantityLabel =
    d.method === 'rate' ? (d.unit ? t`Quantity (${{ unit: d.unit }})` : t`Quantity`) : d.shares === 'percent' ? t`Share %` : t`Portion`
  const over = overHundred(d)
  const chargeCheck = useAccountCheck(page.version_code, d.chargeCode, d.original)
  const creditCheck = useAccountCheck(page.version_code, d.creditCode, d.original)
  // Existing accounts keep their place: the group is asked for while a new account needs one.
  const groupNeeded = !(existing(chargeCheck) && existing(creditCheck))
  const groupName = page.groups.find((g) => g.code === d.group)?.name ?? ''
  const refused = [chargeCheck, creditCheck].map((c) => (c && 'code' in c ? c.refused : null)).find((r) => r) ?? null
  const passedTotal = preview.every((v) => v === null) ? null : preview.reduce<number>((s, v) => s + (v ?? 0), 0)
  // Unchanged since saving: the stored figures, exact; otherwise an estimate.
  const unchanged =
    saved !== undefined &&
    saved.method === d.method &&
    saved.receivers.length === d.receivers.length &&
    d.receivers.every((r) => saved.receivers.some((s) => s.cost_center_code === r.cc && same(s.quantity, r.quantity)))

  function rename(name: string) {
    set(d.namesTyped ? { name } : { name, chargeName: name, creditName: name })
  }
  function recode(code: string) {
    set(d.codesTyped ? { code } : { code, ...accountCodes(code) })
  }
  function receiver(i: number, change: Partial<Receiver>) {
    set({ receivers: d.receivers.map((r, j) => (j === i ? { ...r, ...change } : r)) })
  }
  function focusCell(i: number) {
    const cell = cells.current[Math.max(0, Math.min(i, d.receivers.length - 1))]
    cell?.focus()
    cell?.select()
  }
  // Enter and the arrow keys move between cells, as in a spreadsheet.
  function keyDown(i: number, e: KeyboardEvent<HTMLInputElement>) {
    const step = e.key === 'ArrowDown' || (e.key === 'Enter' && !e.shiftKey) ? 1 : e.key === 'ArrowUp' || e.key === 'Enter' ? -1 : 0
    if (step === 0) return
    e.preventDefault()
    focusCell(i + step)
  }
  // A column pasted from a spreadsheet fills down from this cell; the first column of each line.
  function paste(i: number, e: ClipboardEvent<HTMLInputElement>) {
    const values = pastedColumn(e.clipboardData)
    if (values.length < 2) {
      // The clipboard didn't show its lines (Firefox, depending on the source): let the browser
      // paste, and split what lands in the cell (Firefox turns line breaks into spaces).
      pastedInto.current = i
      return
    }
    e.preventDefault()
    fillDown(i, values)
  }
  function fillDown(i: number, values: string[]) {
    set({
      receivers: d.receivers.map((r, j) => (j >= i && j - i < values.length ? { ...r, quantity: values[j - i] } : r)),
    })
    focusCell(i + values.length - 1)
  }
  function typed(i: number, text: string, inputType: string | undefined) {
    // A paste the handler above let through: the browser says so, or the handler noted it.
    const pasted = inputType === 'insertFromPaste' || pastedInto.current === i
    pastedInto.current = null
    const values = text.trim().split(/\s+/)
    // One number grouped by spaces (1 234,56) is one value, not two lines.
    const grouped = /^[-(]?\d{1,3}( \d{3})+([.,]\d+)?\)?$/.test(text.trim().replace(/\s+/g, ' '))
    if (pasted && values.length > 1 && !grouped) fillDown(i, values)
    else receiver(i, { quantity: text })
  }
  function addReceivers(codes: string[]) {
    set({ receivers: [...d.receivers, ...codes.map((cc) => ({ cc, quantity: '' }))] })
    setPicking(false)
    setTimeout(() => focusCell(d.receivers.length), 0)
  }

  // ×, Cancel, Escape and the backdrop all close the same way: at once, or after asking.
  const { request: dismiss, keyDown: dialogKeyDown, guard, dialogRef, focus: focusDialog } = useCloseGuard(editable && p.dirty, p.onClose)

  return (
    <>
      <div className="il-backdrop" role="presentation" onMouseDown={(e) => e.target === e.currentTarget && dismiss()}>
        <div
          className="il-dialog fw-dialog"
          role="dialog"
          aria-modal="true"
          aria-labelledby="fw-edit-title"
          ref={dialogRef}
          tabIndex={-1}
          onKeyDown={dialogKeyDown}
        >
          <header className="il-head">
            <div>
              <div className="su-eyebrow">{d.original === null ? t`New forwarding` : t`Forwarding`}</div>
              <h3 id="fw-edit-title">
                {d.original !== null && <span className="pl-code">{d.original}</span>}{' '}
                {saved?.name ?? (d.name.trim() || t`Untitled forwarding`)}
              </h3>
              <div className="ink-3 il-sub">{page.version_name}</div>
            </div>
            <button type="button" className="su-icon" aria-label={t`Close`} title={t`Close (Esc)`} onClick={dismiss}>
              ×
            </button>
          </header>
          {p.error && <div className="su-note error">{p.error}</div>}
          <div className="il-body">
            <fieldset disabled={!editable || p.busy} className="fw-fields">
              <div className="fw-grid">
                <label className="su-field fw-code">
                  {t`Code`}
                  <input
                    maxLength={FIELD.code}
                    className="su-input"
                    value={d.code}
                    onChange={(e) => recode(e.target.value)}
                    placeholder={t({ message: 'TOOLS', comment: 'example of a short code, in capitals' })}
                  />
                </label>
                <label className="su-field fw-name">
                  {t`Name`}
                  <input
                    maxLength={FIELD.title}
                    className="su-input"
                    value={d.name}
                    onChange={(e) => rename(e.target.value)}
                    placeholder={t`Tooling`}
                  />
                </label>
                <div className="su-field fw-source">
                  {t`Source cost center`}
                  <Select
                    value={d.source}
                    label={t`Source cost center`}
                    placeholder={t`Choose the cost center that passes costs on`}
                    options={ccOptions}
                    searchable
                    disabled={!editable}
                    onChange={(v) => set({ source: v, receivers: d.receivers.filter((r) => r.cc !== v) })}
                  />
                </div>
              </div>

              <div className="su-field fw-gap">
                {t`Method`}
                <div className="seg fw-methods" role="group" aria-label={t`Method`}>
                  {METHODS.map((m) => (
                    <button
                      key={m.value}
                      type="button"
                      aria-pressed={d.method === m.value}
                      title={m.hint}
                      onClick={() => set({ method: m.value })}
                    >
                      {m.label}
                    </button>
                  ))}
                </div>
              </div>

              <div className="fw-grid fw-gap">
                {d.method !== 'rate' && (
                  <div className="su-field">
                    {t`Shares as`}
                    <div className="seg" role="group" aria-label={t`Shares as`}>
                      {(['percent', 'portion'] as const).map((s) => (
                        <button key={s} type="button" aria-pressed={d.shares === s} onClick={() => set({ shares: s })}>
                          {s === 'percent' ? t`Percentages` : t`Portions`}
                        </button>
                      ))}
                    </div>
                  </div>
                )}
                {d.method === 'fixed' && (
                  <label className="su-field">
                    {t`Amount a year`}
                    <input
                      maxLength={LIMIT.number}
                      className="su-input fw-num"
                      inputMode="decimal"
                      value={d.amount}
                      onChange={(e) => set({ amount: e.target.value })}
                      placeholder="120,000"
                    />
                  </label>
                )}
                {d.method === 'rate' && (
                  <>
                    <label className="su-field">
                      {t`Rate per unit and year`}
                      <input
                        maxLength={LIMIT.number}
                        className="su-input fw-num"
                        inputMode="decimal"
                        value={d.rate}
                        onChange={(e) => set({ rate: e.target.value })}
                        placeholder="1,200"
                      />
                    </label>
                    <label className="su-field">
                      {t`Unit`}
                      <input
                        maxLength={FIELD.unit}
                        className="su-input fw-unit"
                        value={d.unit}
                        onChange={(e) => set({ unit: e.target.value })}
                        placeholder={t`m³, PC, licence`}
                      />
                    </label>
                  </>
                )}
              </div>

              <div className="fw-accounts fw-gap">
                <AccountField
                  label={t`Charge account (receivers)`}
                  code={d.chargeCode}
                  name={d.chargeName}
                  check={chargeCheck}
                  group={groupName}
                  onCode={(chargeCode) => set({ chargeCode, codesTyped: true })}
                  onName={(chargeName) => set({ chargeName, namesTyped: true })}
                />
                <AccountField
                  label={t`Credit account (source)`}
                  code={d.creditCode}
                  name={d.creditName}
                  check={creditCheck}
                  group={groupName}
                  onCode={(creditCode) => set({ creditCode, codesTyped: true })}
                  onName={(creditName) => set({ creditName, namesTyped: true })}
                />
                {groupNeeded && (
                  <div
                    className="su-field fw-group"
                    title={t`Put the ERP’s actual forwarding account in the same group and mark it not planned in Setup.`}
                  >
                    {t`Account group`}
                    <Select
                      value={d.group}
                      label={t`Account group`}
                      placeholder={t`Where new accounts go`}
                      options={groupOptions}
                      searchable
                      disabled={!editable}
                      onChange={(v) => set({ group: v })}
                    />
                  </div>
                )}
              </div>

              <div className="tbl-card fw-receivers">
                <table className="tbl">
                  <thead>
                    <tr>
                      <th>{t`Receiver`}</th>
                      <th className="right">{quantityLabel}</th>
                      {d.method !== 'rate' && <th className="right">{t`Of the total`}</th>}
                      <th className="right" title={t`Before saving: an estimate. After saving: as stored in the round.`}>
                        {t`Year`}
                      </th>
                      <th>{t`Status`}</th>
                      <th aria-label={t`Remove`} />
                    </tr>
                  </thead>
                  <tbody>
                    {d.receivers.map((r, i) => {
                      const stored = saved?.receivers.find((s) => s.cost_center_code === r.cc)
                      const unchanged = stored !== undefined && same(stored.quantity, r.quantity)
                      const share =
                        d.method === 'rate'
                          ? null
                          : d.shares === 'percent'
                            ? value(r.quantity)
                            : total
                              ? (value(r.quantity) * 100) / total
                              : 0
                      return (
                        <tr key={r.cc}>
                          <td>
                            <span className="code">{r.cc}</span>
                            {p.names.get(r.cc) ?? ''}
                          </td>
                          <td className="num">
                            <input
                              maxLength={LIMIT.number}
                              className="su-input fw-num"
                              inputMode="decimal"
                              value={r.quantity}
                              aria-label={t`${quantityLabel} of ${{ cost_center: r.cc }}`}
                              ref={(el) => {
                                cells.current[i] = el
                              }}
                              onFocus={(e) => e.target.select()}
                              onKeyDown={(e) => keyDown(i, e)}
                              onPaste={(e) => paste(i, e)}
                              onChange={(e) => typed(i, e.target.value, (e.nativeEvent as InputEvent).inputType)}
                            />
                          </td>
                          {share !== null && <td className="num ink-2">{pct(share)}</td>}
                          <td className="num">
                            {unchanged && stored.year !== null && saved?.method === d.method
                              ? detail(stored.year)
                              : preview[i] === null
                                ? '–'
                                : `≈ ${money(preview[i] ?? 0)}`}
                          </td>
                          <td>{stored && <span className={`su-pill ${stored.status}`}>{stored.status.replace('_', ' ')}</span>}</td>
                          <td className="right">
                            <button
                              type="button"
                              className="su-icon"
                              aria-label={t`Remove ${{ cc: r.cc }}`}
                              onClick={() => set({ receivers: d.receivers.filter((_, j) => j !== i) })}
                            >
                              ✕
                            </button>
                          </td>
                        </tr>
                      )
                    })}
                    <tr className="fw-add">
                      <td colSpan={d.method === 'rate' ? 5 : 6}>
                        {picking ? (
                          <TreePicker
                            nodes={page.cost_center_tree}
                            taken={listed}
                            excluded={excluded}
                            label={t`Choose receiving cost centers`}
                            onAdd={addReceivers}
                            onClose={() => {
                              setPicking(false)
                              focusDialog() // the next Escape closes the dialog
                            }}
                          />
                        ) : (
                          <button type="button" className="su-btn sm fw-add-btn" disabled={!editable} onClick={() => setPicking(true)}>
                            <span className="pl-plus">+</span> {t`Add receivers`}
                          </button>
                        )}
                      </td>
                    </tr>
                  </tbody>
                  {d.receivers.length > 0 && (
                    <tfoot>
                      <tr>
                        <td>{t`Total`}</td>
                        <td className={`num${over ? ' fw-over' : ''}`}>
                          {d.method === 'rate'
                            ? `${shownNumber(total, 4)} ${d.unit}`
                            : d.shares === 'percent'
                              ? pct(total)
                              : shownNumber(total, 4)}
                        </td>
                        {d.method !== 'rate' && (
                          <td className="num ink-2">
                            {d.shares === 'percent'
                              ? total < 100
                                ? t({
                                    message: `${{ percent: pct(100 - total) }} stays`,
                                    comment: 'the share of the costs that stays on the source',
                                  })
                                : ''
                              : pct(total ? 100 : 0)}
                          </td>
                        )}
                        <td className="num">
                          {unchanged ? detail(saved.passed_on) || '–' : passedTotal === null ? '–' : `≈ ${money(passedTotal)}`}
                        </td>
                        <td colSpan={2} />
                      </tr>
                    </tfoot>
                  )}
                </table>
              </div>
            </fieldset>
          </div>
          <footer className="il-foot">
            {editable && d.original !== null && (
              <button type="button" className="su-btn danger" disabled={p.busy} onClick={p.onDelete}>
                {p.confirmDelete ? t`Delete ${{ original: d.original }} and its values?` : t`Delete`}
              </button>
            )}
            <span className={`su-hint${over || refused ? ' fw-over' : ''}`}>
              {over
                ? t`Percentages add up to more than 100.`
                : refused
                  ? `${refused}.`
                  : editable
                    ? t`Saving recomputes every forwarding of the round.`
                    : ''}
            </span>
            <button type="button" className="su-btn ghost" onClick={dismiss}>
              {editable && p.dirty ? t`Cancel` : t`Close`}
            </button>
            {editable && (
              <button type="button" className="su-btn primary" disabled={p.busy || over || !!refused || !p.dirty} onClick={p.onSave}>
                {p.busy ? t`Saving…` : t`Save and recompute`}
              </button>
            )}
          </footer>
        </div>
      </div>
      {guard}
    </>
  )
}
