export type LearningActivity = { id: string; type: 'lesson_opened' | 'lesson_completed' | 'quiz_scored' | 'exercise_step' | 'lab_started' | 'lab_completed' | 'legacy_imported'; lessonId: string; createdAt: string; score?: number }
export type LearningProgress = {
  completed: string[]
  legacyCompletedLessons?: string[]
  bookmarks: string[]
  quizScores: Record<string, number>
  labSteps: Record<string, number>
  lastLessonId?: string
  activity?: LearningActivity[]
  interactiveLabs?: Record<string, { challengeComplete: boolean; hintsUsed: number; correctAnswers: number; fixVerified: boolean; serverFixVerified?: boolean; legacyUnverified?: boolean; hintedQuestionIds: string[]; serverAttemptId?: string; clientAttemptId?: string }>
  legacyQuizScores?: Record<string, number>
  legacyLabState?: Record<string, Record<string, unknown>>
  legacySourceId?: string
  legacyImportedAt?: string
  legacyImportPending?: boolean
  schemaVersion?: number
  syncState?: 'synced' | 'local-only'
  pendingQuizRequestIds?: Record<string, string>
}

export const LEARNING_STORAGE_PREFIX = 'vulnmate.learning.v1.'
export const emptyLearningProgress: LearningProgress = { completed: [], bookmarks: [], quizScores: {}, labSteps: {}, activity: [], interactiveLabs: {}, legacyQuizScores: {}, legacyLabState: {}, pendingQuizRequestIds: {} }

export function readLearningProgress(workspaceId: string): LearningProgress {
  try {
    const raw = localStorage.getItem(`${LEARNING_STORAGE_PREFIX}${workspaceId}`)
    if (!raw) return emptyLearningProgress
    const parsed = JSON.parse(raw) as Partial<LearningProgress>
    return {
      completed: Array.isArray(parsed.completed) ? parsed.completed : [],
      legacyCompletedLessons: Array.isArray(parsed.legacyCompletedLessons) ? parsed.legacyCompletedLessons : [],
      bookmarks: Array.isArray(parsed.bookmarks) ? parsed.bookmarks : [],
      quizScores: parsed.quizScores && typeof parsed.quizScores === 'object' ? parsed.quizScores : {},
      labSteps: parsed.labSteps && typeof parsed.labSteps === 'object' ? parsed.labSteps : {},
      lastLessonId: typeof parsed.lastLessonId === 'string' ? parsed.lastLessonId : undefined,
      activity: Array.isArray(parsed.activity) ? parsed.activity : [],
      interactiveLabs: parsed.interactiveLabs && typeof parsed.interactiveLabs === 'object' ? parsed.interactiveLabs : {},
      legacyQuizScores: parsed.legacyQuizScores && typeof parsed.legacyQuizScores === 'object' ? parsed.legacyQuizScores : {},
      legacyLabState: parsed.legacyLabState && typeof parsed.legacyLabState === 'object' ? parsed.legacyLabState : {},
      legacySourceId: typeof parsed.legacySourceId === 'string' ? parsed.legacySourceId : undefined,
      legacyImportedAt: typeof parsed.legacyImportedAt === 'string' ? parsed.legacyImportedAt : undefined,
      legacyImportPending: typeof parsed.legacyImportPending === 'boolean' ? parsed.legacyImportPending : undefined,
      schemaVersion: typeof parsed.schemaVersion === 'number' ? parsed.schemaVersion : undefined,
      syncState: parsed.syncState === 'synced' || parsed.syncState === 'local-only' ? parsed.syncState : undefined,
      pendingQuizRequestIds: parsed.pendingQuizRequestIds && typeof parsed.pendingQuizRequestIds === 'object' ? parsed.pendingQuizRequestIds : {},
    }
  } catch { return emptyLearningProgress }
}

export type PersistedLearningProgress = {
  completed_lessons: string[]; legacy_completed_lessons: string[]; bookmarks: string[]; legacy_quiz_scores: Record<string, number>
  legacy_lab_state: Record<string, Record<string, unknown>>; last_lesson_id: string | null
  lesson_activity_at: Record<string, string>
  exercise_steps: Record<string, number>
  quiz_best_scores: Record<string, number>; lab_state: Record<string, { attempt_id: string; challenge_complete: boolean; challenge_correct: number; hints_used: number; fix_verified: boolean }>
}

