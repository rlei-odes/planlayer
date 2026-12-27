import { t } from '@lingui/core/macro'
import { useState } from 'react'
import { api, errorText } from './api'
import { FIELD } from './limits'

// HR's copy of the pay key on Home (ADR 0029): show the server's key, keep it in a password
// manager, then enter the copy to confirm it. After the confirmation the app never shows the key
// again.

export default function PayKeyCopy({ onDone }: { onDone: () => void }) {
  const [shown, setShown] = useState<string | null>(null)
  const [copy, setCopy] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [copied, setCopied] = useState(false)

  async function run(action: () => Promise<void>) {
    setBusy(true)
    setError(null)
    try {
      await action()
    } catch (e) {
      setError(errorText(e))
    } finally {
      setBusy(false)
    }
  }

  return (
    <section className="su-card hm-section">
      <h3>{t`Pay key`}</h3>
      <p className="su-hint">
        {t`The server encrypts salaries with this key. Keep a copy in HR’s password manager, apart from the backups: without it, salaries can’t be restored. Show it, store it, then enter your copy to confirm. After that, Planlayer doesn’t show it again.`}
      </p>
      {shown === null ? (
        <div className="fw-buttons">
          <button
            type="button"
            className="su-btn"
            disabled={busy}
            onClick={() => void run(async () => setShown((await api.showPayKey()).key))}
          >
            {t`Show key`}
          </button>
        </div>
      ) : (
        <div className="pk-shown fw-gap">
          <code>{shown}</code>
          <button
            type="button"
            className="su-btn sm"
            onClick={() =>
              void navigator.clipboard.writeText(shown).then(
                () => setCopied(true),
                () => setError(t`The browser didn’t allow copying; select the key and copy it.`),
              )
            }
          >
            {copied ? t`Copied` : t`Copy`}
          </button>
        </div>
      )}
      <form
        className="pk-confirm fw-gap"
        onSubmit={(e) => {
          e.preventDefault()
          void run(async () => {
            await api.confirmPayKey(copy)
            onDone()
          })
        }}
      >
        <label>
          {t`Your copy`}
          <input
            maxLength={FIELD.password}
            className="su-input"
            type="password"
            autoComplete="off"
            value={copy}
            onChange={(e) => setCopy(e.target.value)}
            placeholder={t`Paste from the password manager`}
          />
        </label>
        <button type="submit" className="su-btn primary" disabled={busy || !copy.trim()}>
          {t`Confirm`}
        </button>
      </form>
      {error && <div className="su-note error fw-gap">{error}</div>}
    </section>
  )
}
