import { t } from '@lingui/core/macro'
import type { Dataset } from './api'
// What the master data page's sections share.

export type Note = { kind: 'ok' | 'error' | 'warn'; text: string }

export const DAY = new Intl.DateTimeFormat('en-CA', { timeZone: 'UTC' }) // 2026-01-01

/** The datasets as the Master data page names them. */
export const DATASET_LABEL: Record<Dataset, string> = {
  entities: t`Entities`,
  cost_centers: t`Cost centers`,
  accounts: t`Accounts`,
  actuals: t`Actuals`,
  activity_types: t`Activity types`,
  work_centers: t`Work centers`,
  work_center_rates: t`Work center rates`,
  capacity_actuals: t`Work center actual hours`,
  staff_types: t`Staff types`,
  staff_categories: t`Staff categories`,
  staff: t`Staff (HR)`,
  workforce_actuals: t`Workforce actuals`,
  business_lines: t`Business lines`,
  customers: t`Customers`,
  products: t`Products`,
  countries: t`Countries`,
  sales_actuals: t`Sales actuals`,
}
