import { t } from '@lingui/core/macro'
import { useEffect, useState } from 'react'
import { api, type CapexType, errorText } from './api'
import { FIELD } from './limits'
import { useUnsaved } from './unsaved'

// The installation's investment types (ADR 0028), set by controllers: the balance sheet account
// an investment is capitalised on and its default useful life for depreciation. A type that
// investments use stays; inactive, no new investment takes it.

export default function CapexTypes({ onSaved }: { onSaved: () => void }) {
  const [saved, setSaved] = useState<CapexType[] | null>(null)
  const [draft, setDraft] = useState<CapexType[]>([])
  const [note, setNote] = useState<{ kind: 'ok' | 'error'; text: string } | null>(null)
  const [saving, setSaving] = useState(false)

  useEffect(() => {
    api.capexTypes().then(
      (types) => {
        setSaved(types)
        setDraft(types)
      },
      (e: unknown) => setNote({ kind: 'error', text: errorText(e) }),
    )
  }, [])

  // Nothing to lose before the types are read (or when they couldn't be).
  const dirty = saved !== null && JSON.stringify(saved) !== JSON.stringify(draft)
  useUnsaved(dirty)
  const change = (i: number, patch: Partial<CapexType>) => setDraft(draft.map((x, j) => (j === i ? { ...x, ...patch } : x)))

  async function save() {
    setSaving(true)
    try {
      const types = await api.saveCapexTypes(draft)
      setSaved(types)
      setDraft(types)
      setNote({ kind: 'ok', text: t`Investment types saved.` })
      onSaved()
    } catch (e) {
      setNote({ kind: 'error', text: errorText(e) })
    } finally {
      setSaving(false)
    }
  }

  if (saved === null) return note ? <div className={`su-note ${note.kind}`}>{note.text}</div> : null
  return (
    <section className="su-card">
      <div className="cx-card-head">
        <h3>{t`Investment types`}</h3>
      </div>
      <p className="su-hint">{t`For all rounds. Asset account and useful life are the defaults for depreciation.`}</p>
      {note && <div className={`su-note ${note.kind}`}>{note.text}</div>}
      <div className="tbl-scroll">
        <table className="tbl cx-types">
          <thead>
            <tr>
              <th>{t`Code`}</th>
              <th>{t`Name`}</th>
              <th>{t`Asset account`}</th>
              <th className="num">{t`Useful life (years)`}</th>
              <th>{t`Active`}</th>
              <th />
            </tr>
          </thead>
          <tbody>
            {draft.map((x, i) => (
              <tr key={i}>
                <td>
                  <input
                    maxLength={20}
                    className="su-input cx-code"
                    value={x.code}
                    aria-label={t`Code`}
                    disabled={!!x.used && saved.some((s) => s.code === x.code)}
                    onChange={(e) => change(i, { code: e.target.value })}
                  />
                </td>
                <td>
                  <input
                    maxLength={FIELD.title}
                    className="su-input"
                    value={x.name}
                    aria-label={t`Name`}
                    onChange={(e) => change(i, { name: e.target.value })}
                  />
                </td>
                <td>
                  <input
                    maxLength={FIELD.code}
                    className="su-input cx-code"
                    value={x.asset_account ?? ''}
                    aria-label={t`Asset account`}
                    onChange={(e) => change(i, { asset_account: e.target.value || null })}
                  />
                </td>
                <td className="num">
                  <input
                    maxLength={3}
                    className="su-input num cx-life"
                    inputMode="numeric"
                    value={x.useful_life ?? ''}
                    aria-label={t`Useful life in years`}
                    onChange={(e) => change(i, { useful_life: e.target.value === '' ? null : Number(e.target.value.replace(/\D/g, '')) })}
                  />
                </td>
                <td>
                  <input
                    type="checkbox"
                    checked={x.active ?? true}
                    aria-label={t`Active`}
                    onChange={(e) => change(i, { active: e.target.checked })}
                  />
                </td>
                <td>
                  {x.used ? (
                    <span className="su-pill neutral" title={t`Investments have this type`}>
                      {t`In use`}
                    </span>
                  ) : (
                    <button type="button" className="nt-link" onClick={() => setDraft(draft.filter((_, j) => j !== i))}>
                      {t`Remove`}
                    </button>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="su-row cx-types-foot">
        <button
          type="button"
          className="su-btn"
          onClick={() => setDraft([...draft, { code: '', name: '', asset_account: null, useful_life: null, active: true }])}
        >
          {t`+ Type`}
        </button>
        <span className="cp-grow" />
        {dirty && (
          <button type="button" className="su-btn ghost" onClick={() => setDraft(saved)}>
            {t`Discard`}
          </button>
        )}
        <button type="button" className="su-btn primary" disabled={!dirty || saving} onClick={() => void save()}>
          {saving ? t`Saving…` : t`Save types`}
        </button>
      </div>
    </section>
  )
}
