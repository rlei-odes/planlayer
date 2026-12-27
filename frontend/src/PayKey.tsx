import { t } from '@lingui/core/macro'
import { Trans } from '@lingui/react/macro'
import { useEffect, useState } from 'react'
import { api, errorText } from './api'
import type { PayKeyOut } from './schema'
import { DATE_LOCALE } from './locale'

// The settings page's Pay key tab (ADR 0029): whether the server has the key that encrypts
// salaries, and whether HR keeps a copy. The key lives in the server's environment only; HR
// takes and confirms a copy on their Home page.

const DAY = new Intl.DateTimeFormat(DATE_LOCALE, { dateStyle: 'medium' })
// not translated: a command
const NEW_KEY = 'docker compose run --rm --no-deps app planlayer new-pay-key'

export default function PayKey() {
  const [key, setKey] = useState<PayKeyOut | null>(null)
  const [error, setError] = useState<string | null>(null)
  useEffect(() => {
    api.payKey().then(setKey, (e: unknown) => setError(errorText(e)))
  }, [])
  if (error) return <div className="su-note error">{error}</div>
  if (!key) return null
  return (
    <div className="su-card">
      <p className="su-hint">
        <Trans>
          Set in <code>planlayer.env</code> as <code>PLANLAYER_PAY_KEY</code>, never stored in the app. Without the key, salaries and the
          login’s client secret can’t be read, backups included.
        </Trans>
      </p>
      {!key.set ? (
        <div className="su-note warn fw-gap">
          <Trans>
            The server has no pay key. Make one with <code>{NEW_KEY}</code>, add it to <code>planlayer.env</code> as{' '}
            <code>PLANLAYER_PAY_KEY</code>, then restart the app. Personnel costs and a saved client secret need it.
          </Trans>
        </div>
      ) : key.copy_by ? (
        <div className="su-note ok fw-gap">
          {t`Set. ${{ copy_by: key.copy_by }} keeps a copy, confirmed on ${{ copy_at: DAY.format(new Date(key.copy_at ?? '')) }}.`}
        </div>
      ) : (
        <div className="su-note warn fw-gap">
          {t`Set, but nobody in HR keeps a copy yet. An HR user takes one on their Home page and confirms it there; until then, a lost server loses the salaries.`}
        </div>
      )}
    </div>
  )
}
