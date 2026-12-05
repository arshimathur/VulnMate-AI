import { useEffect, useMemo, useState } from 'react'
import { ArrowLeft, ArrowRight, Bookmark, BookOpen, Bot, Check, CheckCircle2, ChevronDown, ChevronRight, Clock3, GraduationCap, RotateCcw, Search, ShieldAlert, Sparkles } from 'lucide-react'
import { CurriculumLesson, CurriculumLevel, curriculum, curriculumProgress, lessonComplete, lessonIndex, lessonProgressKey, levelStats, moduleIndex } from './learningCurriculum'
import { LearningModule, learningModules } from './learningContent'
import { addLearningActivity, emptyLearningProgress, LearningProgress, readLearningProgress, saveLearningProgress } from './learningProgress'
import { SqlInjectionLab } from './SqlInjectionLab'
import { GuidedSecurityLab } from './GuidedSecurityLab'
import { GuidedLabId } from './guidedLabContent'
import { completeLearningLesson, getLearningActivity, getLearningProgress, importLegacyLearningProgress, listLearningQuizHistory, recordLearningAccess, startLearningLab, submitLearningQuiz, updateLearningBookmarks, updateLearningExerciseProgress, updateLearningLab, LearningProgressResponse } from '../services/api'
import { buildLegacyImportPayload, getLegacySourceId, hasRecoverableLearningProgress, mergePersistedLearningProgress } from './learningProgress'

type LearningCenterPageProps = { workspaceId: string; startLessonId?: string | null; onStartLessonHandled: () => void; onAskMentor: (prompt: string) => void }
type Path = 'beginner' | 'advanced'
const allLessons = curriculum.flatMap((level) => level.lessons.map((lesson) => ({ level, lesson })))

