import test from 'node:test'
import assert from 'node:assert/strict'
import { isSqliChallengeComplete, markSqliLabVerified, sqliChallengeQuestions, sqliLabId, syntheticInjectionInput, syntheticLabPassword, verifySqliFix } from '../src/pages/sqliSimulation.ts'
import { emptyLearningProgress, readLearningProgress, saveLearningProgress } from '../src/pages/learningProgress.ts'

const storage = new Map()
globalThis.localStorage = {
  getItem(key) { return storage.has(key) ? storage.get(key) : null },
  setItem(key, value) { storage.set(key, String(value)) },
  removeItem(key) { storage.delete(key) },
  clear() { storage.clear() },
}

test('three correct answers unlock verification and the secure model rejects the same synthetic input', () => {
  const answers = Object.fromEntries(sqliChallengeQuestions.map((question, index) => [index, question.answer]))
  assert.equal(isSqliChallengeComplete(answers), true)
  const result = verifySqliFix()
  assert.equal(result.vulnerable.accepted, true)
  assert.equal(result.secure.accepted, false)
  assert.equal(result.passed, true)
  assert.equal(result.vulnerable.reason, 'simulated_bypass')
  assert.equal(result.secure.reason, 'rejected')
  assert.equal(syntheticInjectionInput, "student' OR '1'='1' --")
  assert.equal(syntheticLabPassword, 'synthetic-password')
})

test('incorrect or incomplete challenge answers cannot unlock verification', () => {
  assert.equal(isSqliChallengeComplete({ 0: sqliChallengeQuestions[0].answer, 1: sqliChallengeQuestions[1].answer }), false)
  assert.equal(isSqliChallengeComplete({ 0: sqliChallengeQuestions[0].answer, 1: 0, 2: sqliChallengeQuestions[2].answer }), false)
  assert.equal(markSqliLabVerified({ challengeComplete: false, correctAnswers: 3, hintsUsed: 0, fixVerified: false, hintedQuestionIds: [] }), null)
  assert.equal(markSqliLabVerified({ challengeComplete: true, correctAnswers: 2, hintsUsed: 0, fixVerified: false, hintedQuestionIds: [] }), null)
})

test('verification fails safely if the secure model unexpectedly accepts the synthetic input', () => {
  const result = verifySqliFix((mode) => ({ accepted: mode === 'vulnerable' || mode === 'secure', reason: mode === 'vulnerable' ? 'simulated_bypass' : 'training_account' }))
  assert.equal(result.vulnerable.accepted, true)
  assert.equal(result.secure.accepted, true)
  assert.equal(result.passed, false)
})

test('successful verification is persisted across reload and isolated by workspace', () => {
  storage.clear()
  const base = { ...emptyLearningProgress, interactiveLabs: { [sqliLabId]: { challengeComplete: true, hintsUsed: 1, correctAnswers: 3, fixVerified: false, hintedQuestionIds: ['0'] } } }
  const completedLab = markSqliLabVerified(base.interactiveLabs[sqliLabId])
  assert.ok(completedLab)
  const savedProgress = { ...base, interactiveLabs: { [sqliLabId]: completedLab }, completed: [sqliLabId] }
  assert.equal(saveLearningProgress('workspace-a', savedProgress), true)
  const reloaded = readLearningProgress('workspace-a')
  assert.equal(reloaded.interactiveLabs[sqliLabId].fixVerified, true)
  assert.deepEqual(reloaded.completed, [sqliLabId])
  assert.equal(readLearningProgress('workspace-b').interactiveLabs[sqliLabId], undefined)
})
