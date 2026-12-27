import { t } from '@lingui/core/macro'
import { useState } from 'react'
import { type Me } from './api'
import PageHeader from './PageHeader'
import { leave } from './unsaved'
import Records from './MasterDataRecords'
import Sources from './MasterDataSources'
import Sync from './MasterDataSync'

// Master data (ADR 0012): the member tree with manual members and local overrides (Records),
// which also builds master data from scratch, the sync preview with confirmation of matches
// (Sync), and the admin's query per dataset with named columns (Sources).

type Section = 'records' | 'sync' | 'sources'

const SECTION_LABEL: Record<Section, string> = { records: t`Records`, sync: t`Sync`, sources: t`Sources` }

export default function MasterDataPage({ me, initial }: { me: Me; initial?: string | null }) {
  const sections: Section[] = ['records', 'sync', ...(me.is_admin ? (['sources'] as const) : [])]
  const [section, setSection] = useState<Section>(sections.find((s) => s === initial) ?? sections[0])
  return (
    <div className="su md">
      <PageHeader
        eyebrow={t`Master data`}
        title={SECTION_LABEL[section]}
        sub={
          section === 'sources'
            ? t`One query per dataset, run read-only on the source.`
            : section === 'sync'
              ? t`Sync members and actuals from the source, with a preview.`
              : t`The master data objects available to planners. Sync from source and edit as needed.`
        }
        tabs={
          <div className="seg" role="group" aria-label={t`Section`}>
            {sections.map((s) => (
              <button key={s} type="button" aria-pressed={section === s} onClick={() => leave(() => setSection(s))}>
                {SECTION_LABEL[s]}
              </button>
            ))}
          </div>
        }
      />
      {section === 'records' && <Records />}
      {section === 'sync' && <Sync />}
      {section === 'sources' && <Sources />}
    </div>
  )
}