export function LearningCenterPage({ workspaceId, startLessonId, onStartLessonHandled, onAskMentor }: LearningCenterPageProps) {
  const [progress, setProgress] = useState<LearningProgress>(() => readLearningProgress(workspaceId))
  const currentLevel = curriculum.find((level) => levelStats(level, progress.completed, progress.labSteps).status !== 'Completed') ?? curriculum[curriculum.length - 1]
  const [selectedLevelId, setSelectedLevelId] = useState(currentLevel.id)
  const [selectedLessonId, setSelectedLessonId] = useState<string | null>(null)
  const [standaloneModuleId, setStandaloneModuleId] = useState<string | null>(null)
  const [view, setView] = useState<'roadmap' | 'library'>('roadmap')
  const [path, setPath] = useState<Path>('beginner')
  const [query, setQuery] = useState('')
  const [category, setCategory] = useState('all')
  const [bookmarksOnly, setBookmarksOnly] = useState(false)
  const [quizChoice, setQuizChoice] = useState<number | null>(null)
  const [quizSubmitted, setQuizSubmitted] = useState(false)
  const [persistenceError, setPersistenceError] = useState(false)
  const [syncState, setSyncState] = useState<'loading' | 'syncing' | 'synced' | 'local-only'>('loading')
  const [syncMessage, setSyncMessage] = useState('Loading account learning progress…')
  const [legacyImportAvailable, setLegacyImportAvailable] = useState(false)
  const [legacyImportBusy, setLegacyImportBusy] = useState(false)
  const [topicPerformance, setTopicPerformance] = useState<Array<{ topic_id: string; attempt_count: number; best_score: number; latest_score: number }>>([])

  useEffect(() => {
    let active = true
    let local = readLearningProgress(workspaceId)
    const hadLegacyStorage = local.schemaVersion === undefined && hasRecoverableLearningProgress(local) && !local.legacyImportedAt
    if (hadLegacyStorage && !local.legacyImportPending) { local = { ...local, legacyImportPending: true }; saveLearningProgress(workspaceId, local); setProgress(local) }
    Promise.all([getLearningProgress(), getLearningActivity(), listLearningQuizHistory()]).then(([remote, events, history]) => {
      if (!active) return
      const latestLocal = readLearningProgress(workspaceId)
      const activity = events.map((event) => ({ id: event.id, type: event.event_type as NonNullable<LearningProgress['activity']>[number]['type'], lessonId: event.lesson_id ?? '', createdAt: event.occurred_at, score: event.score ?? undefined }))
      const merged = mergePersistedLearningProgress(remote, latestLocal, activity)
      saveLearningProgress(workspaceId, merged)
      setProgress(merged)
      setTopicPerformance(history.performance)
      setLegacyImportAvailable(Boolean(local.legacyImportPending) && hasRecoverableLearningProgress(local) && !local.legacyImportedAt)
      setSyncState(merged.syncState === 'local-only' ? 'local-only' : 'synced')
      setSyncMessage(merged.syncState === 'local-only' ? 'Server progress loaded. This device also has older local progress that has not been imported.' : 'Learning progress is synchronized with your account.')
    }).catch(() => {
      if (!active) return
      setSyncState('local-only')
      setSyncMessage('The learning service is unavailable. Progress remains saved locally on this device; server sync is unconfirmed.')
      setLegacyImportAvailable(Boolean(local.legacyImportPending) && hasRecoverableLearningProgress(local) && !local.legacyImportedAt)
    })
    return () => { active = false }
  }, [workspaceId])

  function persist(next: LearningProgress, preserveImportId = false) {
    if (next.legacySourceId && !preserveImportId) next = { ...next, legacySourceId: undefined }
    next = { ...next, schemaVersion: 2 }
    setProgress(next)
    setPersistenceError(!saveLearningProgress(workspaceId, next))
  }
  function acceptServerProgress(remote: LearningProgressResponse) {
    const latestLocal = readLearningProgress(workspaceId)
    const merged = mergePersistedLearningProgress(remote, latestLocal)
    saveLearningProgress(workspaceId, merged)
    setProgress(merged)
    setSyncState(merged.syncState === 'local-only' ? 'local-only' : 'synced')
    setSyncMessage(merged.syncState === 'local-only' ? 'Server accepted this change. Other local progress still needs an explicit import.' : 'Learning progress synchronized.')
  }
  function recordStart(lessonId: string) {
    const canonicalLessonId = lessonIndex.get(lessonId)?.lesson.moduleId ?? lessonId
    const next = { ...progress, lastLessonId: canonicalLessonId, activity: addLearningActivity(progress, { type: 'lesson_opened', lessonId }) }
    persist(next)
    const eventId = next.activity?.[0]?.id
    if (!eventId) return
    setSyncState('syncing'); setSyncMessage('Saving lesson activity…')
    void recordLearningAccess(canonicalLessonId, eventId).then(acceptServerProgress).catch(() => { setSyncState('local-only'); setSyncMessage('Lesson activity is saved on this device; server sync is unconfirmed.') })
  }
  function openLesson(lessonId: string) {
    const record = lessonIndex.get(lessonId)
    if (!record) return
    setSelectedLevelId(record.level.id); setSelectedLessonId(lessonId); setStandaloneModuleId(null); setQuizChoice(null); setQuizSubmitted(false); setView('roadmap'); recordStart(lessonId)
  }
  function openModule(moduleId: string) {
    setStandaloneModuleId(moduleId); setSelectedLessonId(null); setQuizChoice(null); setQuizSubmitted(false); setView('library'); recordStart(moduleId)
  }
  useEffect(() => {
    if (!startLessonId) return
    openLesson(startLessonId)
    onStartLessonHandled()
    // The start target is intentionally consumed once by the app shell.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [startLessonId])

  const selectedRecord = selectedLessonId ? lessonIndex.get(selectedLessonId) ?? null : null
  const selectedModule = standaloneModuleId ? moduleIndex.get(standaloneModuleId) ?? null : selectedRecord?.lesson.moduleId ? moduleIndex.get(selectedRecord.lesson.moduleId) ?? null : null
  const levels = curriculum.map((level) => ({ level, ...levelStats(level, progress.completed, progress.labSteps) }))
  const overall = curriculumProgress(progress.completed, progress.labSteps)
  const overallCompleted = overall.completed
  const totalLessons = overall.total
  const overallPercent = overall.percent
  const categories = useMemo(() => Array.from(new Set(learningModules.map((module) => module.category))), [])
  const filteredModules = learningModules.filter((module) => {
    const searchText = `${module.code} ${module.title} ${module.category} ${module.cwes.join(' ')} ${module.summary}`.toLowerCase()
    return (!query.trim() || searchText.includes(query.trim().toLowerCase())) && (category === 'all' || module.category === category) && (!bookmarksOnly || progress.bookmarks.includes(module.id))
  })
  const selectedIndex = selectedLessonId ? allLessons.findIndex(({ lesson }) => lesson.id === selectedLessonId) : -1
  const previousLesson = selectedIndex > 0 ? allLessons[selectedIndex - 1] : null
  const nextLesson = selectedIndex >= 0 && selectedIndex < allLessons.length - 1 ? allLessons[selectedIndex + 1] : null

  function toggleBookmark(moduleId: string) {
    const bookmarks = progress.bookmarks.includes(moduleId) ? progress.bookmarks.filter((id) => id !== moduleId) : [...progress.bookmarks, moduleId]
    persist({ ...progress, bookmarks })
    setSyncState('syncing'); setSyncMessage('Saving bookmarks…')
    void updateLearningBookmarks(bookmarks).then(acceptServerProgress).catch(() => { setSyncState('local-only'); setSyncMessage('Bookmarks are saved on this device; server sync is unconfirmed.') })
  }
  function complete(lesson: CurriculumLesson) {
    const key = lessonProgressKey(lesson)
    if (progress.completed.includes(key)) return
    persist({ ...progress, completed: [...progress.completed, key], activity: addLearningActivity(progress, { type: 'lesson_completed', lessonId: lesson.id }) })
    setSyncState('syncing'); setSyncMessage('Saving lesson completion…')
    void completeLearningLesson(key).then(acceptServerProgress).catch(() => { setSyncState('local-only'); setSyncMessage('Lesson completion is saved locally; server confirmation is still pending.') })
  }
  function completeStandaloneModule(moduleId: string) {
    if (progress.completed.includes(moduleId)) return
    persist({ ...progress, completed: [...progress.completed, moduleId], activity: addLearningActivity(progress, { type: 'lesson_completed', lessonId: moduleId }) })
    setSyncState('syncing'); setSyncMessage('Saving lesson completion…')
    void completeLearningLesson(moduleId).then(acceptServerProgress).catch(() => { setSyncState('local-only'); setSyncMessage('Lesson completion is saved locally; server confirmation is still pending.') })
  }
  async function saveQuiz(module: LearningModule, lessonId: string) {
    if (quizChoice === null) return
    await submitQuizAttempt(module.id, module.id, lessonId, [quizChoice], quizChoice === module.quiz.answer ? 100 : 0)
    setQuizSubmitted(true)
  }
  async function submitQuizAttempt(quizId: string, scoreKey: string, lessonId: string, selectedOptions: number[], localScore: number) {
    const requestId = progress.pendingQuizRequestIds?.[quizId] ?? newUuid()
    const pending = { ...progress, pendingQuizRequestIds: { ...progress.pendingQuizRequestIds, [quizId]: requestId } }
    persist(pending)
    setSyncState('syncing'); setSyncMessage('Submitting answers for server-side scoring…')
    try {
      const result = await submitLearningQuiz(quizId, requestId, selectedOptions)
      const current = readLearningProgress(workspaceId)
      const pendingQuizRequestIds = { ...(current.pendingQuizRequestIds ?? {}) }; delete pendingQuizRequestIds[quizId]
      persist({ ...current, pendingQuizRequestIds, quizScores: { ...current.quizScores, [scoreKey]: result.score }, activity: addLearningActivity(current, { type: 'quiz_scored', lessonId, score: result.score }) })
      void listLearningQuizHistory().then((history) => setTopicPerformance(history.performance)).catch(() => undefined)
      setSyncState('synced'); setSyncMessage(`Server scored this attempt ${result.correct_answers}/${result.total_questions} (${result.score}%).`)
    } catch {
      const current = readLearningProgress(workspaceId)
      persist({ ...current, quizScores: { ...current.quizScores, [scoreKey]: localScore }, activity: addLearningActivity(current, { type: 'quiz_scored', lessonId, score: localScore }), syncState: 'local-only' })
      setSyncState('local-only'); setSyncMessage('Quiz score is a local estimate only. The server has not confirmed a scored attempt; retry with the same request ID when online.')
    }
  }
  function advanceExercise(key: string, lessonId: string, count: number) {
    const step = Math.min(count, (progress.labSteps[key] ?? 0) + 1)
    persist({ ...progress, labSteps: { ...progress.labSteps, [key]: step }, activity: addLearningActivity(progress, { type: 'exercise_step', lessonId }) })
    setSyncState('syncing'); setSyncMessage('Saving guided exercise progress…')
    void updateLearningExerciseProgress(key, step).then(acceptServerProgress).catch(() => { setSyncState('local-only'); setSyncMessage('Exercise progress is saved on this device; account sync is unconfirmed.') })
  }
  async function importExistingProgress() {
    if (!window.confirm('Import this browser’s existing workspace learning progress into the currently signed-in account? Older browser progress was workspace-keyed and may not identify which account created it. The server will merge it with your existing progress; old browser data will remain as a recovery copy.')) return
    const sourceId = getLegacySourceId(progress)
    const snapshot = { ...progress, legacySourceId: sourceId }
    persist(snapshot, true); setLegacyImportBusy(true); setSyncState('syncing'); setSyncMessage('Importing this device’s progress…')
    try {
      const remote = await importLegacyLearningProgress(buildLegacyImportPayload(snapshot, sourceId))
      const merged = mergePersistedLearningProgress(remote, readLearningProgress(workspaceId))
      const saved = { ...merged, legacyImportedAt: new Date().toISOString(), legacyImportPending: false, legacySourceId: undefined, syncState: 'synced' as const, schemaVersion: 2 }
      saveLearningProgress(workspaceId, saved); setProgress(saved); setLegacyImportAvailable(false)
      setSyncState('synced'); setSyncMessage('Existing progress was merged into your account. The browser recovery copy was kept.')
    } catch {
      setSyncState('local-only'); setSyncMessage('Import was not confirmed. Your original browser progress remains available; retrying uses the same import identifier.')
    } finally { setLegacyImportBusy(false) }
  }
  function resetProgress() {
    if (window.confirm('Clear this device’s learning cache? Account-synchronized progress will remain on the server and may return after refresh.')) {
      persist(emptyLearningProgress); setSyncState('local-only'); setSyncMessage('The local cache was cleared. Account progress still exists on the server and will reload after refresh.')
    }
  }
  async function saveReflectionQuiz(lessonId: string, answer: number) {
    await submitQuizAttempt(`reflection:${lessonId}`, `reflection:${lessonId}`, lessonId, [answer], answer === 0 ? 100 : 0)
  }
  async function syncLearningLab(labId: string, input: { selected_options?: number[]; hinted_question_ids: number[]; verify_fix: boolean }): Promise<boolean> {
    try {
      let current = readLearningProgress(workspaceId)
      let localLab = current.interactiveLabs?.[labId] ?? { challengeComplete: false, hintsUsed: 0, correctAnswers: 0, fixVerified: false, hintedQuestionIds: [] }
      let attemptId = localLab.serverAttemptId
      if (!attemptId) {
        const clientAttemptId = localLab.clientAttemptId ?? newUuid()
        localLab = { ...localLab, clientAttemptId }
        current = { ...current, interactiveLabs: { ...current.interactiveLabs, [labId]: localLab } }
        persist(current)
        const started = await startLearningLab(labId, clientAttemptId)
        attemptId = started.attempt_id
        localLab = { ...localLab, serverAttemptId: attemptId }
        current = { ...current, interactiveLabs: { ...current.interactiveLabs, [labId]: localLab } }
        persist(current)
      }
      if (!attemptId) return false
      await updateLearningLab(labId, attemptId, input)
      const remote = await getLearningProgress()
      acceptServerProgress(remote)
      setSyncState('synced'); setSyncMessage('Lab challenge state synchronized to your account.')
      return true
    } catch {
      setSyncState('local-only'); setSyncMessage('Lab progress is saved on this device; account sync is unconfirmed. Repeat the challenge while online to retry safely.')
      return false
    }
  }

  return <div className="page-content learning-page premium-learning-page">
    <div className="page-heading-row"><div><p className="eyebrow">LEARN SECURITY BY DESIGN</p><h1>Learning Center</h1><p>Follow the roadmap or explore the OWASP modules directly.</p></div><a className="secondary-button" href="https://top10.owasp.org/2025/" target="_blank" rel="noreferrer">OWASP Top 10:2025 <ArrowRight size={14}/></a></div>
    <div className="education-notice"><span><ShieldAlert size={17}/></span><div><b>Learning simulations only</b><p>Lessons and exercises use synthetic scenarios. They do not test a real application, contact targets, or generate vulnerability findings.</p></div></div>
    <section className={`learning-sync-status ${syncState}`} role="status"><span className="sync-status-dot"/><div><b>{syncState === 'synced' ? 'Account synchronized' : syncState === 'syncing' || syncState === 'loading' ? 'Sync status' : 'Local-only progress'}</b><small>{syncMessage}</small></div>{(legacyImportAvailable || (syncState === 'local-only' && hasRecoverableLearningProgress(progress))) && <button className="secondary-button" onClick={() => void importExistingProgress()} disabled={legacyImportBusy || syncState === 'loading'}>{legacyImportBusy ? 'Synchronizing…' : legacyImportAvailable ? 'Import existing device progress' : 'Retry local progress sync'}</button>}</section>
    <section className="learning-progress panel"><div className="learning-progress-icon"><GraduationCap size={19}/></div><div className="learning-progress-copy"><b>Course progress</b><span>Account progress is synchronized for the selected workspace</span><div className="learning-progress-track"><i style={{width:`${overallPercent}%`}}/></div></div><strong>{overallPercent}%</strong><div className="learning-progress-detail">{overallCompleted} of {totalLessons} roadmap lessons complete · current level {currentLevel.number}</div><button className="text-button" onClick={resetProgress}><RotateCcw size={13}/> Clear local cache</button></section>
    <section className="learning-insights-grid"><article className="panel learning-insight-card"><div className="panel-heading"><div><h3>Topic-wise quiz performance</h3><p>Server-scored attempts only</p></div><GraduationCap size={16}/></div>{topicPerformance.length ? <div className="learning-topic-list">{topicPerformance.map((item) => <div className="learning-topic-row" key={item.topic_id}><span>{topicLabel(item.topic_id)}</span><b>Best {item.best_score}%</b><small>{item.attempt_count} attempts · latest {item.latest_score}%</small></div>)}</div> : <div className="learning-activity-empty"><b>No server-scored quiz attempts yet</b><span>Complete a knowledge check while connected to see topic performance here.</span></div>}</article><article className="panel learning-insight-card"><div className="panel-heading"><div><h3>Recent learning history</h3><p>Account activity for this workspace</p></div><BookOpen size={16}/></div>{(progress.activity ?? []).length ? <div className="learning-topic-list">{(progress.activity ?? []).slice(0,5).map((event) => <div className="learning-topic-row" key={event.id}><span>{activityTypeLabel(event.type)}</span><b>{event.lessonId ? learningTitle(event.lessonId) : 'Learning progress'}</b><small>{new Date(event.createdAt).toLocaleString()}</small></div>)}</div> : <div className="learning-activity-empty"><b>No learning activity yet</b><span>Open a lesson, submit a quiz, or complete a guided exercise.</span></div>}</article></section>
    {persistenceError && <p className="feedback-error" role="alert">Browser storage is unavailable. Progress will remain only until this page is closed.</p>}
    <div className="learning-view-tabs"><button className={view === 'roadmap' ? 'selected' : ''} onClick={() => { setView('roadmap'); setStandaloneModuleId(null); setSelectedLessonId(null) }}>Six-level roadmap</button><button className={view === 'library' ? 'selected' : ''} onClick={() => { setView('library'); setSelectedLessonId(null); setStandaloneModuleId(null) }}>OWASP module library</button><div className="learning-path-switch"><span>Explanation style</span><button className={path === 'beginner' ? 'selected' : ''} onClick={() => setPath('beginner')}>Beginner</button><button className={path === 'advanced' ? 'selected' : ''} onClick={() => setPath('advanced')}>Advanced</button></div></div>
    {selectedRecord?.lesson.id === 'lab-sql-injection' ? <SqlInjectionLab progress={progress} onSave={persist} onBack={() => setSelectedLessonId(null)} onAskMentor={onAskMentor} onServerUpdate={(input) => syncLearningLab('lab-sql-injection', input)} /> : selectedRecord && ['lab-xss', 'lab-csrf', 'lab-idor'].includes(selectedRecord.lesson.id) ? <GuidedSecurityLab labId={selectedRecord.lesson.id as GuidedLabId} progress={progress} onSave={persist} onBack={() => setSelectedLessonId(null)} onAskMentor={onAskMentor} onServerUpdate={syncLearningLab} /> : selectedModule ? <ModuleLessonDetail module={selectedModule} path={path} progress={progress} lessonId={selectedRecord?.lesson.id ?? selectedModule.id} position={selectedRecord ? { level: selectedRecord.level, index: selectedRecord.level.lessons.findIndex((lesson) => lesson.id === selectedRecord.lesson.id), total: selectedRecord.level.lessons.length, previousLesson, nextLesson } : undefined} quizChoice={quizChoice} quizSubmitted={quizSubmitted} onBack={() => { setSelectedLessonId(null); setStandaloneModuleId(null) }} onPrevious={previousLesson ? () => openLesson(previousLesson.lesson.id) : undefined} onNext={nextLesson ? () => openLesson(nextLesson.lesson.id) : undefined} onBookmark={() => toggleBookmark(selectedModule.id)} onQuizChoice={setQuizChoice} onQuizSubmit={() => saveQuiz(selectedModule, selectedRecord?.lesson.id ?? selectedModule.id)} onQuizRetry={() => { setQuizChoice(null); setQuizSubmitted(false) }} onComplete={() => selectedRecord?.lesson.kind === 'lab' ? undefined : selectedRecord ? complete(selectedRecord.lesson) : completeStandaloneModule(selectedModule.id)} completed={selectedRecord ? lessonComplete(selectedRecord.lesson, progress.completed, progress.labSteps) : progress.completed.includes(selectedModule.id)} onLabAdvance={() => advanceExercise(selectedModule.id, selectedRecord?.lesson.id ?? selectedModule.id, selectedModule.lab.steps.length)} onAskMentor={onAskMentor} onOpenLesson={openLesson} /> : selectedRecord ? <CurriculumLessonDetail record={selectedRecord} path={path} progress={progress} onScoreReflection={saveReflectionQuiz} position={{ index: selectedRecord.level.lessons.findIndex((lesson) => lesson.id === selectedRecord.lesson.id), total: selectedRecord.level.lessons.length, previousLesson, nextLesson }} onBack={() => setSelectedLessonId(null)} onPrevious={previousLesson ? () => openLesson(previousLesson.lesson.id) : undefined} onNext={nextLesson ? () => openLesson(nextLesson.lesson.id) : undefined} onComplete={() => complete(selectedRecord.lesson)} onAdvanceExercise={() => advanceExercise(selectedRecord.lesson.id, selectedRecord.lesson.id, selectedRecord.lesson.exerciseSteps?.length ?? 0)} onAskMentor={onAskMentor} onOpenLesson={openLesson} /> : view === 'roadmap' ? <RoadmapView levels={levels} currentLevelId={currentLevel.id} selectedLevelId={selectedLevelId} progress={progress} path={path} onSelectLevel={(id) => setSelectedLevelId(id)} onOpenLesson={openLesson} /> : <ModuleLibrary modules={filteredModules} query={query} category={category} categories={categories} bookmarks={progress.bookmarks} completed={progress.completed} quizScores={progress.quizScores} bookmarksOnly={bookmarksOnly} onQuery={setQuery} onCategory={setCategory} onToggleBookmarks={() => setBookmarksOnly((value) => !value)} onOpen={openModule} onBookmark={toggleBookmark} />}
    <p className="learning-content-note">Curriculum follows OWASP Top 10:2025. CWE identifiers support further study; these lessons are educational material, not a compliance checklist.</p>
  </div>
}

function RoadmapView({ levels, currentLevelId, selectedLevelId, progress, path, onSelectLevel, onOpenLesson }: { levels: Array<{ level: CurriculumLevel; completed: number; total: number; percent: number; status: string }>; currentLevelId: string; selectedLevelId: string; progress: LearningProgress; path: Path; onSelectLevel: (id: string) => void; onOpenLesson: (id: string) => void }) {
  const selected = levels.find((item) => item.level.id === selectedLevelId) ?? levels[0]
  return <section className="roadmap-experience"><div className="roadmap-heading"><div><p className="eyebrow">SIX-LEVEL CURRICULUM</p><h2>Your Learning Journey</h2><p>Prerequisites are recommendations only. All learning content stays accessible.</p></div></div><div className="roadmap-layout"><div className="roadmap-level-stack">{levels.map((item, index) => <button type="button" className={`roadmap-level-card ${item.level.id === selectedLevelId ? 'selected' : ''} ${item.level.id === currentLevelId ? 'current' : ''} ${item.status === 'Completed' ? 'done' : ''}`} key={item.level.id} onClick={() => onSelectLevel(item.level.id)}><span className="roadmap-node">{item.status === 'Completed' ? <CheckCircle2 size={16}/> : item.level.number}</span><div className="roadmap-level-card-main"><div className="roadmap-level-card-title"><span>LEVEL {item.level.number}</span><b>{item.level.title}</b><small className={`roadmap-status ${item.status.toLowerCase().replace(' ', '-')}`}>{item.status}</small></div><p>{item.level.description}</p><div className="roadmap-progress-row"><span>{item.completed} of {item.total} lessons</span><strong>{item.percent}%</strong></div><div className="learning-progress-track"><i style={{width:`${item.percent}%`}}/></div></div><ChevronDown size={15} className={item.level.id === selectedLevelId ? 'roadmap-chevron expanded' : 'roadmap-chevron'}/>{index < levels.length - 1 && <span className={`roadmap-link ${item.status === 'Completed' ? 'done' : ''}`}/>}</button>)}</div>
      <article className="roadmap-lesson-panel panel"><div className="roadmap-lesson-panel-heading"><div><span className="eyebrow">LEVEL {selected.level.number} · {selected.status.toUpperCase()}</span><h3>{selected.level.title}</h3><p>{selected.level.description}</p></div><span className="roadmap-lesson-count">{selected.total} lessons</span></div><div className="path-guidance"><GraduationCap size={15}/><span>{path === 'beginner' ? 'Beginner path: start with clear concepts and build confidence step by step.' : 'Advanced path: focus on trust boundaries, controls, and verification.'}</span></div><div className="roadmap-lesson-list">{selected.level.lessons.map((lesson, index) => { const done = lessonComplete(lesson, progress.completed, progress.labSteps); const active = progress.lastLessonId === lesson.id || progress.lastLessonId === lessonProgressKey(lesson); return <button className={`roadmap-lesson-row ${done ? 'done' : ''} ${active ? 'last-opened' : ''}`} key={lesson.id} onClick={() => onOpenLesson(lesson.id)}><span className="roadmap-lesson-index">{done ? <Check size={14}/> : String(index + 1).padStart(2, '0')}</span><span className="roadmap-lesson-copy"><b>{lesson.title}</b><small>{lesson.summary}</small></span><span className="roadmap-lesson-time"><Clock3 size={12}/> {lesson.minutes}m</span><span className={`roadmap-lesson-state ${done ? 'done' : ''}`}>{done ? 'Complete' : active ? 'Continue' : 'Start'}</span><ArrowRight size={14}/></button> })}</div></article></div></section>
}

function CurriculumLessonDetail({ record, path, progress, onScoreReflection, position, onBack, onPrevious, onNext, onComplete, onAdvanceExercise, onAskMentor, onOpenLesson }: { record: { level: CurriculumLevel; lesson: CurriculumLesson }; path: Path; progress: LearningProgress; onScoreReflection: (lessonId: string, answer: number) => Promise<void>; position: { index: number; total: number; previousLesson: { lesson: CurriculumLesson; level: CurriculumLevel } | null; nextLesson: { lesson: CurriculumLesson; level: CurriculumLevel } | null }; onBack: () => void; onPrevious?: () => void; onNext?: () => void; onComplete: () => void; onAdvanceExercise: () => void; onAskMentor: (prompt: string) => void; onOpenLesson: (lessonId: string) => void }) {
  const { lesson, level } = record
  const stepCount = lesson.exerciseSteps?.length ?? 0
  const step = progress.labSteps[lesson.id] ?? 0
  const done = lessonComplete(lesson, progress.completed, progress.labSteps)
  const lessonKey = lesson.moduleId ?? lesson.id
  const suggestedLab: Record<string, string> = { injection: 'lab-sql-injection', 'secure-parameterized-sql': 'lab-sql-injection', 'sessions-cookies': 'lab-csrf', 'broken-access-control': 'lab-idor', 'authorization-checks': 'lab-idor' }
  const recommendedLab = suggestedLab[lessonKey]
  return <article className="module-detail panel course-lesson-detail"><button className="text-button module-back" onClick={onBack}><ArrowLeft size={14}/> Back to {level.title}</button><div className="course-position"><span>LEVEL {level.number} · {level.title}</span><b>Lesson {position.index + 1} of {position.total}</b></div><div className="module-detail-heading"><div><span className="learning-module-code">LESSON {position.index + 1} OF {position.total} · ABOUT {lesson.minutes} MINUTES</span><h2>{lesson.title}</h2><p>{lesson.summary}</p></div><span className={`roadmap-status ${done ? 'completed' : 'in-progress'}`}>{done ? 'Completed' : 'In progress'}</span></div><div className="lesson-intro-card"><b>Learning objectives</b><ul>{(lesson.keyPoints ?? ['Understand the concept and its security boundary.', 'Recognize a safe design choice.', 'Explain how to verify the behavior.']).slice(0, 3).map((point) => <li key={point}>{point}</li>)}</ul><small>{position.previousLesson ? `Recommended preparation: ${position.previousLesson.lesson.title}.` : 'No prerequisite. Start with the core concept below.'} Recommendations never lock lesson content.</small></div>{recommendedLab && <button className="secondary-button related-lab-link" onClick={() => onOpenLesson(recommendedLab)}>Recommended practice · {learningTitle(recommendedLab)} <ArrowRight size={13}/></button>}<ConceptDiagram lessonId={lesson.id} title={lesson.title}/><p className="course-lesson-body">{path === 'advanced' ? lesson.advanced ?? lesson.beginner ?? lesson.summary : lesson.beginner ?? lesson.advanced ?? lesson.summary}</p><details className="advanced-detail" open={path === 'advanced'}><summary>Advanced explanation</summary><p>{lesson.advanced ?? lesson.beginner ?? lesson.summary}</p></details>{lesson.keyPoints?.length ? <section className="module-lesson"><h3>Key ideas</h3><ul>{lesson.keyPoints.map((point) => <li key={point}>{point}</li>)}</ul></section> : null}{lesson.exercise && <section className="module-lesson course-exercise"><div className="module-section-title"><span><Sparkles size={15}/></span><div><h3>Scenario and reflection</h3><small>Work from the synthetic prompt; no real system is involved</small></div></div><p>{lesson.exercise}</p><ReflectionCheck lesson={lesson} onSubmit={onScoreReflection} /><button className="primary-button" onClick={onComplete} disabled={done}>{done ? <><CheckCircle2 size={14}/> Lesson complete</> : 'Mark lesson complete'}</button><button className="text-button" onClick={() => onAskMentor(`I am studying the lesson “${lesson.title}” in VulnMate AI’s learning center. Help me reason through this synthetic reflection: ${lesson.exercise} Use educational examples only; do not assume any real vulnerability.`)}><Bot size={14}/> Discuss this lesson with AI Mentor</button></section>}{stepCount > 0 && <section className="synthetic-lab"><div className="module-section-title"><span><TargetIcon/></span><div><h3>Guided exercise</h3><small>Synthetic scenario · no target interaction</small></div></div><div className="lab-steps">{lesson.exerciseSteps!.map((item, index) => <div className={`lab-step ${index < step ? 'done' : ''}`} key={item}><span>{index < step ? <Check size={13}/> : index + 1}</span><p>{item}</p></div>)}</div><button className="secondary-button" disabled={step >= stepCount} onClick={onAdvanceExercise}>{step >= stepCount ? 'Exercise steps complete' : 'Complete next step'} <ArrowRight size={13}/></button></section>}{onPrevious || onNext ? <LessonNavigation previous={position.previousLesson} next={position.nextLesson} onPrevious={onPrevious} onNext={onNext}/>:null}</article>
}

function ConceptDiagram({ lessonId, title }: { lessonId: string; title: string }) {
  const concepts: Record<string, string[]> = {
    'networking-fundamentals': ['Browser', 'Name lookup', 'Network route', 'Application'],
    'http-https': ['Browser request', 'TLS boundary', 'Web application', 'Response'],
    'authentication-authorization-basics': ['Identity', 'Authentication', 'Authorization check', 'Resource'],
    'sessions-cookies': ['Credentials verified', 'Session created', 'Protected cookie', 'Server validation'],
    'databases-and-sql': ['User input', 'Bound parameter', 'Fixed query structure', 'Database'],
    'web-architecture': ['Browser', 'API boundary', 'Application service', 'Database'],
    injection: ['Untrusted input', 'Query boundary', 'Parameter binding', 'Database'],
    'lab-sql-injection': ['Synthetic input', 'Fixed SQL template', 'Bound value', 'Hash verification'],
  }
  const items = concepts[lessonId] ?? ['Actor', 'Trust boundary', 'Server-side control', 'Verified outcome']
  return <section className="concept-diagram" aria-label={`${title} concept flow`}><span className="eyebrow">CONCEPT FLOW</span><div>{items.map((item, index) => <span className="concept-step" key={item}>{index > 0 && <ArrowRight size={13}/>}<b>{item}</b></span>)}</div></section>
}

function ReflectionCheck({ lesson, onSubmit }: { lesson: CurriculumLesson; onSubmit: (lessonId: string, answer: number) => Promise<void> }) {
  const [choice, setChoice] = useState<number | null>(null)
  const [hint, setHint] = useState(false)
  const [submitted, setSubmitted] = useState(false)
  const options = [lesson.keyPoints?.[0] ?? 'Place the security control at the server-side trust boundary.', 'Rely only on a hidden button in the interface.', 'Assume the observation proves every related system is affected.']
  async function submit() {
    if (choice === null) return
    await onSubmit(lesson.id, choice)
    setSubmitted(true)
  }
  return <div className="reflection-check"><fieldset><legend>Knowledge check: which statement best matches this lesson?</legend>{options.map((option, index) => <label className={`quiz-option ${submitted && index === 0 ? 'correct' : ''} ${submitted && choice === index && index !== 0 ? 'incorrect' : ''}`} key={option}><input type="radio" name={`reflection-${lesson.id}`} checked={choice === index} disabled={submitted} onChange={() => setChoice(index)}/><span>{option}</span></label>)}</fieldset>{hint && <p className="signature-hint">Hint: use the lesson’s first key idea to reason about the scenario.</p>}{submitted && <p className={`quiz-explanation ${choice === 0 ? 'correct' : 'incorrect'}`} role="status">{choice === 0 ? 'Correct.' : 'Not quite.'} {lesson.keyPoints?.[0] ?? lesson.summary} A reflection score is saved separately; it does not mark the lesson complete.</p>}<div className="quiz-actions">{!submitted && <><button className="text-button" onClick={() => setHint(true)}>Show hint</button><button className="primary-button" disabled={choice === null} onClick={() => void submit()}>Check reflection</button></>}{submitted && <button className="secondary-button" onClick={() => { setChoice(null); setSubmitted(false); setHint(false) }}>Try again</button>}</div></div>
}

function ModuleLessonDetail({ module, path, progress, lessonId, position, quizChoice, quizSubmitted, onBack, onPrevious, onNext, onBookmark, onQuizChoice, onQuizSubmit, onQuizRetry, onComplete, completed, onLabAdvance, onAskMentor, onOpenLesson }: { module: LearningModule; path: Path; progress: LearningProgress; lessonId: string; position?: { level: CurriculumLevel; index: number; total: number; previousLesson: { lesson: CurriculumLesson; level: CurriculumLevel } | null; nextLesson: { lesson: CurriculumLesson; level: CurriculumLevel } | null }; quizChoice: number | null; quizSubmitted: boolean; onBack: () => void; onPrevious?: () => void; onNext?: () => void; onBookmark: () => void; onQuizChoice: (choice: number) => void; onQuizSubmit: () => void; onQuizRetry: () => void; onComplete: () => void; completed: boolean; onLabAdvance: () => void; onAskMentor: (prompt: string) => void; onOpenLesson: (lessonId: string) => void }) {
  const stepsDone = progress.labSteps[module.id] ?? 0
  const isLabContext = Boolean(position?.level.id === 'hands-on-labs')
  const recommendedLab = module.id === 'injection' ? 'lab-sql-injection' : module.id === 'broken-access-control' ? 'lab-idor' : undefined
  return <article className="module-detail panel"><button className="text-button module-back" onClick={onBack}><ArrowLeft size={14}/> {position ? `Back to ${position.level.title}` : 'Back to module library'}</button>{position && <div className="course-position"><span>LEVEL {position.level.number} · {position.level.title}</span><b>Lesson {position.index + 1} of {position.total}</b></div>}<div className="module-detail-heading"><div><span className="learning-module-code">{module.code} · OWASP TOP 10:2025</span><h2>{module.title}</h2><p>{module.summary}</p></div><button className={`secondary-button ${progress.bookmarks.includes(module.id) ? 'active-filter' : ''}`} onClick={onBookmark}><Bookmark size={14} fill={progress.bookmarks.includes(module.id) ? 'currentColor' : 'none'}/> {progress.bookmarks.includes(module.id) ? 'Saved' : 'Save'}</button></div><div className="lesson-intro-card"><b>Learning objectives</b><ul>{module.remediation.slice(0, 3).map((item) => <li key={item}>{item}</li>)}</ul><small>Recommended preparation only; all modules remain open.</small></div><div className="module-cwe-row"><b>CWE references</b>{module.cwes.map((cwe) => <span key={cwe}>{cwe}</span>)}</div><ConceptDiagram lessonId={module.id} title={module.title}/><section className="module-lesson"><div className="module-section-title"><span><BookOpen size={15}/></span><div><h3>{path === 'advanced' ? 'Advanced explanation' : 'Beginner explanation'}</h3><small>OWASP learning module</small></div></div><p>{path === 'advanced' ? module.advanced : module.beginner}</p><details className="advanced-detail" open={path === 'advanced'}><summary>Advanced explanation</summary><p>{module.advanced}</p></details><h4>Secure implementation checklist</h4><ul>{module.remediation.map((item) => <li key={item}>{item}</li>)}</ul></section><button className="text-button" onClick={() => onAskMentor(`I am studying VulnMate AI’s ${module.title} lesson (${module.code}). Explain this security concept and its remediation using synthetic educational examples only. Do not assume a real vulnerability.`)}><Bot size={14}/> Discuss this lesson with AI Mentor</button><div className="guided-lab-mentor-actions"><button className="text-button" onClick={() => onAskMentor(`Explain ${module.title} in simpler language using one short synthetic example.`)}>Explain more simply</button><button className="text-button" onClick={() => onAskMentor(`Give me one short practice question about ${module.title}, but do not reveal its answer until I ask.`)}>Request a practice question</button></div>{recommendedLab && <button className="secondary-button related-lab-link" onClick={() => onOpenLesson(recommendedLab)}>Recommended lab · {learningTitle(recommendedLab)} <ArrowRight size={13}/></button>}<section className="synthetic-lab"><div className="module-section-title"><span><Sparkles size={15}/></span><div><h3>{isLabContext ? 'Guided lab' : 'Guided synthetic exercise'}</h3><small>Isolated scenario · no target interaction</small></div></div><p className="lab-scenario">{module.lab.scenario}</p><div className="lab-steps">{module.lab.steps.map((step, index) => <div className={`lab-step ${index < stepsDone ? 'done' : ''}`} key={step}><span>{index < stepsDone ? <Check size={13}/> : index + 1}</span><p>{step}</p></div>)}</div><div className="lab-footer"><span>{stepsDone >= module.lab.steps.length ? 'All exercise steps completed.' : `Step ${Math.min(stepsDone + 1, module.lab.steps.length)} of ${module.lab.steps.length}`}</span><button className="secondary-button" disabled={stepsDone >= module.lab.steps.length} onClick={onLabAdvance}>{stepsDone >= module.lab.steps.length ? 'Exercise complete' : 'Complete next step'} <ArrowRight size={13}/></button></div></section><section className="module-quiz"><div className="module-section-title"><span><GraduationCap size={15}/></span><div><h3>Knowledge check</h3><small>Server-scored attempts sync across devices; offline scores remain unverified local estimates</small></div></div><fieldset><legend>{module.quiz.prompt}</legend>{module.quiz.options.map((option, index) => <label className={`quiz-option ${quizSubmitted && index === module.quiz.answer ? 'correct' : ''} ${quizSubmitted && quizChoice === index && index !== module.quiz.answer ? 'incorrect' : ''}`} key={option}><input type="radio" name={`quiz-${module.id}`} checked={quizChoice === index} disabled={quizSubmitted} onChange={() => onQuizChoice(index)}/><span>{option}</span></label>)}</fieldset>{quizSubmitted && <div className={`quiz-explanation ${quizChoice === module.quiz.answer ? 'correct' : 'incorrect'}`} role="status"><b>{quizChoice === module.quiz.answer ? 'Correct · 100%' : 'Not quite · 0%'}</b><span>{module.quiz.explanation}</span></div>}{quizSubmitted && quizChoice !== null && quizChoice !== module.quiz.answer && <button className="text-button" onClick={() => onAskMentor(`I selected an incorrect answer for this synthetic ${module.title} question. Explain the misconception and why the correct answer is better: ${module.quiz.prompt} Keep the explanation concise and educational.`)}><Bot size={13}/> Ask AI Mentor why</button>}<div className="quiz-actions">{quizSubmitted ? <button className="secondary-button" onClick={onQuizRetry}><RotateCcw size={13}/> Try again</button> : <button className="primary-button" disabled={quizChoice === null} onClick={onQuizSubmit}>Check answer</button>}</div></section>{!isLabContext && <div className="module-completion-row"><span>{completed ? 'This lesson is complete.' : 'Finish the lesson and exercises to track your progress.'}</span><button className="primary-button" disabled={completed} onClick={onComplete}>{completed ? <CheckCircle2 size={15}/> : <Check size={15}/>} {completed ? 'Completed' : 'Mark lesson complete'}</button></div>}{isLabContext && <div className="module-completion-row"><span>{completed ? 'This lab is complete.' : 'Complete the synthetic exercise steps to finish this lab.'}</span><span className={`roadmap-lesson-state ${completed ? 'done' : ''}`}>{completed ? 'Completed' : `${stepsDone}/${module.lab.steps.length} steps`}</span></div>}{position && <LessonNavigation previous={position.previousLesson} next={position.nextLesson} onPrevious={onPrevious} onNext={onNext}/>}<span className="sr-only">Lesson reference: {lessonId}</span></article>
}

function LessonNavigation({ previous, next, onPrevious, onNext }: { previous: { lesson: CurriculumLesson; level: CurriculumLevel } | null; next: { lesson: CurriculumLesson; level: CurriculumLevel } | null; onPrevious?: () => void; onNext?: () => void }) {
  return <nav className="lesson-navigation" aria-label="Lesson navigation"><button className="secondary-button" disabled={!previous || !onPrevious} onClick={onPrevious}><ArrowLeft size={14}/><span><small>PREVIOUS</small>{previous?.lesson.title ?? 'Previous lesson'}</span></button><button className="secondary-button" disabled={!next || !onNext} onClick={onNext}><span><small>NEXT · LEVEL {next?.level.number ?? ''}</small>{next?.lesson.title ?? 'Next lesson'}</span><ArrowRight size={14}/></button></nav>
}

function ModuleLibrary({ modules, query, category, categories, bookmarks, completed, quizScores, bookmarksOnly, onQuery, onCategory, onToggleBookmarks, onOpen, onBookmark }: { modules: LearningModule[]; query: string; category: string; categories: string[]; bookmarks: string[]; completed: string[]; quizScores: Record<string, number>; bookmarksOnly: boolean; onQuery: (value: string) => void; onCategory: (value: string) => void; onToggleBookmarks: () => void; onOpen: (id: string) => void; onBookmark: (id: string) => void }) {
  return <><section className="learning-toolbar"><label className="search-field"><Search size={16}/><input aria-label="Search OWASP learning modules" placeholder="Search topics, OWASP IDs, or CWEs" value={query} onChange={(event) => onQuery(event.target.value)}/></label><label className="filter-field"><span>Category</span><select value={category} onChange={(event) => onCategory(event.target.value)}><option value="all">All categories</option>{categories.map((item) => <option key={item}>{item}</option>)}</select></label><button className={`secondary-button ${bookmarksOnly ? 'active-filter' : ''}`} onClick={onToggleBookmarks}><Bookmark size={14}/> {bookmarksOnly ? 'Showing bookmarks' : 'Bookmarks'}</button></section>{modules.length ? <div className="learning-module-grid">{modules.map((module, index) => <article className="learning-module-card" key={module.id}><div className="learning-card-top"><span className="learning-module-code">{module.code}</span><button className={`learning-bookmark ${bookmarks.includes(module.id) ? 'saved' : ''}`} aria-label={bookmarks.includes(module.id) ? `Remove ${module.title} bookmark` : `Bookmark ${module.title}`} onClick={() => onBookmark(module.id)}><Bookmark size={15} fill={bookmarks.includes(module.id) ? 'currentColor' : 'none'}/></button></div><div className="learning-card-index">OWASP MODULE {String(index + 1).padStart(2, '0')}</div><h2>{module.title}</h2><p>{module.summary}</p><div className="learning-cwe-list">{module.cwes.map((cwe) => <span key={cwe}>{cwe}</span>)}</div><div className="learning-card-footer">{completed.includes(module.id) ? <span className="complete-label"><CheckCircle2 size={14}/> Completed</span> : <span>{quizScores[module.id] === undefined ? 'Lesson · exercise · quiz' : `Last quiz: ${quizScores[module.id]}%`}</span>}<button className="text-button" onClick={() => onOpen(module.id)}>Open module <ChevronRight size={14}/></button></div></article>)}</div> : <div className="empty-panel learning-empty"><BookOpen size={20}/><b>No modules match these filters</b><span>Try another search, category, or bookmark filter.</span><button className="secondary-button" onClick={() => { onQuery(''); onCategory('all'); if (bookmarksOnly) onToggleBookmarks() }}>Clear filters</button></div>}</>
}

function TargetIcon() { return <Sparkles size={15}/> }
function newUuid() { return crypto.randomUUID() }
function topicLabel(topicId: string): string { return moduleIndex.get(topicId)?.title ?? lessonIndex.get(topicId)?.lesson.title ?? topicId }
function learningTitle(lessonId: string): string { return lessonIndex.get(lessonId)?.lesson.title ?? moduleIndex.get(lessonId)?.title ?? lessonId }
function activityTypeLabel(type: string): string {
  const labels: Record<string, string> = { lesson_opened: 'Lesson opened', lesson_completed: 'Lesson completed', quiz_scored: 'Knowledge check', exercise_step: 'Exercise step', lab_started: 'Lab started', lab_completed: 'Lab verified', legacy_imported: 'Legacy progress imported' }
  return labels[type] ?? 'Learning activity'
}
