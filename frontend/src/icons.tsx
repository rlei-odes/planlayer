// Inline SVG icons (self-hosted: no icon font, no CDN). 20×20, stroked in currentColor.

import type { ReactNode } from 'react'

function Icon({ children, size = 18 }: { children: ReactNode; size?: number }) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 20 20"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.6"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      {children}
    </svg>
  )
}

export const LogoMark = () => (
  <svg width="26" height="26" viewBox="0 0 26 26" aria-hidden="true">
    <rect width="26" height="26" rx="7" fill="var(--accent)" />
    <g fill="none" stroke="#fff" strokeWidth="1.7" strokeLinejoin="round" strokeLinecap="round">
      <path d="M6.45 18.225 13 21.5l6.55-3.275" strokeOpacity=".32" />
      <path d="M6.45 13.025 13 16.3l6.55-3.275" strokeOpacity=".62" />
    </g>
    <path d="M6 9.6 13 6.1 20 9.6 13 13.1z" fill="#fff" />
  </svg>
)

export const PlanningIcon = () => (
  <Icon>
    <rect x="3" y="3.5" width="14" height="13" rx="2" />
    <path d="M3 8h14M8 8v8.5" />
  </Icon>
)

// A gauge: how much a work center runs.
export const CapacityIcon = () => (
  <Icon>
    <path d="M3.5 14.5a6.5 6.5 0 1 1 13 0" />
    <path d="m10 14.5 3-4.5" />
    <path d="M3.5 14.5h13" />
  </Icon>
)

// Two people: the cost center's workforce.
export const WorkforceIcon = () => (
  <Icon>
    <circle cx="7.5" cy="7" r="2.6" />
    <path d="M2.8 16.5c.6-2.7 2.4-4.2 4.7-4.2s4.1 1.5 4.7 4.2" />
    <circle cx="13.8" cy="8" r="2.1" />
    <path d="M13.3 12.4c2 0 3.4 1.2 3.9 3.4" />
  </Icon>
)

// A pay slip with a lock: personnel costs, read by few (ADR 0022).
export const PersonnelIcon = () => (
  <Icon>
    <path d="M4 3.5h8.5l2.5 2.5v5" />
    <path d="M4 3.5v13h6" />
    <path d="M6.5 7.5h5M6.5 10.5h3.5" />
    <rect x="12" y="13" width="5" height="4" rx="0.8" />
    <path d="M13 13v-1.2a1.5 1.5 0 0 1 3 0V13" />
  </Icon>
)

// One source branching to several receivers: costs passed on.
export const ForwardingIcon = () => (
  <Icon>
    <circle cx="4.5" cy="10" r="1.8" />
    <path d="M6.3 10h3.2M9.5 10c2 0 2.5-5 5-5M9.5 10c2 0 2.5 5 5 5M9.5 10h5" />
    <path d="m13 3.5 1.5 1.5L13 6.5M13 13.5l1.5 1.5-1.5 1.5" />
  </Icon>
)

// A crate with a rising arrow: investments (capex).
export const CapexIcon = () => (
  <Icon>
    <path d="M3.5 9.5h9v7h-9zM3.5 12h9" />
    <path d="M14.5 9V3.5M12.5 5.5l2-2 2 2" />
  </Icon>
)

// A flag on a staff: goals and initiatives (ADR 0042).
export const GoalsIcon = () => (
  <Icon>
    <path d="M5 17.5V3" />
    <path d="M5 3.5h9.5l-2.25 3.25L14.5 10H5" />
  </Icon>
)

// A rising line over bars: sales (ADR 0043).
export const SalesIcon = () => (
  <Icon>
    <path d="M3.5 16.5h13M5 16.5v-4M8.5 16.5v-6M12 16.5v-5M15.5 16.5v-8" />
    <path d="M4 8l4-3 3.5 2L16 3.5" />
  </Icon>
)

// A gear: installation settings.
export const SettingsIcon = () => (
  <Icon>
    <circle cx="10" cy="10" r="2.6" />
    <path d="M10 2.8v2.1M10 15.1v2.1M2.8 10h2.1M15.1 10h2.1M4.9 4.9l1.5 1.5M13.6 13.6l1.5 1.5M4.9 15.1l1.5-1.5M13.6 6.4l1.5-1.5" />
  </Icon>
)

export const StatusIcon = () => (
  <Icon>
    <circle cx="10" cy="10" r="7" />
    <path d="m7 10.2 2 2 4-4.4" />
  </Icon>
)

export const OverviewIcon = () => (
  <Icon>
    <path d="M4 16V9M8 16V4M12 16v-5M16 16V7" />
  </Icon>
)

export const DeviationsIcon = () => (
  <Icon>
    <path d="M4 5h12M4 10h8M4 15h4" />
    <path d="m14 13 2 2 2-2" />
  </Icon>
)

export const LogIcon = () => (
  <Icon>
    <path d="M4 5h1M4 10h1M4 15h1M8 5h8M8 10h8M8 15h5" />
  </Icon>
)

export const SetupIcon = () => (
  <Icon>
    <path d="M4 6h8M15 6h1M4 14h1M8 14h8" />
    <circle cx="13.5" cy="6" r="1.7" />
    <circle cx="6.5" cy="14" r="1.7" />
  </Icon>
)

export const PublishIcon = () => (
  <Icon>
    <path d="M10 12.5V3.5M6.5 7 10 3.5 13.5 7" />
    <path d="M3.5 12v2.5a2 2 0 0 0 2 2h9a2 2 0 0 0 2-2V12" />
  </Icon>
)

