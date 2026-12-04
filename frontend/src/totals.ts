import type { TotalLineIO, TotalRowOut } from './schema'

// Total lines of a cost center (ADR 0037): their names, and where an account can be placed.

export type TotalLine = TotalRowOut['line']
export type Placement = TotalLineIO['line']

export const TOTAL_LABEL: Record<TotalLine, string> = {
  primary: 'Primary costs',
  forwarded_in: 'Forwarded in',
  total_costs: 'Total costs',
  forwarded_out: 'Forwarded out',
  credits: 'Activity credits',
  revenue: 'Revenue',
  balance: 'Balance',
}

/** Total costs and the balance sum other lines; the sheet sets them apart. */
export const SUM_LINES: ReadonlySet<TotalLine> = new Set(['total_costs', 'balance'])

export const PLACEMENT_LABEL: Record<Placement, string> = {
  primary: 'Primary costs',
  forwarded_in: 'Forwarded in',
  forwarded_out: 'Forwarded out',
  forwarding: 'Forwarding, by sign',
  credits: 'Activity credits',
  revenue: 'Revenue',
}

/** What each placement means on the sheet: the hint beside it in the setup's choice. */
export const PLACEMENT_HINT: Record<Placement, string> = {
  primary: 'costs of the cost center',
  forwarded_in: 'charged by other cost centers',
  forwarded_out: 'charged to others, shown negative',
  forwarding: 'positive in, negative out, by month',
  credits: 'credits for hours, shown negative',
  revenue: 'shown negative',
}
