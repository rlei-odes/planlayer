import { plural, t } from '@lingui/core/macro'
import { useCallback, useEffect, useState } from 'react'
import { api, type PayRights, type PayRightsRow, errorText } from './api'
import Select from './Select'
import { FIELD } from './limits'
import { useCloseGuard } from './closeGuard'
import { DATE_LOCALE } from './locale'

// Access control of pay in a round (ADR 0023), for HR: per cost center the people HR lists, proposed
// from the owners the source names; the release, before which nobody but HR reads pay; and the
// log of every change of these rights and of the HR role, read by every HR user.

const WHEN = new Intl.DateTimeFormat(DATE_LOCALE, { dateStyle: 'medium', timeStyle: 'short' })
/** What an entry of the access log says; the round follows it. */
function logText(action: string, actor: string, user: string, costCenter: string): string {
  switch (action) {
    case 'reader_added':
      return t`${actor} gave ${user} access to ${costCenter}`
    case 'reader_removed':
      return t`${actor} removed the access of ${user} to ${costCenter}`
    case 'released':
      return t`${actor} released pay`
    case 'release_withdrawn':
      return t`${actor} took the release back`
    case 'hr_granted':
      return t`${actor} gave the HR role to ${user}`
    case 'hr_revoked':
      return t`${actor} took the HR role from ${user}`
    case 'hr_password_set':
      return t`${actor} set the password of ${user}`
    default:
      return [actor, action, user, costCenter].filter(Boolean).join(' · ')
  }
}

