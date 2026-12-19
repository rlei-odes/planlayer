import { useState } from 'react'
import { api, errorText, type GoalBoard, type GoalInitiative, type InitiativeIn } from './api'
import ConfirmButton from './ConfirmButton'
import Select from './Select'
import { FIELD } from './limits'
import { useCloseGuard } from './closeGuard'

// Add or change a strategic initiative (ADR 0042), for controllers: installation-wide, running
// from a first fiscal year, open-ended or to a last one. Closed, no new goal contributes to it.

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
  const [initial] = useState<InitiativeIn>(() => ({
    code: initiative?.code ?? '',
    name: initiative?.name ?? '',
    description: initiative?.description ?? '',
    owner: initiative?.owner?.login ?? '',
    first_year: initiative?.first_year ?? board.round.fiscal_year,
    last_year: initiative?.last_year ?? null,
    closed: initiative?.closed ?? false,
  }))
  const [draft, setDraft] = useState(initial)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const dirty = JSON.stringify(draft) !== JSON.stringify(initial)
  const { request: dismiss, keyDown, guard, dialogRef } = useCloseGuard(dirty, onClose)
  const set = (patch: Partial<InitiativeIn>) => setDraft((d) => ({ ...d, ...patch }))
  const ready = !!draft.code.trim() && !!draft.name.trim() && (draft.last_year == null || draft.last_year >= draft.first_year)

  async function save() {
    if (!ready) return
    setBusy(true)
    setError(null)
    const body: InitiativeIn = {
      ...draft,
      code: draft.code.trim(),
      name: draft.name.trim(),
      description: draft.description?.trim() || null,
      owner: draft.owner || null,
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
    try {
      onSaved(await api.deleteInitiative(version, initiative.initiative_id))
    } catch (e) {
      setError(errorText(e))
    }
  }

  const year = (v: string) => (v.trim() === '' ? null : Number(v))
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
            <button type="button" className="su-icon" aria-label="Close" title="Close (Esc)" onClick={dismiss}>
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
                  onChange={(e) => set({ first_year: Number(e.target.value) })}
                />
              </label>
              <label className="su-field">
                Last year
                <input
                  className="su-input"
                  type="number"
                  min={1900}
                  max={2999}
                  value={draft.last_year ?? ''}
                  placeholder="Open"
                  onChange={(e) => set({ last_year: year(e.target.value) })}
                />
              </label>
            </div>
            <label className="gl-check">
              <input type="checkbox" checked={!!draft.closed} onChange={(e) => set({ closed: e.target.checked })} />
              Closed
            </label>
          </fieldset>
          <footer className="il-foot">
            {initiative && <ConfirmButton label="Delete" confirmLabel={`Delete ${initiative.code}`} onConfirm={remove} />}
            <span className="su-hint" />
            <button type="button" className="su-btn ghost" onClick={dismiss}>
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
