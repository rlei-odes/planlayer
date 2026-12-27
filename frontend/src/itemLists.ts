import { t } from '@lingui/core/macro'
// Item list labels shared by the sheet overlay and the My item lists page (ADR 0017).

import type { Visibility } from './api'

export const VISIBILITY: Record<Visibility, { label: string; hint: string }> = {
  private: { label: t`Private`, hint: t`only you` },
  cost_center: { label: t`Cost center`, hint: t`enabled planners` },
  public: { label: t`Public`, hint: t`everyone` },
}
