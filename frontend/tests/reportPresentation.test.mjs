import assert from 'node:assert/strict'
import test from 'node:test'
import { getRemediationDisplay } from '../src/services/reportPresentation.ts'

test('report preview maps saved remediation notes separately from guidance', () => {
  assert.deepEqual(getRemediationDisplay({
    remediation_notes: 'Applied parameterized queries and added a regression test.',
    remediation: 'Use parameterized queries for database access.',
  }), {
    notes: 'Applied parameterized queries and added a regression test.',
    guidance: 'Use parameterized queries for database access.',
  })
})

test('report preview shows Not provided only for absent remediation values', () => {
  assert.deepEqual(getRemediationDisplay({ remediation_notes: null, remediation: '' }), {
    notes: 'Not provided',
    guidance: 'Not provided',
  })
  assert.deepEqual(getRemediationDisplay({ remediation_notes: '  ', remediation: null }), {
    notes: 'Not provided',
    guidance: 'Not provided',
  })
})
