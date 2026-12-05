import { useEffect, useMemo, useState } from 'react'
import { Activity, ArrowRight, BookOpen, Clock3, GraduationCap, Package, RefreshCw, ShieldCheck, Sparkles, Target } from 'lucide-react'
import { AppPage } from '../components/Sidebar'
import { AssetList, getLearningActivity, getLearningProgress, getOverviewAnalytics, listAssets, listScopes, OverviewAnalytics, ScopeList } from '../services/api'
import { curriculum, curriculumProgress, lessonComplete, levelStats, moduleIndex, recommendedLesson } from './learningCurriculum'
import { LearningActivity as LocalLearningActivity, LearningProgress, mergePersistedLearningProgress, readLearningProgress, saveLearningProgress } from './learningProgress'

type OverviewPageProps = { workspaceId: string; userEmail: string; onNavigate: (page: AppPage) => void; onOpenLesson: (lessonId: string) => void }
type OverviewData = { assets: AssetList; activeAssets: number; archivedAssets: number; scopes: ScopeList; activeScopes: number; expiredScopes: number; drafts: number }

export function OverviewPage({ workspaceId, userEmail, onNavigate, onOpenLesson }: OverviewPageProps) {
  const [data, setData] = useState<OverviewData | null>(null)
  const [analytics, setAnalytics] = useState<OverviewAnalytics | null>(null)
  const [analyticsError, setAnalyticsError] = useState('')
  const [progress, setProgress] = useState<LearningProgress>(() => readLearningProgress(workspaceId))
  const [learningEvents, setLearningEvents] = useState<LocalLearningActivity[]>(progress.activity ?? [])
  const [learningSync, setLearningSync] = useState<'loading' | 'synced' | 'local-only'>('loading')
  const [achievements, setAchievements] = useState<Array<{ achievement_id: string; earned_at: string }>>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [reload, setReload] = useState(0)
  const name = userEmail.split('@')[0].replace(/[._-]+/g, ' ').replace(/\b\w/g, (letter) => letter.toUpperCase()) || 'Learner'
  const next = useMemo(() => recommendedLesson(progress), [progress])
  const levelResults = curriculum.map((level) => ({ level, ...levelStats(level, progress.completed, progress.labSteps) }))
  const currentLevel = levelResults.find((item) => item.status !== 'Completed') ?? levelResults[levelResults.length - 1]
  const overall = curriculumProgress(progress.completed, progress.labSteps)
  const totalLessons = overall.total
  const completedLessons = overall.completed
  const overallProgress = overall.percent
  const featuredLabLevel = curriculum.find((level) => level.id === 'hands-on-labs')!
  const featuredLab = featuredLabLevel.lessons.find((lesson) => !lessonComplete(lesson, progress.completed, progress.labSteps)) ?? featuredLabLevel.lessons[0]
  const featuredModule = featuredLab.moduleId ? moduleIndex.get(featuredLab.moduleId) : undefined

  useEffect(() => {
    let cancelled = false
    setLoading(true); setError('')
    void Promise.all([
      listAssets({ limit: 6, offset: 0 }), listAssets({ limit: 1, status: 'active' }), listAssets({ limit: 1, status: 'archived' }),
      listScopes({ limit: 6, offset: 0 }), listScopes({ limit: 1, status: 'active' }), listScopes({ limit: 1, status: 'expired' }), listScopes({ limit: 1, status: 'draft' }),
    ]).then(([assets, activeAssets, archivedAssets, scopes, activeScopes, expiredScopes, drafts]) => {
      if (!cancelled) setData({ assets, activeAssets: activeAssets.total, archivedAssets: archivedAssets.total, scopes, activeScopes: activeScopes.total, expiredScopes: expiredScopes.total, drafts: drafts.total })
    }).catch((reason: unknown) => { if (!cancelled) setError(reason instanceof Error ? reason.message : 'Workspace data could not be loaded.') })
      .finally(() => { if (!cancelled) setLoading(false) })
    return () => { cancelled = true }
  }, [workspaceId, reload])

  useEffect(() => {
    let active = true
    void getOverviewAnalytics().then((value) => { if (active) { setAnalytics(value); setAnalyticsError('') } }).catch((reason: unknown) => { if (active) setAnalyticsError(reason instanceof Error ? reason.message : 'Workspace analytics could not be loaded.') })
    return () => { active = false }
  }, [workspaceId, reload])

  useEffect(() => {
    let active = true
    void Promise.all([getLearningProgress(), getLearningActivity()]).then(([remote, events]) => {
      if (!active) return
      const activity = events.map((event) => ({ id: event.id, type: event.event_type as LocalLearningActivity['type'], lessonId: event.lesson_id ?? '', createdAt: event.occurred_at, score: event.score ?? undefined }))
      const merged = mergePersistedLearningProgress(remote, readLearningProgress(workspaceId), activity)
      saveLearningProgress(workspaceId, merged)
      setProgress(merged)
      setLearningEvents(activity); setAchievements(remote.achievements); setLearningSync(merged.syncState === 'local-only' ? 'local-only' : 'synced')
    }).catch(() => { if (active) setLearningSync('local-only') })
    return () => { active = false }
  }, [workspaceId])

  return <div className="page-content overview-page learning-dashboard">
    <header className="learning-welcome"><div><p className="eyebrow">YOUR CYBERSECURITY ACADEMY</p><h1>Welcome back, {name}</h1><p>Learn Security. Think Like a Hacker. Build Securely.</p><span className="learning-level-pill"><GraduationCap size={14} /> Current level · {currentLevel.level.number}: {currentLevel.level.title}</span></div><div className="overall-progress-card"><span>YOUR LEARNING JOURNEY</span><strong>{overallProgress}%</strong><div className="learning-progress-track"><i style={{ width: `${overallProgress}%` }} /></div><small>{completedLessons} of {totalLessons} curriculum lessons complete</small></div></header>

    <section className="panel workspace-analytics-panel"><div className="panel-heading"><div><p className="eyebrow">WORKSPACE SECURITY</p><h2>Operations overview</h2><p>Live records only · assessments remain non-executing until safe scanner infrastructure exists.</p></div><button className="text-button" onClick={() => onNavigate('reports')}>Open reports <ArrowRight size={13}/></button></div>{analyticsError ? <div className="notice error" role="alert">{analyticsError}</div> : !analytics ? <div className="loading-state">Loading workspace analytics…</div> : <><div className="security-analytics-grid"><Metric label="Registered assets" value={analytics.assets.active ?? 0}/><Metric label="Active scopes" value={analytics.scopes.active ?? 0}/><Metric label="Assessments" value={Object.values(analytics.assessments).reduce((a,b) => a + b, 0)}/><Metric label="Blocked attempts" value={analytics.assessments.blocked ?? 0}/><Metric label="Findings" value={Object.values(analytics.findings_by_severity).reduce((a,b) => a + b, 0)}/><Metric label="Fixes verified" value={analytics.remediation.fix_verified ?? 0}/></div><div className="analytics-detail-grid"><section><h3>Finding severity</h3><div className="analytics-chip-row">{['critical','high','medium','low','informational','unknown'].map((key) => <span key={key}>{key} <b>{analytics.findings_by_severity[key] ?? 0}</b></span>)}</div></section><section><h3>Assessment status</h3><div className="analytics-chip-row">{['completed','failed','blocked','queued','draft'].map((key) => <span key={key}>{key} <b>{analytics.assessments[key] ?? 0}</b></span>)}</div></section></div><section className="analytics-recent"><div className="panel-heading"><h3>Recent workspace activity</h3><button className="text-button" onClick={() => onNavigate('activity')}>View all <ArrowRight size={12}/></button></div>{analytics.recent_activity.length ? analytics.recent_activity.slice(0,5).map((item) => <div className="analytics-recent-row" key={`${item.category}:${item.id}`}><span className={`activity-feed-dot ${item.category}`}/><span><b>{item.event_type.replace(/[._]/g, ' ')}</b><small>{new Date(item.occurred_at).toLocaleString()}</small></span></div>) : <p>No workspace activity recorded yet.</p>}</section></>}</section>

    <section className="continue-learning-card"><div className="continue-card-copy"><span className="continue-kicker"><Sparkles size={14} /> CONTINUE LEARNING</span><p className="eyebrow">LEVEL {next.level.number} · {next.level.title.toUpperCase()}</p><h2>{next.lesson.title}</h2><p>{next.lesson.summary}</p><div className="lesson-meta"><span><Clock3 size={13} /> About {next.lesson.minutes} min</span><span><BookOpen size={13} /> {next.lesson.kind === 'lab' ? 'Guided exercise' : next.lesson.kind === 'module' ? 'OWASP lesson' : 'Learning lesson'}</span></div><button className="primary-button" onClick={() => onOpenLesson(next.lesson.id)}>Continue lesson <ArrowRight size={15} /></button></div><div className="continue-card-art"><div className="learning-orbit orbit-a"/><div className="learning-orbit orbit-b"/><span><BookOpen size={31}/></span><i className="orbit-dot dot-a"/><i className="orbit-dot dot-b"/></div></section>

    <section className="roadmap-section"><div className="roadmap-heading"><div><p className="eyebrow">STRUCTURED CURRICULUM</p><h2>My Learning Journey</h2><p>Six progressive levels. Explore any topic at any time; the order is guidance, not a gate.</p></div><button className="text-button" onClick={() => onNavigate('learning')}>Open Learning Center <ArrowRight size={14}/></button></div>
      <div className="roadmap-list">{levelResults.map(({ level, completed, total, percent, status }, index) => <article className={`roadmap-level ${status === 'In Progress' ? 'current' : ''} ${status === 'Completed' ? 'done' : ''}`} key={level.id}><div className="roadmap-track"><span className="roadmap-node">{status === 'Completed' ? <ShieldCheck size={16}/> : level.number}</span>{index < levelResults.length - 1 && <i className="roadmap-connector"/>}</div><div className="roadmap-level-main"><div className="roadmap-level-top"><div><span className="roadmap-level-index">LEVEL {level.number}</span><h3>{level.title}</h3></div><span className={`roadmap-status ${status.toLowerCase().replace(' ', '-')}`}>{status}</span></div><p>{level.description}</p><div className="roadmap-progress-row"><span>{total} lessons · {completed} complete</span><b>{percent}%</b></div><div className="learning-progress-track"><i style={{width:`${percent}%`}}/></div></div><button className="roadmap-open" onClick={() => onOpenLesson((level.lessons.find((lesson) => !lessonComplete(lesson, progress.completed, progress.labSteps)) ?? level.lessons[0]).id)} aria-label={`Open level ${level.number}: ${level.title}`}><ArrowRight size={15}/></button></article>)}</div>
    </section>

    <section className="overview-columns premium-overview-lower">
      <article className="panel featured-challenge-panel"><div className="premium-section-title"><span className="challenge-icon"><Target size={16}/></span><div><p className="eyebrow">PRACTICE</p><h3>Featured Challenge</h3></div></div><span className="challenge-level-label">LEVEL 4 · SYNTHETIC LAB</span><h4>{featuredLab.title}</h4><p>{featuredLab.summary}</p>{featuredModule && <small>Uses the existing {featuredModule.title} learning module and lab.</small>}<button className="secondary-button" onClick={() => onOpenLesson(featuredLab.id)}>Open exercise <ArrowRight size={13}/></button><div className="simulation-note">Educational simulation only · no real target interaction</div></article>
      <article className="panel mentor-entry-panel"><div className="mentor-entry-art"><Sparkles size={22}/></div><p className="eyebrow">YOUR STUDY COMPANION</p><h3>Learn with AI Mentor</h3><p>Ask for a beginner-friendly explanation or explore a security concept in expert mode.</p><button className="secondary-button" onClick={() => onNavigate('mentor')}>Open AI Mentor <ArrowRight size={13}/></button><small>Provider status and response labels remain visible in the mentor.</small></article>
    </section>

    <section className="overview-columns premium-overview-lower">
      <article className="panel learning-activity-panel"><div className="panel-heading"><div><h3>Learning Activity</h3><p>{learningSync === 'synced' ? 'Recent activity synchronized to your account' : 'Local progress shown; server sync unavailable'}</p></div><Activity size={16} className="activity-heading-icon"/></div>{learningEvents.length ? <div className="learning-activity-list">{learningEvents.slice(0,5).map((event) => <div className="learning-activity-row" key={event.id}><span className={`activity-dot ${event.type}`}/><div><b>{activityLabel(event.type, event.score)}</b><small>{event.lessonId ? lessonTitle(event.lessonId) : 'Learning progress'} · {new Date(event.createdAt).toLocaleString()}</small></div></div>)}</div> : <div className="learning-activity-empty"><Clock3 size={18}/><b>Your study activity will appear here</b><span>Open a lesson, complete a lab step, or take a knowledge check to start your history.</span></div>}</article>
      <article className="panel learning-activity-panel"><div className="panel-heading"><div><h3>Achievements</h3><p>Earned through server-verified learning milestones</p></div><GraduationCap size={16} className="activity-heading-icon"/></div>{achievements.length ? <div className="learning-activity-list">{achievements.map((item) => <div className="learning-activity-row" key={item.achievement_id}><span className="activity-dot lesson_completed"/><div><b>{achievementLabel(item.achievement_id)}</b><small>{new Date(item.earned_at).toLocaleDateString()}</small></div></div>)}</div> : <div className="learning-activity-empty"><GraduationCap size={18}/><b>No achievements yet</b><span>Complete a lesson, score a quiz, or verify any supported synthetic lab to earn one.</span></div>}</article>
      <article className="panel workspace-summary-panel"><div className="panel-heading"><div><h3>Workspace Security Inventory</h3><p>Live counts from the selected workspace</p></div><button className="text-button" onClick={() => setReload((value) => value + 1)} disabled={loading}><RefreshCw size={13}/></button></div>{loading ? <div className="loading-state">Loading workspace data…</div> : error ? <div className="notice error" role="alert"><span>{error}</span><button className="text-button" onClick={() => setReload((value) => value + 1)}>Retry</button></div> : data && <><div className="workspace-summary-grid"><button onClick={() => onNavigate('assets')}><Package size={15}/><b>{data.assets.total}</b><span>registered assets</span></button><button onClick={() => onNavigate('scopes')}><ShieldCheck size={15}/><b>{data.activeScopes}</b><span>active scopes</span></button><button onClick={() => onNavigate('scopes')}><Clock3 size={15}/><b>{data.expiredScopes}</b><span>expired · {data.drafts} drafts</span></button></div><div className="workspace-summary-list"><b>Recently registered assets</b>{data.assets.items.length ? data.assets.items.slice(0,3).map((asset) => <button className="overview-record" key={asset.id} onClick={() => onNavigate('assets')}><span>{asset.display_name || asset.display_value}</span><small>{asset.status}</small></button>) : <span>No assets registered yet.</span>}</div><small className="workspace-inventory-caption">{data.activeAssets} active · {data.archivedAssets} archived</small></>}</article>
    </section>
    <footer>© 2026 VulnMate AI <span>Learn Security. Think Like a Hacker. Build Securely.</span></footer>
  </div>
}

function activityLabel(type: string, score?: number): string { if (type === 'lesson_completed') return 'Lesson completed'; if (type === 'quiz_scored') return `Knowledge check · ${score ?? 0}%`; if (type === 'exercise_step') return 'Guided exercise step completed'; if (type === 'lab_started') return 'Synthetic lab started'; if (type === 'lab_completed') return 'Synthetic lab verified'; if (type === 'legacy_imported') return 'Legacy learning progress imported'; return 'Lesson opened' }
function achievementLabel(id: string): string { const labels: Record<string, string> = { 'first-lesson-completed': 'First lesson completed', 'first-quiz-completed': 'First quiz completed', 'first-lab-completed': 'First lab completed', 'foundations-completed': 'Cybersecurity Foundations completed', 'first-perfect-quiz': 'First perfect quiz score' }; return labels[id] ?? 'Learning achievement' }
function lessonTitle(id: string): string {
  for (const level of curriculum) { const lesson = level.lessons.find((item) => item.id === id); if (lesson) return lesson.title }
  const module = moduleIndex.get(id)
  return module?.title ?? 'Learning activity'
}
function Metric({ label, value }: { label: string; value: number }) { return <div className="security-analytics-metric"><small>{label}</small><b>{value}</b></div> }
