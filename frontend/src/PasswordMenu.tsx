import { t } from '@lingui/core/macro'
import { useEffect, useRef, useState } from 'react'
import { api, errorText } from './api'
import { KeyIcon } from './icons'
import { FIELD } from './limits'

// The top bar's password menu, for users with a local password: change it, giving the current one.
// Users who log in through the login provider change theirs there.

const MIN_PASSWORD = 12

export default function PasswordMenu() {
  const [open, setOpen] = useState(false)
  const [current, setCurrent] = useState('')
  const [next, setNext] = useState('')
  const [note, setNote] = useState<{ kind: 'ok' | 'error'; text: string } | null>(null)
  const [busy, setBusy] = useState(false)
  const box = useRef<HTMLDivElement>(null)

  useEffect(() => {
    if (!open) return
    const away = (e: MouseEvent) => !box.current?.contains(e.target as Node) && setOpen(false)
    const escape = (e: KeyboardEvent) => e.key === 'Escape' && setOpen(false)
    document.addEventListener('mousedown', away)
    document.addEventListener('keydown', escape)
    return () => {
      document.removeEventListener('mousedown', away)
      document.removeEventListener('keydown', escape)
    }
  }, [open])

  async function change() {
    setBusy(true)
    try {
      await api.changePassword(current, next)
      setNote({ kind: 'ok', text: t`Password changed.` })
      setCurrent('')
      setNext('')
    } catch (e) {
      setNote({ kind: 'error', text: errorText(e) })
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="nf-menu" ref={box}>
      <button
        type="button"
        className="su-icon"
        aria-expanded={open}
        aria-label={t`Change password`}
        title={t`Change password`}
        onClick={() => {
          setOpen((o) => !o)
          setNote(null)
        }}
      >
        <KeyIcon />
      </button>
      {open && (
        <form
          className="nf-pop pw-pop"
          aria-label={t`Change password`}
          onSubmit={(e) => {
            e.preventDefault()
            void change()
          }}
        >
          <h4>{t`Password`}</h4>
          <p className="su-hint">{t`Your local password, at least ${MIN_PASSWORD} characters.`}</p>
          <label className="su-field">
            {t`Current password`}
            <input
              maxLength={FIELD.password}
              className="su-input"
              type="password"
              autoComplete="current-password"
              value={current}
              onChange={(e) => setCurrent(e.target.value)}
              required
            />
          </label>
          <label className="su-field">
            {t`New password`}
            <input
              maxLength={FIELD.password}
              minLength={MIN_PASSWORD}
              className="su-input"
              type="password"
              autoComplete="new-password"
              value={next}
              onChange={(e) => setNext(e.target.value)}
              required
            />
          </label>
          {note && <div className={`su-note ${note.kind}`}>{note.text}</div>}
          <button type="submit" className="su-btn primary" disabled={busy}>
            {t`Change password`}
          </button>
        </form>
      )}
    </div>
  )
}