export default function PayAccess({ version, onChanged }: { version: string; onChanged: () => void }) {
  const [rights, setRights] = useState<PayRights | null>(null)
  const [message, setMessage] = useState<{ kind: 'error' | 'ok'; text: string } | null>(null)
  const [adding, setAdding] = useState<PayRightsRow | null>(null)
  const [filter, setFilter] = useState('')
  const [busy, setBusy] = useState(false)

  const load = useCallback(() => {
    api.payRights(version).then(setRights, (e: unknown) => setMessage({ kind: 'error', text: errorText(e) }))
  }, [version])
  useEffect(load, [load])

  async function change(task: () => Promise<PayRights>, done: string) {
    setBusy(true)
    try {
      setRights(await task())
      setMessage({ kind: 'ok', text: done })
      onChanged()
      return true
    } catch (e) {
      setMessage({ kind: 'error', text: errorText(e) })
      return false
    } finally {
      setBusy(false)
    }
  }

  if (!rights) return message ? <div className="su-note error">{message.text}</div> : null

  const released = rights.released_by !== null
  const proposals = rights.rows.filter((r) => r.proposal)
  const q = filter.trim().toLowerCase()
  const rows = rights.rows.filter(
    (r) => !q || `${r.code} ${r.name} ${r.readers.map((p) => `${p.login} ${p.name}`).join(' ')}`.toLowerCase().includes(q),
  )
  const name = Object.fromEntries(rights.users.map((u) => [u.login, u.name]))
  const readers = (r: PayRightsRow) => r.readers.map((p) => p.login)

  return (
    <>
      {message && <div className={`su-note ${message.kind === 'error' ? 'error' : 'ok'}`}>{message.text}</div>}

      <section className={`su-card pc-module${released ? ' on' : ''}`}>
        <div>
          <strong>{released ? t`Released` : t`Not released`}</strong>
          <span className="su-hint">
            {released
              ? t`By ${{ name: rights.released_by ?? '' }}, ${{ released_at: WHEN.format(new Date(rights.released_at!)) }}. Changes to the lists below apply at once.`
              : rights.round_status !== 'open'
                ? t`Only HR reads pay in this round. Prepare the access list now; HR releases it once the controller opens the round.`
                : t`Only HR reads pay in this round. Check the access list below, then release: the people listed then see their cost centers’ pay, read only until HR hands each one over.`}
          </span>
        </div>
        <button
          type="button"
          className={`su-btn${released ? ' ghost' : ' primary'}`}
          disabled={busy || (!released && rights.round_status !== 'open')}
          title={!released && rights.round_status !== 'open' ? t`The controller opens the round first` : undefined}
          onClick={() =>
            void change(
              () => api.releasePay(version, !released),
              released ? t`Release taken back: only HR reads pay in this round.` : t`Pay released.`,
            )
          }
        >
          {released ? t`Take release back` : t`Release pay`}
        </button>
      </section>

      {proposals.length > 0 && (
        <div className="su-note warn">
          <strong>
            {plural(
              { count: proposals.length },
              { one: '# cost center with an owner to decide on:', other: '# cost centers with an owner to decide on:' },
            )}
          </strong>{' '}
          {t`the source names an owner you haven’t confirmed or declined yet. They have no access until you give it.`}
        </div>
      )}

      <section className="su-card">
        <div className="fw-card-head">
          <h3>{t`Access`}</h3>
          <span className="su-hint">{t`Read and change the pay of a cost center’s positions. Without anyone listed, it is HR only.`}</span>
          <span className="cp-grow" />
          <input
            maxLength={FIELD.search}
            className="su-input pc-filter"
            placeholder={t`Filter…`}
            value={filter}
            onChange={(e) => setFilter(e.target.value)}
          />
        </div>
        <div className="tbl-scroll">
          <table className="tbl pc-rights">
            <thead>
              <tr>
                <th>{t`Cost center`}</th>
                <th>{t`Source owner`}</th>
                <th>{t`Access`}</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.code} className={r.proposal ? 'pc-proposal' : undefined}>
                  <td>
                    <span className="pl-code">{r.code}</span> {r.name}
                  </td>
                  <td>
                    {r.source_owner ? (
                      <span title={r.source_owner.login}>{r.source_owner.name}</span>
                    ) : (
                      <span className="muted">{t`none`}</span>
                    )}
                    {r.proposal && r.source_owner && (
                      <span className="pc-decide">
                        {readers(r).includes(r.source_owner.login) ? (
                          <button
                            type="button"
                            className="su-btn sm"
                            disabled={busy}
                            onClick={() =>
                              void change(
                                () => api.setPayReaders(version, r.code, readers(r), true),
                                t`${{ code: r.code }}: owner confirmed.`,
                              )
                            }
                          >
                            {t`Confirm`}
                          </button>
                        ) : (
                          <button
                            type="button"
                            className="su-btn sm primary"
                            disabled={busy}
                            onClick={() =>
                              void change(
                                () => api.setPayReaders(version, r.code, [...readers(r), r.source_owner!.login], true),
                                t`${{ name: r.source_owner!.name }} has access to ${{ code: r.code }}.`,
                              )
                            }
                          >
                            {t`Give access`}
                          </button>
                        )}
                        <button
                          type="button"
                          className="su-btn sm ghost"
                          disabled={busy}
                          onClick={() =>
                            void change(() => api.setPayReaders(version, r.code, readers(r), true), t`${{ code: r.code }}: kept as it is.`)
                          }
                        >
                          {t`Keep list`}
                        </button>
                      </span>
                    )}
                  </td>
                  <td>
                    {r.readers.length === 0 ? (
                      <span className="su-pill neutral">{t`HR only`}</span>
                    ) : (
                      <span className="pc-chips">
                        {r.readers.map((p) => (
                          <span key={p.login} className="pc-chip" title={p.login}>
                            {p.name}
                            <button
                              type="button"
                              aria-label={t`Remove access of ${{ name: p.name }}`}
                              title={t`Remove access`}
                              disabled={busy}
                              onClick={() =>
                                void change(
                                  () =>
                                    api.setPayReaders(
                                      version,
                                      r.code,
                                      readers(r).filter((x) => x !== p.login),
                                    ),
                                  t`${{ name: p.name }} no longer has access to ${{ code: r.code }}.`,
                                )
                              }
                            >
                              ×
                            </button>
                          </span>
                        ))}
                      </span>
                    )}
                  </td>
                  <td className="right">
                    <button type="button" className="su-btn ghost sm" onClick={() => setAdding(r)}>
                      <span className="pl-plus">+</span> {t`Access`}
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      <section className="su-card">
        <div className="fw-card-head">
          <h3>{t`Log`}</h3>
          <span className="su-hint">{t`Every change of access and of the HR role, in every round. Every HR user sees it.`}</span>
        </div>
        {rights.log.length === 0 ? (
          <p className="su-hint wf-empty">{t`Nothing yet.`}</p>
        ) : (
          <ul className="pc-log">
            {rights.log.map((e, i) => (
              <li key={i}>
                <span className="ink-3">{WHEN.format(new Date(e.at))}</span>
                <span>
                  {logText(e.action, e.actor ?? t`system`, e.user ? (name[e.user] ?? e.user) : '', e.cost_center ?? '')}
                  {e.round_code && <span className="ink-3"> · {e.round_code}</span>}
                </span>
              </li>
            ))}
          </ul>
        )}
      </section>

      {adding && (
        <AddReaderDialog
          row={adding}
          rights={rights}
          busy={busy}
          onClose={() => setAdding(null)}
          onAdd={async (login) => {
            const ok = await change(
              () => api.setPayReaders(version, adding.code, [...readers(adding), login]),
              t`${{ name: name[login] ?? login }} has access to ${{ code: adding.code }}.`,
            )
            if (ok) setAdding(null)
          }}
        />
      )}
    </>
  )
}

