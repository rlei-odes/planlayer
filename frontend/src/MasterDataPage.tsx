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

const SECTION_LABEL: Record<Section, string> = { records: 'Records', sync: 'Sync', sources: 'Sources' }

export default function MasterDataPage({ me, initial }: { me: Me; initial?: string | null }) {
  const sections: Section[] = ['records', 'sync', ...(me.is_admin ? (['sources'] as const) : [])]
  const [section, setSection] = useState<Section>(sections.find((s) => s === initial) ?? sections[0])
  return (
    <div className="su md">
      <PageHeader
        eyebrow="Master data"
        title={SECTION_LABEL[section]}
        sub={
          section === 'sources'
            ? 'Where each dataset comes from: one query per dataset, run read-only on the source.'
            : section === 'sync'
              ? 'Bring members and actuals in from the source, after a preview of what changes.'
              : 'The master data objects available to planners. Sync from source and edit as needed.'
        }
        tabs={
          <div className="seg" role="group" aria-label="Section">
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
