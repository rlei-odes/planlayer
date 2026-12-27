import { t } from '@lingui/core/macro'
import { useState } from 'react'
import { errorText } from './api'
import { formatNumber, number, parseNumber } from './amounts'
import { Bars } from './PlannerPreview'
import Select from './Select'
import type { Profile } from './setupTypes'
import { type ProfilePreset, setupApi } from './setupShared'
import { FIELD, LIMIT } from './limits'
import { LOCALE } from './locale'

// Seasonality profiles on the setup page (E-03): add, edit, delete, start from working days.

const MONTH = new Intl.DateTimeFormat(LOCALE, { month: 'short', timeZone: 'UTC' })

const PRESETS: { preset: ProfilePreset; label: string }[] = [
  { preset: 'working_days', label: t`Working days` },
  { preset: 'calendar_days', label: t`Calendar days` },
]

/** A name the presets give, "Working days 2027", in this language or in English. */
const isPresetName = (name: string) =>
  // not translated: names given in English
  [...PRESETS.map((p) => p.label), 'Working days', 'Calendar days'].some(
    (label) => /^ \d{4}$/.test(name.slice(label.length)) && name.startsWith(label),
  )

export function Profiles({
  profiles,
  periods,
  fiscalYear,
  onChanged,
}: {
  profiles: Profile[]
  periods: string[]
  fiscalYear: number
  onChanged: () => void
}) {
  // null: closed; '': a new profile; otherwise the code of the profile being edited.
  const [editing, setEditing] = useState<string | null>(null)
  const [name, setName] = useState('')
  const [enteredAs, setEnteredAs] = useState<'percent' | 'relative'>('relative')
  const [values, setValues] = useState<string[]>(Array(12).fill('1'))
  const [presetYear, setPresetYear] = useState('')
  const [deleting, setDeleting] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const months = periods.length === 12 ? periods.map((d) => MONTH.format(new Date(d))) : []
  // Typed in the user's number format (2,5 or 2.5): blank is 0, NaN where a value doesn't read.
  const numbers = values.map((v) => {
    const n = parseNumber(v)
    return n === null ? 0 : n === undefined ? NaN : Number(n)
  })
  const total = numbers.reduce((a, b) => a + (Number.isFinite(b) ? b : 0), 0)
  const valid =
    name.trim() !== '' &&
    numbers.every((n) => Number.isFinite(n) && n >= 0) &&
    total > 0 &&
    (enteredAs === 'relative' || Math.abs(total - 100) < 1e-9)
  const year = Number(presetYear)
  const yearValid = Number.isInteger(year) && year >= 1900 && year <= 2200

  function open(p: Profile | null) {
    setEditing(p?.code ?? '')
    setName(p?.name ?? '')
    setEnteredAs(p?.entered_as ?? 'relative')
    setValues(p ? p.values.map((v) => formatNumber(String(v))) : Array(12).fill('1'))
    setPresetYear(String(fiscalYear))
    setDeleting(null)
    setError(null)
  }

  async function fill(preset: ProfilePreset, label: string) {
    try {
      const days = await setupApi.preset(preset, year)
      setValues(days.map(String))
      setEnteredAs('relative')
      if (name.trim() === '' || isPresetName(name.trim())) setName(`${label} ${year}`)
      setError(null)
    } catch (e) {
      setError(errorText(e))
    }
  }

  async function save() {
    const trimmed = name.trim()
    const body = { name: trimmed, entered_as: enteredAs, values: values.map((v) => parseNumber(v) ?? v) }
    try {
      if (editing) await setupApi.updateProfile({ ...body, code: editing })
      else await setupApi.addProfile({ ...body, code: profileCode(trimmed) })
      setEditing(null)
      setError(null)
      onChanged()
    } catch (e) {
      setError(errorText(e))
    }
  }

  async function remove(code: string) {
    try {
      await setupApi.deleteProfile(code)
      setDeleting(null)
      if (editing === code) setEditing(null)
      setError(null)
      onChanged()
    } catch (e) {
      setDeleting(null)
      setError(errorText(e))
    }
  }

  return (
    <section className="su-card">
      <h3>{t`Seasonality profiles`}</h3>
      <p className="su-hint">{t`Shared by all rounds. Percentages (summing to 100) or relative numbers.`}</p>
      <div className="su-body">
        <div className="su-profiles">
          {profiles.map((p) => (
            <div className={`su-profile${editing === p.code ? ' editing' : ''}`} key={p.code}>
              <Bars values={p.values.map(Number)} height={22} />
              <div className="meta">
                <strong>{p.name}</strong>
                <span>{p.entered_as === 'percent' ? 'percentages' : t`relative numbers`}</span>
              </div>
              {deleting === p.code ? (
                <span className="su-actions su-confirm">
                  {t`Delete?`}
                  <button type="button" className="su-btn danger" onClick={() => void remove(p.code)}>
                    {t`Delete`}
                  </button>
                  <button type="button" className="su-btn ghost" onClick={() => setDeleting(null)}>
                    {t`Keep`}
                  </button>
                </span>
              ) : (
                <span className="su-actions">
                  <button type="button" className="su-btn ghost" aria-label={t`Edit ${{ name: p.name }}`} onClick={() => open(p)}>
                    {t`Edit`}
                  </button>
                  <button
                    type="button"
                    className="su-btn ghost"
                    aria-label={t`Delete ${{ name: p.name }}`}
                    onClick={() => {
                      setDeleting(p.code)
                      setError(null)
                    }}
                  >
                    {t`Delete`}
                  </button>
                </span>
              )}
            </div>
          ))}
          {profiles.length === 0 && <div className="su-empty">{t`No profiles yet.`}</div>}
        </div>
        {editing === null ? (
          <button type="button" className="su-btn" style={{ marginTop: 10 }} onClick={() => open(null)}>
            {t`New profile`}
          </button>
        ) : (
          <div className="su-profile-form">
            <div className="su-row">
              <label className="su-field" style={{ flex: 1 }}>
                {t`Name`}
                <input
                  maxLength={FIELD.title}
                  className="su-input"
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  placeholder={t`e.g. Retail with Q4 peak`}
                />
              </label>
              <div className="su-field su-w-select">
                {t`Entered as`}
                <Select
                  label={t`Entered as`}
                  value={enteredAs}
                  options={[
                    { value: 'relative', label: t`relative numbers` },
                    { value: 'percent', label: t`percentages` },
                  ]}
                  onChange={setEnteredAs}
                />
              </div>
            </div>
            <div className="su-field su-presets">
              <label className="su-row">
                {t`Fill with the days of fiscal year`}
                <input
                  maxLength={4}
                  className="su-input su-year"
                  inputMode="numeric"
                  aria-label={t`Fiscal year`}
                  value={presetYear}
                  onChange={(e) => setPresetYear(e.target.value.trim())}
                />
              </label>
              <span className="su-row">
                {PRESETS.map(({ preset, label }) => (
                  <button key={preset} type="button" className="su-btn" disabled={!yearValid} onClick={() => void fill(preset, label)}>
                    {label}
                  </button>
                ))}
              </span>
              <span className="su-presets-hint">{t`Working days leave out weekends; deduct holidays and shutdowns by hand.`}</span>
            </div>
            <div className="su-months">
              {values.map((v, i) => (
                <label key={i}>
                  {months[i] ?? `M${i + 1}`}
                  <input
                    maxLength={LIMIT.number}
                    inputMode="decimal"
                    aria-label={t`Value of ${{ month: months[i] ?? `M${i + 1}` }}`}
                    value={v}
                    onChange={(e) => setValues(values.map((w, j) => (j === i ? e.target.value : w)))}
                  />
                </label>
              ))}
            </div>
            <div className="su-row" style={{ justifyContent: 'space-between' }}>
              <span className="su-row">
                <Bars values={numbers.map((n) => (Number.isFinite(n) && n > 0 ? n : 0))} height={22} />
                <span className={`su-sum ${enteredAs === 'percent' ? (Math.abs(total - 100) < 1e-9 ? 'good' : 'bad') : ''}`}>
                  {enteredAs === 'percent'
                    ? t`sum ${{ total: Number.isFinite(total) ? number(total, 4) : '–' }} of 100`
                    : t`sum ${{ total: Number.isFinite(total) ? number(total, 4) : '–' }}`}
                </span>
              </span>
              <span className="su-row">
                <button type="button" className="su-btn ghost" onClick={() => setEditing(null)}>
                  {t`Cancel`}
                </button>
                <button type="button" className="su-btn primary" disabled={!valid} onClick={() => void save()}>
                  {editing ? t`Save profile` : t`Create profile`}
                </button>
              </span>
            </div>
            {editing && (
              <p className="su-hint" style={{ margin: '8px 0 0' }}>
                {t`Applies to year totals entered from now on. Planned months keep their values.`}
              </p>
            )}
          </div>
        )}
        {error && (
          <div className="su-note error" style={{ marginTop: 8 }}>
            {error}
          </div>
        )}
      </div>
    </section>
  )
}

function profileCode(name: string): string {
  return name
    .toUpperCase()
    .replace(/[^A-Z0-9]+/g, '_')
    .replace(/^_|_$/g, '')
    .slice(0, 20)
}
