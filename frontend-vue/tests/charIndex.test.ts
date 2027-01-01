import test from 'node:test'
import assert from 'node:assert/strict'
import {
  buildHighlightSegments, codePointLength, ensurePropositionOffsets,
  isValidRange, locateText, sliceCodePoints, trimRange,
} from '../src/utils/charIndex.ts'

test('counts and slices Unicode code points', () => {
  const text = 'A😀B'
  assert.equal(codePointLength(text), 3)
  assert.equal(sliceCodePoints(text, 1, 2), '😀')
})

test('locates text with code point offsets', () => {
  assert.deepEqual(locateText('A😀BC', 'BC'), { start: 2, end: 4 })
  assert.equal(locateText('abc', 'zz'), null)
})

test('validates ranges against document text', () => {
  assert.equal(isValidRange('abcd', { text: 'bc', char_start: 1, char_end: 3 }), true)
  assert.equal(isValidRange('abcd', { text: 'bd', char_start: 1, char_end: 3 }), false)
  assert.equal(isValidRange('abcd', { text: 'bc' }), false)
})

test('backfills missing offsets in order', () => {
  const doc = '第一句。第二句。'
  const props = [
    { text: '第一句。', type_code: 'SF' },
    { text: '第二句。', type_code: 'SM' },
  ]
  const result = ensurePropositionOffsets(props, doc)
  assert.equal(result[0].char_start, 0)
  assert.equal(result[0].char_end, 4)
  assert.equal(result[1].char_start, 4)
  assert.equal(result[1].char_end, 8)
})

test('builds highlight segments with proposition indices', () => {
  const segments = buildHighlightSegments('abcd', [{ text: 'bc', char_start: 1, char_end: 3 }])
  assert.deepEqual(segments.map((seg) => [seg.start, seg.end, seg.text, seg.indices]), [
    [0, 1, 'a', []],
    [1, 3, 'bc', [0]],
    [3, 4, 'd', []],
  ])
})

test('overlapping highlights keep both proposition indices', () => {
  const segments = buildHighlightSegments('abcdef', [
    { text: 'bcd', char_start: 1, char_end: 4 },
    { text: 'cde', char_start: 2, char_end: 5 },
  ])
  assert.deepEqual(segments.map((seg) => [seg.start, seg.end, seg.indices]), [
    [0, 1, []], [1, 2, [0]], [2, 4, [0, 1]], [4, 5, [1]], [5, 6, []],
  ])
})

test('invalid offsets are ignored when building highlights', () => {
  const segments = buildHighlightSegments('abc', [
    { text: 'zz', char_start: 9, char_end: 12 },
    { text: 'ab', char_start: 0, char_end: 2 },
  ])
  assert.deepEqual(segments.map((seg) => [seg.start, seg.end, seg.indices]), [
    [0, 2, [1]], [2, 3, []],
  ])
})

test('empty text produces no highlight segments', () => {
  assert.deepEqual(buildHighlightSegments('', []), [])
})

test('valid offsets are preserved by ensurePropositionOffsets', () => {
  const doc = '第一句。第二句。'
  const props = [{ text: '第二句。', char_start: 4, char_end: 8 }]
  assert.deepEqual(ensurePropositionOffsets(props, doc), props)
})

test('trims whitespace and shifts offsets', () => {
  assert.deepEqual(trimRange('  ab  ', { start: 10, end: 16, text: '  ab  ' }),
    { start: 12, end: 14, text: 'ab' })
  assert.equal(trimRange('   ', { start: 0, end: 3, text: '   ' }), null)
})