export function mergePersistedLearningProgress(server: PersistedLearningProgress, local: LearningProgress, activity?: LearningActivity[]): LearningProgress {
  const mergedActivity = Array.from(new Map([...(local.activity ?? []), ...(activity ?? [])].map((item) => [item.id, item])).values())
    .sort((left, right) => right.createdAt.localeCompare(left.createdAt)).slice(0, 30)
  const labSteps = { ...local.labSteps }
  for (const [exerciseId, stepCount] of Object.entries(server.exercise_steps ?? {})) labSteps[exerciseId] = Math.max(labSteps[exerciseId] ?? 0, stepCount)
  const interactiveLabs = { ...(local.interactiveLabs ?? {}) }
  for (const [labId, item] of Object.entries(server.lab_state)) {
    interactiveLabs[labId] = {
      challengeComplete: item.challenge_complete, hintsUsed: item.hints_used, correctAnswers: item.challenge_correct,
      fixVerified: item.fix_verified, serverFixVerified: item.fix_verified,
      hintedQuestionIds: interactiveLabs[labId]?.hintedQuestionIds ?? [], serverAttemptId: item.attempt_id,
    }
  }
  for (const labId of Object.keys(server.legacy_lab_state ?? {})) {
    if (server.lab_state[labId]) continue
    const old = interactiveLabs[labId] ?? { challengeComplete: false, hintsUsed: 0, correctAnswers: 0, fixVerified: false, hintedQuestionIds: [] }
    interactiveLabs[labId] = { ...old, fixVerified: false, serverFixVerified: false, legacyUnverified: true, challengeComplete: false, correctAnswers: 0 }
  }
  const legacyCompletedSet = new Set(server.legacy_completed_lessons ?? [])
  const activeLocalCompleted = local.completed.filter((item) => !legacyCompletedSet.has(item))
  const localOnly = activeLocalCompleted.some((item) => !server.completed_lessons.includes(item)) ||
    local.bookmarks.some((item) => !server.bookmarks.includes(item)) ||
    Object.keys(local.interactiveLabs ?? {}).some((labId) => !server.lab_state[labId]) ||
    Object.keys(local.quizScores ?? {}).some((quizId) => server.quiz_best_scores[quizId] === undefined) ||
    Object.keys(local.legacyQuizScores ?? {}).some((quizId) => server.legacy_quiz_scores[quizId] === undefined) ||
    Object.keys(local.legacyLabState ?? {}).some((labId) => server.legacy_lab_state[labId] === undefined) ||
    Object.entries(local.labSteps).some(([exerciseId, count]) => (server.exercise_steps?.[exerciseId] ?? 0) < count) ||
    Boolean(local.lastLessonId && local.lastLessonId !== server.last_lesson_id) ||
    (local.legacyImportPending === true && Object.keys(local.activity ?? {}).length > 0 && Object.keys(server.lesson_activity_at ?? {}).length === 0) ||
    (local.legacyImportPending === true && (local.activity ?? []).some((item) => !(activity ?? []).some((serverItem) => serverItem.id === item.id)))
  return {
    ...local,
    completed: Array.from(new Set([...server.completed_lessons, ...activeLocalCompleted])),
    legacyCompletedLessons: Array.from(new Set([...(local.legacyCompletedLessons ?? []), ...(server.legacy_completed_lessons ?? [])])),
    labSteps,
    bookmarks: Array.from(new Set([...server.bookmarks, ...local.bookmarks])),
    quizScores: { ...server.quiz_best_scores },
    legacyQuizScores: { ...(local.legacyQuizScores ?? {}), ...local.quizScores, ...server.legacy_quiz_scores },
    legacyLabState: { ...(local.legacyLabState ?? {}), ...server.legacy_lab_state },
    lastLessonId: server.last_lesson_id ?? local.lastLessonId,
    activity: mergedActivity,
    interactiveLabs,
    syncState: localOnly ? 'local-only' : 'synced',
  }
}

export function hasRecoverableLearningProgress(progress: LearningProgress): boolean {
  return progress.completed.length > 0 || (progress.legacyCompletedLessons?.length ?? 0) > 0 || progress.bookmarks.length > 0 || Object.keys(progress.quizScores).length > 0 ||
    Object.keys(progress.legacyQuizScores ?? {}).length > 0 || Object.keys(progress.labSteps).length > 0 ||
    Object.keys(progress.interactiveLabs ?? {}).length > 0 || (progress.activity?.length ?? 0) > 0
}

export function getLegacySourceId(progress: LearningProgress): string {
  if (progress.legacySourceId) return progress.legacySourceId
  if (typeof crypto !== 'undefined' && 'randomUUID' in crypto) return crypto.randomUUID()
  const bytes = new Uint8Array(16)
  globalThis.crypto.getRandomValues(bytes)
  bytes[6] = (bytes[6] & 0x0f) | 0x40
  bytes[8] = (bytes[8] & 0x3f) | 0x80
  const hex = Array.from(bytes, (value) => value.toString(16).padStart(2, '0')).join('')
  return `${hex.slice(0, 8)}-${hex.slice(8, 12)}-${hex.slice(12, 16)}-${hex.slice(16, 20)}-${hex.slice(20)}`
}

export function buildLegacyImportPayload(progress: LearningProgress, sourceId: string) {
  const lessonActivityAt: Record<string, string> = {}
  for (const event of progress.activity ?? []) {
    if (event.lessonId && (!lessonActivityAt[event.lessonId] || event.createdAt > lessonActivityAt[event.lessonId])) lessonActivityAt[event.lessonId] = event.createdAt
  }
  const labState = Object.fromEntries(Object.entries(progress.interactiveLabs ?? {}).map(([id, item]) => [id, {
    challengeComplete: item.challengeComplete, hintsUsed: item.hintsUsed, correctAnswers: item.correctAnswers,
    fixVerified: item.fixVerified, hintedQuestionIds: item.hintedQuestionIds,
  }]))
  return {
    source_id: sourceId,
    completed_lessons: [...new Set([...progress.completed, ...(progress.legacyCompletedLessons ?? [])])],
    bookmarks: progress.bookmarks,
    quiz_scores: { ...(progress.legacyQuizScores ?? {}), ...progress.quizScores },
    lab_state: { ...(progress.legacyLabState ?? {}), ...labState },
    exercise_steps: progress.labSteps,
    lesson_activity_at: lessonActivityAt,
  }
}

export function saveLearningProgress(workspaceId: string, progress: LearningProgress): boolean {
  try { localStorage.setItem(`${LEARNING_STORAGE_PREFIX}${workspaceId}`, JSON.stringify(progress)); return true }
  catch { return false }
}

export function addLearningActivity(progress: LearningProgress, event: Omit<LearningActivity, 'id' | 'createdAt'>): LearningActivity[] {
  const id = typeof crypto !== 'undefined' && 'randomUUID' in crypto ? crypto.randomUUID() : `${Date.now()}-${Math.random().toString(36).slice(2)}`
  return [{ ...event, id, createdAt: new Date().toISOString() }, ...(progress.activity ?? [])].slice(0, 30)
}
