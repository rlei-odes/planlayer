import { t } from '@lingui/core/macro'
import { useEffect, useState } from 'react'
import { api, errorText, type Me } from './api'
import { follow, LANGUAGES } from './i18n'
import SaveBar from './SaveBar'
import Select from './Select'
import { leave } from './unsaved'

// The interface language (ADR 0045): the admin sets the installation's on the settings page, each
// user may choose their own in the top bar. Both show only with a second language to choose.

const DEFAULT = 'default'
const nameOf = (code: string) => LANGUAGES.find((l) => l.code === code)?.name ?? code

/** The top bar's language: the user's own choice, or the installation's. */
export function LanguageMenu({ me, onMe, onError }: { me: Me; onMe: (me: Me) => void; onError: (text: string) => void }) {
  if (LANGUAGES.length < 2) return null
  const save = (code: string) =>
    // The page loads anew in the new language, which drops its drafts.
    leave(() =>
      api.setOwnLanguage(code || null).then(
        (m) => {
          if (!follow(m.language)) onMe(m)
        },
        (e: unknown) => onError(errorText(e)),
      ),
    )
  return (
    <Select
      className="lang-sel"
      label={t`Language`}
      value={me.language_own ?? DEFAULT}
      display={me.language.slice(0, 2).toUpperCase()}
      options={[
        { value: DEFAULT, label: t`Default`, hint: nameOf(me.language_default) },
        ...LANGUAGES.map((l) => ({ value: l.code, label: l.name })),
      ]}
      onChange={(code) => save(code === DEFAULT ? '' : code)}
      menuWidth={220}
    />
  )
}

/** The installation's language, for every user without a choice of their own. */
export function LanguageDefault({ onDirty }: { onDirty: (dirty: boolean) => void }) {
  const [saved, setSaved] = useState<string | null>(null)
  const [draft, setDraft] = useState<string | null>(null)
  const [note, setNote] = useState<{ kind: 'ok' | 'error'; text: string } | null>(null)
  const [saving, setSaving] = useState(false)
  const [saveError, setSaveError] = useState<string | null>(null)
  const changed = saved !== draft
  useEffect(() => onDirty(changed), [changed, onDirty])

  useEffect(() => {
    api.me().then(
      (m) => {
        setSaved(m.language_default)
        setDraft(m.language_default)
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
      const next = await api.setDefaultLanguage(draft)
      setSaved(next.language)
      setDraft(next.language)
      setNote({ kind: 'ok', text: t`Saved. Users without a choice of their own see it on their next page load.` })
    } catch (e) {
      setSaveError(errorText(e))
    } finally {
      setSaving(false)
    }
  }

  return (
    <div className="su-card">
      <p className="su-hint">{t`The default for every user; each user may choose their own in the top bar.`}</p>
      <div className="nf-fields">
        <div className="nf-field">
          <span>{t`Language`}</span>
          <Select
            label={t`Language`}
            value={draft}
            options={LANGUAGES.map((l) => ({ value: l.code, label: l.name }))}
            onChange={(code) => {
              setDraft(code)
              setNote(null)
            }}
          />
        </div>
      </div>
      {note && <div className={`su-note ${note.kind} fw-gap`}>{note.text}</div>}
      <SaveBar
        dirty={changed}
        label={t`Unsaved changes to the language`}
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
