// Shown on the review pages (ADR 0037).

/** A deviation's tone: in the sheet's signs a higher figure costs more, so above the reference
 * is unfavourable and below it favourable, for costs, credits and revenue alike. */
export function tone(deviation: string | null): string {
  if (deviation === null || /^-?0(\.0+)?$/.test(deviation)) return ''
  return deviation.startsWith('-') ? 'rv-good' : 'rv-bad'
}

export function percentText(percent: string | null): string {
  if (percent === null) return ''
  return `${percent.startsWith('-') ? '' : '+'}${percent}%`
}