export const MasterDataIcon = () => (
  <Icon>
    <ellipse cx="10" cy="5" rx="6" ry="2.2" />
    <path d="M4 5v10c0 1.2 2.7 2.2 6 2.2s6-1 6-2.2V5M4 10c0 1.2 2.7 2.2 6 2.2s6-1 6-2.2" />
  </Icon>
)

export const ResponsibilitiesIcon = () => (
  <Icon>
    <circle cx="7.5" cy="7" r="2.6" />
    <path d="M2.8 16c.6-2.6 2.4-4 4.7-4s4.1 1.4 4.7 4" />
    <path d="M13 4.6a2.6 2.6 0 0 1 0 4.8M14.5 12.2c1.4.5 2.4 1.8 2.7 3.8" />
  </Icon>
)

export const UsersIcon = () => (
  <Icon>
    <circle cx="10" cy="7" r="3" />
    <path d="M4.5 16.5c.7-3 2.8-4.6 5.5-4.6s4.8 1.6 5.5 4.6" />
  </Icon>
)

export const CollapseIcon = ({ collapsed }: { collapsed: boolean }) => (
  <Icon size={16}>
    <rect x="3" y="3.5" width="14" height="13" rx="2" />
    <path d="M8 3.5v13" />
    <path d={collapsed ? 'm11.5 8 2 2-2 2' : 'm13.5 8-2 2 2 2'} />
  </Icon>
)

export const UndoIcon = () => (
  <Icon size={16}>
    <path d="M7.5 5 4 8.5 7.5 12" />
    <path d="M4 8.5h7.5a4.5 4.5 0 0 1 0 9H9" />
  </Icon>
)

export const RedoIcon = () => (
  <Icon size={16}>
    <path d="M12.5 5 16 8.5 12.5 12" />
    <path d="M16 8.5H8.5a4.5 4.5 0 0 0 0 9H11" />
  </Icon>
)

// A handle to drag a row by (item lists).
export const GripIcon = () => (
  <Icon size={16}>
    <path d="M5 8h10" />
    <path d="M5 12h10" />
  </Icon>
)

// The colour theme: as the system, light, dark (the top bar's toggle).
export const ThemeSystemIcon = () => (
  <Icon size={16}>
    <circle cx="10" cy="10" r="6.5" />
    <path d="M10 3.5v13a6.5 6.5 0 0 0 0-13z" fill="currentColor" stroke="none" />
  </Icon>
)

export const ThemeLightIcon = () => (
  <Icon size={16}>
    <circle cx="10" cy="10" r="3.2" />
    <path d="M10 2.5v1.8M10 15.7v1.8M2.5 10h1.8M15.7 10h1.8M4.7 4.7l1.3 1.3M14 14l1.3 1.3M4.7 15.3 6 14M14 6l1.3-1.3" />
  </Icon>
)

export const ThemeDarkIcon = () => (
  <Icon size={16}>
    <path d="M16 12.2A6.5 6.5 0 0 1 7.8 4a6.5 6.5 0 1 0 8.2 8.2z" />
  </Icon>
)

// A key: the user's own password.
export const KeyIcon = () => (
  <Icon size={16}>
    <circle cx="7" cy="10" r="3.2" />
    <path d="M10.2 10H17M14.5 10v2.5M16.8 10v2" />
  </Icon>
)

export const LogoutIcon = () => (
  <Icon size={16}>
    <path d="M8 4H5.5a2 2 0 0 0-2 2v8a2 2 0 0 0 2 2H8M12.5 6.5 16 10l-3.5 3.5M16 10H8" />
  </Icon>
)

// A speech bubble: line notes (ADR 0017).
export const NotesIcon = () => (
  <Icon>
    <path d="M4 4.5h12a1.5 1.5 0 0 1 1.5 1.5v7a1.5 1.5 0 0 1-1.5 1.5H9l-3.5 3v-3H4A1.5 1.5 0 0 1 2.5 13V6A1.5 1.5 0 0 1 4 4.5z" />
    <path d="M6 8.5h8M6 11h5" />
  </Icon>
)

// A list with bullets and a sum line: item lists (ADR 0017).
export const ItemListIcon = () => (
  <Icon>
    <path d="M7.5 5h9M7.5 9h9M7.5 13h9" />
    <circle cx="4.2" cy="5" r=".6" fill="currentColor" />
    <circle cx="4.2" cy="9" r=".6" fill="currentColor" />
    <circle cx="4.2" cy="13" r=".6" fill="currentColor" />
    <path d="M10.5 16.5h6" />
  </Icon>
)

// A house: the start page.
export const HomeIcon = () => (
  <Icon>
    <path d="M3.5 9 10 3.5 16.5 9" />
    <path d="M5 8v8.5h3.5V12h3v4.5H15V8" />
  </Icon>
)

export const ChecksIcon = () => (
  <Icon>
    <path d="M10 2.6 4 4.9v4.6c0 3.6 2.6 6.5 6 7.9 3.4-1.4 6-4.3 6-7.9V4.9z" />
    <path d="m7.4 10.1 1.9 1.9 3.4-3.7" />
  </Icon>
)

export const RobotIcon = () => (
  <Icon>
    <rect x="4" y="6.5" width="12" height="9.5" rx="2.5" />
    <path d="M10 6.5V4M2.5 10v3M17.5 10v3M8 13.3h4" />
    <circle cx="10" cy="3.3" r=".8" />
    <circle cx="7.6" cy="10.4" r=".9" fill="currentColor" stroke="none" />
    <circle cx="12.4" cy="10.4" r=".9" fill="currentColor" stroke="none" />
  </Icon>
)

export const CheckIcon = () => (
  <Icon>
    <path d="m4.5 10.5 3.5 3.5 7.5-8" />
  </Icon>
)
