export interface CharRange {
  start: number
  end: number
}

export interface PropositionLike {
  text: string
  char_start?: number
  char_end?: number
}

export interface HighlightSegment extends CharRange {
  text: string
  indices: number[]
}

export function codePointLength(text: string): number {
  return Array.from(text).length
}

export function sliceCodePoints(text: string, start: number, end: number): string {
  return Array.from(text).slice(start, end).join('')
}

export function locateText(haystack: string, needle: string, from = 0): CharRange | null {
  if (!needle) return null
  const chars = Array.from(haystack)
  const tail = chars.slice(from).join('')
  const utf16Index = tail.indexOf(needle)
  if (utf16Index < 0) return null
  const start = from + codePointLength(tail.slice(0, utf16Index))
  return { start, end: start + codePointLength(needle) }
}

export function isValidRange(text: string, proposition: PropositionLike): boolean {
  const { char_start: start, char_end: end } = proposition
  if (typeof start !== 'number' || typeof end !== 'number') return false
  if (!Number.isInteger(start) || !Number.isInteger(end)) return false
  if (start < 0 || end <= start || end > codePointLength(text)) return false
  return sliceCodePoints(text, start, end) === proposition.text
}

export function ensurePropositionOffsets<T extends PropositionLike>(propositions: T[], text: string): T[] {
  let cursor = 0
  return propositions.map((proposition) => {
    if (isValidRange(text, proposition)) {
      cursor = Math.max(cursor, proposition.char_end ?? cursor)
      return proposition
    }
    const located = locateText(text, proposition.text, cursor) ?? locateText(text, proposition.text)
    if (!located) return proposition
    cursor = Math.max(cursor, located.end)
    return { ...proposition, char_start: located.start, char_end: located.end }
  })
}

export function buildHighlightSegments(text: string, propositions: PropositionLike[]): HighlightSegment[] {
  const chars = Array.from(text)
  const marks = propositions
    .map((proposition, index) => ({ index, start: proposition.char_start, end: proposition.char_end }))
    .filter((mark): mark is { index: number; start: number; end: number } =>
      typeof mark.start === 'number' && typeof mark.end === 'number'
      && mark.start >= 0 && mark.end > mark.start && mark.end <= chars.length)
  if (!marks.length) {
    return chars.length ? [{ start: 0, end: chars.length, text, indices: [] }] : []
  }
  const bounds = new Set<number>([0, chars.length])
  marks.forEach((mark) => { bounds.add(mark.start); bounds.add(mark.end) })
  const points = [...bounds].sort((a, b) => a - b)
  const segments: HighlightSegment[] = []
  for (let i = 0; i < points.length - 1; i += 1) {
    const start = points[i]
    const end = points[i + 1]
    if (end <= start) continue
    const indices = marks
      .filter((mark) => mark.start <= start && mark.end >= end)
      .map((mark) => mark.index)
    segments.push({ start, end, text: chars.slice(start, end).join(''), indices })
  }
  return segments
}

export function trimRange(text: string, range: { start: number; end: number; text: string }):
  { start: number; end: number; text: string } | null {
  const chars = Array.from(range.text)
  let left = 0
  let right = chars.length
  while (left < right && /\s/.test(chars[left])) left += 1
  while (right > left && /\s/.test(chars[right - 1])) right -= 1
  if (right <= left) return null
  const trimmed = chars.slice(left, right).join('')
  return { start: range.start + left, end: range.start + right, text: trimmed }
}

export function selectionCodePointRange(root: HTMLElement): { start: number; end: number; text: string } | null {
  const selection = window.getSelection()
  if (!selection || selection.rangeCount === 0 || selection.isCollapsed) return null
  const range = selection.getRangeAt(0)
  if (!root.contains(range.startContainer) || !root.contains(range.endContainer)) return null
  const startRange = document.createRange()
  startRange.selectNodeContents(root)
  startRange.setEnd(range.startContainer, range.startOffset)
  const endRange = document.createRange()
  endRange.selectNodeContents(root)
  endRange.setEnd(range.endContainer, range.endOffset)
  const start = codePointLength(startRange.toString())
  const end = codePointLength(endRange.toString())
  if (end <= start) return null
  const full = root.textContent ?? ''
  return { start, end, text: sliceCodePoints(full, start, end) }
}