/** Choosing a reader: the suggestions first (the source owner, deputies, approvers above);
 * "More…" opens every active user, which the log records like any other change. */
function AddReaderDialog({
  row,
  rights,
  busy,
  onClose,
  onAdd,
}: {
  row: PayRightsRow
  rights: PayRights
  busy: boolean
  onClose: () => void
  onAdd: (login: string) => Promise<void>
}) {
  const [all, setAll] = useState(false)
  const [login, setLogin] = useState('')
  const listed = new Set(row.readers.map((p) => p.login))
  const suggested = new Set(row.suggested)
  const options = rights.users
    .filter((u) => !listed.has(u.login) && (all || suggested.has(u.login)))
    .map((u) => ({
      value: u.login,
      label: u.name,
      hint: [u.login, row.source_owner?.login === u.login ? t`source owner` : suggested.has(u.login) ? t`deputy or approver` : '']
        .filter(Boolean)
        .join(' · '),
    }))

  // Nothing typed here is lost on closing: Escape and focus only (closeGuard.tsx).
  const { keyDown, dialogRef } = useCloseGuard(false, onClose)

  return (
    <div className="il-backdrop" role="presentation" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <form
        className="il-dialog pc-dialog"
        role="dialog"
        aria-modal="true"
        aria-labelledby="pc-add-title"
        ref={dialogRef}
        tabIndex={-1}
        onKeyDown={keyDown}
        onSubmit={(e) => {
          e.preventDefault()
          if (login) void onAdd(login)
        }}
      >
        <header className="il-head">
          <div>
            <div className="su-eyebrow">{t`Access`}</div>
            <h3 id="pc-add-title">
              <span className="pl-code">{row.code}</span> {row.name}
            </h3>
            <div className="ink-3 il-sub">
              {t`They read and change the pay of this cost center’s positions in ${{ round_code: rights.round_code }}, once the round is released.`}
            </div>
          </div>
          <button type="button" className="su-icon" aria-label={t`Close`} title={t`Close (Esc)`} onClick={onClose}>
            ×
          </button>
        </header>
        <div className="il-body pc-dialog-body">
          <div className="su-field">
            {all ? t`Any user` : t`Suggested: the source owner, deputies and approvers above`}
            <Select
              label={t`Reader`}
              value={login}
              onChange={setLogin}
              searchable
              placeholder={options.length ? t`Choose a person` : all ? t`Everyone reads it already` : t`No suggestions left`}
              options={options}
            />
          </div>
          {!all && (
            <button type="button" className="su-btn ghost sm pc-more" onClick={() => setAll(true)}>
              {t`More… every user`}
            </button>
          )}
          {all && <span className="su-hint">{t`Anyone can be given access; the log shows every HR user who did.`}</span>}
        </div>
        <footer className="il-foot">
          <span className="su-hint">{t`Saved at once, and written to the log.`}</span>
          <button type="button" className="su-btn ghost" onClick={onClose}>
            {t`Cancel`}
          </button>
          <button type="submit" className="su-btn primary" disabled={!login || busy}>
            {t`Give access`}
          </button>
        </footer>
      </form>
    </div>
  )
}
