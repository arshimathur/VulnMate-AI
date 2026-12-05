import test from 'node:test'
import assert from 'node:assert/strict'
import {
  buildLegacyImportPayload,
  getLegacySourceId,
  hasRecoverableLearningProgress,
  mergePersistedLearningProgress,
} from '../src/pages/learningProgress.ts'
import { evaluateGuidedLab, guidedLabs, scoreGuidedAnswers } from '../src/pages/guidedLabContent.ts'

const serverProgress = {
  completed_lessons: ['intro-cybersecurity'],
  legacy_completed_lessons: [],
  bookmarks: ['injection'],
  legacy_quiz_scores: {},
  legacy_lab_state: {},
  exercise_steps: {},
  last_lesson_id: 'intro-cybersecurity',
  quiz_best_scores: { injection: 100 },
  lab_state: {},
}

test('server progress merges with local recovery state without erasing either side', () => {
  const local = {
    completed: ['http-https'], bookmarks: ['access-control'], quizScores: { access: 0 },
    legacyCompletedLessons: [], labSteps: { injection: 2 }, activity: [{ id: 'old-activity', type: 'lesson_opened', lessonId: 'http-https', createdAt: '2026-01-01T00:00:00Z' }], interactiveLabs: {},
  }
  const merged = mergePersistedLearningProgress(serverProgress, local)
  assert.deepEqual(new Set(merged.completed), new Set(['intro-cybersecurity', 'http-https']))
  assert.deepEqual(new Set(merged.bookmarks), new Set(['injection', 'access-control']))
  assert.deepEqual(merged.quizScores, { injection: 100 })
  assert.equal(merged.legacyQuizScores.access, 0)
  assert.equal(merged.activity?.[0]?.id, 'old-activity')
  assert.equal(merged.labSteps.injection, 2)
  assert.equal(merged.syncState, 'local-only')
})

test('legacy import contains only allowlisted progress metadata, never answer or form content', () => {
  const sourceId = getLegacySourceId({})
  const payload = buildLegacyImportPayload({
    completed: ['intro-cybersecurity'], bookmarks: ['injection'], quizScores: { injection: 100 },
    labSteps: {}, activity: [],
    interactiveLabs: { 'lab-sql-injection': { challengeComplete: true, hintsUsed: 1, correctAnswers: 3,
      fixVerified: true, hintedQuestionIds: ['0'], formValue: 'private input must not be sent' } },
  }, sourceId)
  assert.match(sourceId, /^[0-9a-f-]{36}$/i)
  assert.deepEqual(payload.lab_state['lab-sql-injection'], {
    challengeComplete: true, hintsUsed: 1, correctAnswers: 3, fixVerified: true, hintedQuestionIds: ['0'],
  })
  assert.equal(Object.hasOwn(payload, 'activities'), false)
  assert.deepEqual(payload.exercise_steps, {})
  assert.equal(JSON.stringify(payload).includes('private input'), false)
})

test('empty legacy progress is not presented as recoverable', () => {
  assert.equal(hasRecoverableLearningProgress({ completed: [], bookmarks: [], quizScores: {}, labSteps: {}, activity: [], interactiveLabs: {} }), false)
})

test('imported legacy lab completion is retained as unverified history, not server-verified completion', () => {
  const server = { ...serverProgress, completed_lessons: [], legacy_completed_lessons: ['lab-sql-injection'], legacy_lab_state: { 'lab-sql-injection': { fixVerified: true, correctAnswers: 3 } } }
  const local = { completed: ['lab-sql-injection'], bookmarks: [], quizScores: {}, labSteps: {}, activity: [],
    interactiveLabs: { 'lab-sql-injection': { challengeComplete: true, hintsUsed: 0, correctAnswers: 3, fixVerified: true, hintedQuestionIds: [] } } }
  const merged = mergePersistedLearningProgress(server, local)
  assert.equal(merged.completed.includes('lab-sql-injection'), false)
  assert.deepEqual(merged.legacyCompletedLessons, ['lab-sql-injection'])
  assert.equal(merged.interactiveLabs?.['lab-sql-injection'].fixVerified, false)
  assert.equal(merged.interactiveLabs?.['lab-sql-injection'].legacyUnverified, true)
})

test('XSS, CSRF, and IDOR guided simulations have complete deterministic challenge and verification loops', () => {
  for (const labId of Object.keys(guidedLabs)) {
    const answers = Object.fromEntries(guidedLabs[labId].questions.map((question, index) => [index, question.answer]))
    assert.equal(scoreGuidedAnswers(labId, answers), 3)
    assert.equal(evaluateGuidedLab(labId).passed, true)
    assert.equal(scoreGuidedAnswers(labId, { ...answers, 1: (answers[1] + 1) % 3 }), 2)
  }
})
