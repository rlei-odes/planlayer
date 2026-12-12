import { useState } from 'react'

// A line's badge on the sheets (planning and capacity), in full ("Monthly · even") or short
// ("M · E"). The short form is made from the full one, so a new badge gets one without more code:
// each part of a "·" pair by its first letter, a version code whole ("M · B2026"); a single label
// by its words' first letters ("Passed on" → "PO", "Not planned" → "NP"), or a single word's first
// two ("Charged" → "CH"). The full label stays in the badge's tooltip.

const KEY = 'planlayer.shortBadges'

export function shortLabel(label: string): string {
  const parts = label.split(' · ')
  if (parts.length > 1) return parts.map((p) => (/\d/.test(p) ? p : p.trim().charAt(0).toUpperCase())).join(' · ')
  const words = label.trim().split(/\s+/)
  return words.length > 1
    ? words
        .map((w) => w.charAt(0))
        .join('')
        .toUpperCase()
    : label.slice(0, 2).toUpperCase()
}

function stored(): boolean {
  try {
    return localStorage.getItem(KEY) === 'short'
  } catch {
    return false // storage unavailable (private mode): full badges
  }
}

/** Whether the sheets show short badges, remembered in this browser, and a switch. */
export function useShortBadges(): [boolean, () => void] {
  const [short, setShort] = useState(stored)
  function toggle() {
    const next = !short
    setShort(next)
    try {
      if (next) localStorage.setItem(KEY, 'short')
      else localStorage.removeItem(KEY)
    } catch {
      // not remembered; the sheet still switches
    }
  }
  return [short, toggle]
}
