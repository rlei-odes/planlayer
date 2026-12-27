import { t } from '@lingui/core/macro'
import type { TotalLineIO, TotalRowOut } from './schema'

// Total lines of a cost center (ADR 0037): their names, and where an account can be placed.

export type TotalLine = TotalRowOut['line']
export type Placement = TotalLineIO['line']

export const TOTAL_LABEL: Record<TotalLine, string> = {
  primary: t`Primary costs`,
  forwarded_in: t`Forwarded in`,
  total_costs: t`Total costs`,
  forwarded_out: t`Forwarded out`,
  credits: t`Activity credits`,
  revenue: t`Revenue`,
  balance: t`Balance`,
}

/** Total costs and the balance sum other lines; the sheet sets them apart. */
export const SUM_LINES: ReadonlySet<TotalLine> = new Set(['total_costs', 'balance'])

export const PLACEMENT_LABEL: Record<Placement, string> = {
  primary: t`Primary costs`,
  forwarded_in: t`Forwarded in`,
  forwarded_out: t`Forwarded out`,
  forwarding: t`Forwarding, by sign`,
  credits: t`Activity credits`,
  revenue: t`Revenue`,
}

/** What each placement means on the sheet: the hint beside it in the setup's choice. */
export const PLACEMENT_HINT: Record<Placement, string> = {
  primary: t`costs of the cost center`,
  forwarded_in: t`charged by other cost centers`,
  forwarded_out: t`charged to others, shown negative`,
  forwarding: t`positive in, negative out, by month`,
  credits: t`credits for hours, shown negative`,
  revenue: t`shown negative`,
}
