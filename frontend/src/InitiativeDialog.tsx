import { useState, type KeyboardEvent } from 'react'
import { api, errorText, type GoalBoard, type GoalInitiative, type InitiativeIn } from './api'
import ConfirmButton from './ConfirmButton'
import Select from './Select'
import { FIELD } from './limits'
import { useCloseGuard } from './closeGuard'
import { useUnsaved } from './unsaved'

// Add or change a strategic initiative (ADR 0042), for controllers: installation-wide, running
// from a first fiscal year, open-ended or to a last one. Closed, no new goal contributes to it.

type Draft = {
  code: string
  name: string
  description: string
  owner: string
  first_year: string
  last_year: string
  closed: boolean
}

function parseYear(raw: string): number | null {
  const s = raw.trim()
  if (!/^\d{4}$/.test(s)) return null
  const n = Number(s)
  return n >= 1900 && n <= 2999 ? n : null
}

export default function InitiativeDialog({
  version,
  board,
  initiative,
  onClose,
  onSaved,
}: {
  version: string
  board: GoalBoard
  initiative: GoalInitiative | null
  onClose: () => void
  onSaved: (board: GoalBoard) => void
}) {
  const [initial] = useState<Draft>(() => ({
    code: initiative?.code ?? '',
    name: initiative?.name ?? '',
    description: initiative?.description ?? '',
    owner: initiative?.owner?.login ?? '',
    first_year: String(initiative?.first_year ?? board.round.fiscal_year),
    last_year: initiative?.last_year != null ? String(initiative.last_year) : '',
    closed: initiative?.closed ?? false,
  }))
  const [draft, setDraft] = useState(initial)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const dirty = JSON.stringify(draft) !== JSON.stringify(initial)
  useUnsaved(dirty)
  const { request: requestClose, keyDown: guardKeyDown, guard, dialogRef } = useCloseGuard(dirty, onClose)
  const dismiss = () => {
    if (!busy) requestClose()
  }
  const keyDown = (e: KeyboardEvent<HTMLElement>) => {
    if (busy && e.key === 'Escape') {
      e.preventDefault()
      e.stopPropagation()
      return
    }
    guardKeyDown(e)
  }
  const set = (patch: Partial<Draft>) => setDraft((d) => ({ ...d, ...patch }))
  const firstYear = parseYear(draft.first_year)
  const lastYear = draft.last_year.trim() === '' ? null : parseYear(draft.last_year)
  const lastInvalid = draft.last_year.trim() !== '' && lastYear === null
  const yearOrderBad = firstYear !== null && lastYear !== null && lastYear < firstYear
  const yearHint =
    firstYear === null
      ? 'First year must be between 1900 and 2999.'
      : lastInvalid
        ? 'Last year must be between 1900 and 2999.'
        : yearOrderBad
          ? 'Last year must be the first year or later.'
          : null
  const ready = !!draft.code.trim() && !!draft.name.trim() && yearHint === null

  async function save() {
    if (!ready || firstYear === null) return
    setBusy(true)
    setError(null)
    const body: InitiativeIn = {
      code: draft.code.trim(),
      name: draft.name.trim(),
      description: draft.description.trim() || null,
      owner: draft.owner || null,
      first_year: firstYear,
      last_year: lastYear,
      closed: draft.closed,
      expected: initiative?.row_version,
    }
    try {
      onSaved(initiative ? await api.changeInitiative(version, initiative.initiative_id, body) : await api.addInitiative(version, body))
    } catch (e) {
      setError(errorText(e))
      setBusy(false)
    }
  }

  async function remove() {
    if (!initiative) return
    setBusy(true)
    setError(null)
    try {
      onSaved(await api.deleteInitiative(version, initiative.initiative_id))
    } catch (e) {
      setError(errorText(e))
      setBusy(false)
    }
  }

  return (
    <>
      <div className="il-backdrop" role="presentation" onMouseDown={(e) => e.target === e.currentTarget && dismiss()}>
        <div
          className="il-dialog gl-dialog lv-initiative"
          role="dialog"
          aria-modal="true"
          aria-labelledby="gl-initiative-title"
          ref={dialogRef}
          tabIndex={-1}
          onKeyDown={keyDown}
        >
          <header className="il-head">
            <div>
              <div className="su-eyebrow gl-eyebrow">
                <span className="gl-dot" />
                Initiative
              </div>
              <h3 id="gl-initiative-title">{initiative ? `${initiative.code} ${initiative.name}` : 'New initiative'}</h3>
            </div>
            <button type="button" className="su-icon" aria-label="Close" title="Close (Esc)" disabled={busy} onClick={dismiss}>
              ×
            </button>
          </header>
          {error && <div className="su-note error">{error}</div>}
          <fieldset className="il-body gl-form" disabled={busy}>
            <div className="gl-grid gl-grid-code">
              <label className="su-field">
                Code
                <input
                  className="su-input"
                  value={draft.code}
                  maxLength={FIELD.code}
                  placeholder="e.g. US"
                  onChange={(e) => set({ code: e.target.value })}
                  autoFocus={!initiative}
                />
              </label>
              <label className="su-field">
                Name
                <input
                  className="su-input"
                  value={draft.name}
                  maxLength={FIELD.title}
                  placeholder="e.g. Enter the US market"
                  onChange={(e) => set({ name: e.target.value })}
                />
              </label>
            </div>
            <label className="su-field">
              Description
              <textarea
                className="su-input"
                rows={3}
                value={draft.description ?? ''}
                maxLength={FIELD.text}
                onChange={(e) => set({ description: e.target.value })}
              />
            </label>
            <div className="gl-grid gl-grid-years">
              <div className="su-field">
                Owner
                <Select
                  label="Owner"
                  value={draft.owner ?? ''}
                  searchable
                  placeholder="Nobody yet"
                  onChange={(owner) => set({ owner })}
                  options={[
                    { value: '', label: 'Nobody yet' },
                    ...(initiative?.owner && !board.people.some((p) => p.login === initiative.owner!.login)
                      ? [{ value: initiative.owner.login, label: initiative.owner.name, hint: `${initiative.owner.login} (disabled)` }]
                      : []),
                    ...board.people.map((p) => ({ value: p.login, label: p.name, hint: p.login })),
                  ]}
                />
              </div>
              <label className="su-field">
                First year
                <input
                  className="su-input"
                  type="number"
                  min={1900}
                  max={2999}
                  value={draft.first_year}
                  onChange={(e) => set({ first_year: e.target.value })}
                />
              </label>
              <label className="su-field">
                Last year
                <input
                  className="su-input"
                  type="number"
                  min={1900}
                  max={2999}
                  value={draft.last_year}
                  placeholder="Open"
                  onChange={(e) => set({ last_year: e.target.value })}
                />
              </label>
            </div>
            {yearHint && <div className="su-note error">{yearHint}</div>}
            <label className="gl-check">
              <input type="checkbox" checked={draft.closed} onChange={(e) => set({ closed: e.target.checked })} />
              Closed
            </label>
          </fieldset>
          <footer className="il-foot">
            {initiative && <ConfirmButton label="Delete" confirmLabel={`Delete ${initiative.code}`} disabled={busy} onConfirm={remove} />}
            <span className="su-hint" />
            <button type="button" className="su-btn ghost" disabled={busy} onClick={dismiss}>
              Cancel
            </button>
            <button
              type="button"
              className="su-btn primary"
              disabled={!ready || busy || (initiative !== null && !dirty)}
              onClick={() => void save()}
            >
              {busy ? 'Saving…' : initiative ? 'Save initiative' : 'Add initiative'}
            </button>
          </footer>
        </div>
      </div>
      {guard}
    </>
  )
}
