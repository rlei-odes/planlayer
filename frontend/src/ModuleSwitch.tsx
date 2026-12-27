import { t } from '@lingui/core/macro'
import type { ReviewModule } from './api'

// The module the Status and Overview pages show (ADR 0043): cost centers or the entities' sales.
// Shown only when the user has both to review.

const LABEL: Record<ReviewModule, string> = { cost_center: t`Cost centers`, sales: t`Sales` }

export default function ModuleSwitch({ value, onChange }: { value: ReviewModule; onChange: (m: ReviewModule) => void }) {
  return (
    <div className="seg" role="group" aria-label={t`Module`}>
      {(['cost_center', 'sales'] as const).map((m) => (
        <button key={m} type="button" aria-pressed={value === m} onClick={() => onChange(m)}>
          {LABEL[m]}
        </button>
      ))}
    </div>
  )
}
