import test from 'node:test'
import assert from 'node:assert/strict'
import { GM_SUBTYPES, LABELS, RELATIONS, REL_NAMES, SM_SUBTYPES, TAXONOMY_VERSION } from '../src/constants/taxonomy.ts'

test('taxonomy version and element codes match v1.2', () => {
  assert.equal(TAXONOMY_VERSION, 'v1.2')
  assert.deepEqual(LABELS.map((item) => item.code), [
    'SF', 'GF', 'SM', 'GM', 'IS', 'AS', 'SS', 'JG', 'JD', 'Non-O',
  ])
})

test('GM has five subtypes and SM exposes SM-C', () => {
  assert.deepEqual(GM_SUBTYPES.map((item) => item.code), ['GM-L', 'GM-I', 'GM-U', 'GM-M', 'GM-O'])
  assert.deepEqual(SM_SUBTYPES.map((item) => item.code), ['SM-C'])
})

test('relation names and codes match v1.2', () => {
  assert.deepEqual(RELATIONS.map((item) => item.code), ['S', 'A', 'J', 'M', 'I'])
  assert.deepEqual(REL_NAMES, { S: '支持', A: '反对', J: '组合', M: '匹配', I: '同一' })
})
