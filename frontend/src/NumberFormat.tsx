import { t } from '@lingui/core/macro'
import { useEffect, useRef, useState } from 'react'
import { leave } from './unsaved'
import { api, type Me, errorText } from './api'
import { example, SEPARATORS, type NumberFormat, type Scale, type Separators } from './amounts'
import { useScale } from './numberContext'
import Select from './Select'

// The number format (E-13): separators, cents, scale and units. The admin sets the installation's on the
// settings page; each user may choose their own from the top bar.

const SCALES: { value: Scale; label: string; hint: string }[] = [
  { value: 'full', label: '1', hint: t`Full amounts` },
  { value: 'k', label: 'k', hint: t`In thousands, three significant digits: 10.5k, 123k` },
  { value: 'M', label: 'M', hint: t`In millions, three significant digits: 1.23M` },
]

const SEPARATOR_OPTIONS = (Object.keys(SEPARATORS) as Separators[]).map((s) => ({
  value: s,
  label: SEPARATORS[s].example,
}))

/** The sheets' and overviews' scale toggle: changes the user's own scale. */
export function SheetScale() {
  const { scale, setScale } = useScale()
  return <ScaleToggle value={scale} onChange={setScale} />
}

/** A segmented choice of scale. */
export function ScaleToggle({ value, onChange }: { value: Scale; onChange: (s: Scale) => void }) {
  return (
    <div className="seg nf-scale" role="group" aria-label={t`Scale`}>
      {SCALES.map((s) => (
        <button key={s.value} type="button" aria-pressed={value === s.value} title={s.hint} onClick={() => onChange(s.value)}>
          {s.label}
        </button>
      ))}
    </div>
  )
}

function OnOff({ label, value, onChange }: { label: string; value: boolean; onChange: (on: boolean) => void }) {
  return (
    <div className="seg" role="group" aria-label={label}>
      {[true, false].map((on) => (
        <button key={String(on)} type="button" aria-pressed={value === on} onClick={() => onChange(on)}>
          {on ? t`Shown` : t`Hidden`}
        </button>
      ))}
    </div>
  )
}

/** Separators, cents, scale and units. */
export function NumberFormatFields({ value, onChange }: { value: NumberFormat; onChange: (f: NumberFormat) => void }) {
  return (
    <div className="nf-fields">
      <div className="nf-field">
        <span>{t`Separators`}</span>
        <Select
          label={t`Separators`}
          value={value.separators}
          options={SEPARATOR_OPTIONS}
          onChange={(separators) => onChange({ ...value, separators })}
        />
      </div>
      <div className="nf-field">
        <span>{t`Cents`}</span>
        <OnOff label={t`Cents`} value={value.decimals} onChange={(decimals) => onChange({ ...value, decimals })} />
      </div>
      <div className="nf-field">
        <span>{t`Scale`}</span>
        <ScaleToggle value={value.scale} onChange={(scale) => onChange({ ...value, scale })} />
      </div>
      <div className="nf-field" title={t`The k or M after amounts in thousands or millions`}>
        <span>{t`Units`}</span>
        <OnOff label={t`Units`} value={value.units} onChange={(units) => onChange({ ...value, units })} />
      </div>
    </div>
  )
}

/** The top bar's number format: the user's own choices over the installation's. */
export function NumberFormatMenu({ me, onMe }: { me: Me; onMe: (me: Me) => void }) {
  const [open, setOpen] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const box = useRef<HTMLDivElement>(null)

  useEffect(() => {
    if (!open) return
    const away = (e: MouseEvent) => {
      if (!box.current?.contains(e.target as Node) && !(e.target as Element).closest?.('.sel-pop')) setOpen(false)
    }
    const escape = (e: KeyboardEvent) => e.key === 'Escape' && setOpen(false)
    document.addEventListener('mousedown', away)
    document.addEventListener('keydown', escape)
    return () => {
      document.removeEventListener('mousedown', away)
      document.removeEventListener('keydown', escape)
    }
  }, [open])

  const own = me.number_own
  const custom = own.separators != null || own.decimals != null || own.scale != null || own.units != null

  /** Only what was changed becomes the user's own; the rest keeps following the default. */
  function save(next: NumberFormat | null) {
    // The pages are drawn anew in the new format, which drops their drafts.
    leave(() => send(next))
  }

  function send(next: NumberFormat | null) {
    const shown = me.number_format
    const body = next
      ? {
          separators: next.separators !== shown.separators ? next.separators : own.separators,
          decimals: next.decimals !== shown.decimals ? next.decimals : own.decimals,
          scale: next.scale !== shown.scale ? next.scale : own.scale,
          units: next.units !== shown.units ? next.units : own.units,
        }
      : { separators: null, decimals: null, scale: null, units: null }
    api.setOwnNumberFormat(body).then(
      (m) => {
        setError(null)
        onMe(m)
      },
      (e: unknown) => setError(errorText(e)),
    )
  }

  return (
    <div className="nf-menu" ref={box}>
      <button type="button" className="nf-trigger" aria-expanded={open} title={t`Number format`} onClick={() => setOpen((o) => !o)}>
        {SEPARATORS[me.number_format.separators].example}
      </button>
      {open && (
        <div className="nf-pop" role="dialog" aria-label={t`Number format`}>
          <h4>{t`Number format`}</h4>
          <p className="su-hint">
            {custom ? t`Your own choice.` : t`The installation’s default.`} {t`Display only.`}
          </p>
          <NumberFormatFields value={me.number_format} onChange={save} />
          <p className="nf-example">{example(me.number_format)}</p>
          {error && <div className="su-note error">{error}</div>}
          {custom && (
            <button type="button" className="su-btn" onClick={() => save(null)}>
              {t`Use the default`}
            </button>
          )}
        </div>
      )}
    </div>
  )
}
