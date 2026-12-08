// What the master data page's sections share.

export type Note = { kind: 'ok' | 'error' | 'warn'; text: string }


export const DAY = new Intl.DateTimeFormat('en-CA', { timeZone: 'UTC' }) // 2026-01-01
