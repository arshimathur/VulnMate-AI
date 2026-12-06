import { useCallback, useEffect, useRef, useState } from 'react'
import { Menu } from 'lucide-react'
import { Sidebar, AppPage } from './components/Sidebar'
import { AIMentorPage } from './pages/AIMentorPage'
import { AssetInventoryPage } from './pages/AssetInventoryPage'
import { ScopeManagementPage } from './pages/ScopeManagementPage'
import { LearningCenterPage } from './pages/LearningCenterPage'
import { OverviewPage } from './pages/OverviewPage'
import { ScansPage } from './pages/ScansPage'
import { FindingsPage } from './pages/FindingsPage'
import { SettingsPage } from './pages/SettingsPage'
import { UnavailablePage } from './pages/UnavailablePage'
import { ReportsPage } from './pages/ReportsPage'
import { ActivityPage } from './pages/ActivityPage'
import { AuthResponse, getActiveWorkspaceId, getCurrentUser, getHealth, logout, selectWorkspace } from './services/api'
import { LoginPage } from './pages/LoginPage'
import { RegistrationPage } from './pages/RegistrationPage'

const pageTitles: Record<AppPage, string> = {
  overview: 'Overview', mentor: 'AI Mentor', assets: 'Assets', scopes: 'Scopes', learning: 'Learning Center',
  scans: 'Scans', findings: 'Findings', reports: 'Reports', activity: 'Activity', settings: 'Settings',
}

export default function App() {
  const [online, setOnline] = useState(false)
  const [page, setPage] = useState<AppPage>('overview')
  const [auth, setAuth] = useState<AuthResponse | null>(null)
  const [authPage, setAuthPage] = useState<'login' | 'register'>(() => window.location.pathname.replace(/\/+$/, '').endsWith('/register') ? 'register' : 'login')
  const [activeWorkspaceId, setActiveWorkspaceId] = useState<string | null>(null)
  const [mobileNavOpen, setMobileNavOpen] = useState(false)
  const mobileNavToggleRef = useRef<HTMLButtonElement>(null)
  const mobileNavWasOpen = useRef(false)
  const [authLoading, setAuthLoading] = useState(true)
  const [authError, setAuthError] = useState('')
  const [learningStartLessonId, setLearningStartLessonId] = useState<string | null>(null)
  const [mentorInitialPrompt, setMentorInitialPrompt] = useState<string | null>(null)

  useEffect(() => {
    let mounted = true
    void getCurrentUser().then((value) => { if (mounted) { setAuth(value); setActiveWorkspaceId(getActiveWorkspaceId()) } })
      .catch(() => { if (mounted) setAuth(null) }).finally(() => { if (mounted) setAuthLoading(false) })
    return () => { mounted = false }
  }, [])

  useEffect(() => {
    const syncAuthPage = () => setAuthPage(window.location.pathname.replace(/\/+$/, '').endsWith('/register') ? 'register' : 'login')
    window.addEventListener('popstate', syncAuthPage)
    return () => window.removeEventListener('popstate', syncAuthPage)
  }, [])

  useEffect(() => {
    if (!mobileNavOpen) {
      if (mobileNavWasOpen.current) mobileNavToggleRef.current?.focus()
      mobileNavWasOpen.current = false
      return
    }
    mobileNavWasOpen.current = true
    document.querySelector<HTMLButtonElement>('#workspace-navigation-drawer .mobile-drawer-close')?.focus()
    const handleDrawerKeys = (event: KeyboardEvent) => {
      if (event.key === 'Escape') { setMobileNavOpen(false); return }
      if (event.key !== 'Tab') return
      const drawer = document.getElementById('workspace-navigation-drawer')
      const items = drawer?.querySelectorAll<HTMLElement>('button:not(:disabled),a[href],select:not(:disabled),input:not(:disabled)')
      if (!items?.length) return
      const first = items[0]; const last = items[items.length - 1]
      if (event.shiftKey && document.activeElement === first) { event.preventDefault(); last.focus() }
      else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first.focus() }
    }
    window.addEventListener('keydown', handleDrawerKeys)
    return () => window.removeEventListener('keydown', handleDrawerKeys)
  }, [mobileNavOpen])

  const navigateAuth = useCallback((next: 'login' | 'register') => {
    window.history.pushState({}, '', next === 'register' ? '/register' : '/')
    setAuthPage(next)
  }, [])
  const handleLogin = useCallback((value: AuthResponse) => {
    window.history.replaceState({}, '', '/')
    setAuth(value); setActiveWorkspaceId(getActiveWorkspaceId()); setAuthError('')
  }, [])
  const handleLogout = useCallback(async () => {
    try { await logout() } catch { setAuthError('The session could not be closed with the server. Please retry.') }
    finally { setAuth(null); setActiveWorkspaceId(null); setLearningStartLessonId(null); setMentorInitialPrompt(null); setPage('overview') }
  }, [])
  const handleWorkspaceChange = useCallback((id: string) => {
    if (selectWorkspace(id)) { setActiveWorkspaceId(id); setLearningStartLessonId(null); setMentorInitialPrompt(null); setPage('overview'); setMobileNavOpen(false) }
  }, [])
  const handleWorkspaceRenamed = useCallback((name: string) => {
    setAuth((current) => current ? { ...current, workspaces: current.workspaces.map((workspace) => workspace.id === activeWorkspaceId ? { ...workspace, name } : workspace) } : current)
  }, [activeWorkspaceId])

  useEffect(() => {
    let mounted = true
    const check = async () => { try { const result = await getHealth(); if (mounted) setOnline(result.status === 'ok' && result.database.status === 'ok') } catch { if (mounted) setOnline(false) } }
    void check(); const timer = window.setInterval(check, 30000)
    return () => { mounted = false; window.clearInterval(timer) }
  }, [])

  if (authLoading) return <main className="auth-screen"><p>Checking your session…</p></main>
  if (!auth) return <>{authPage === 'register'
    ? <RegistrationPage onRegistered={handleLogin} onSignIn={() => navigateAuth('login')} />
    : <LoginPage onLogin={handleLogin} onCreateAccount={() => navigateAuth('register')} />}{authError && <p className="auth-logout-error" role="alert">{authError}</p>}</>

  const activeWorkspace = auth.workspaces.find((workspace) => workspace.id === activeWorkspaceId)
  const workspaceName = activeWorkspace?.name ?? (auth.workspaces.length === 1 ? auth.workspaces[0].name : 'Select workspace')
  const initials = auth.user.email.slice(0, 2).toUpperCase()
  const navigate = (next: AppPage) => { if (next !== 'learning') setLearningStartLessonId(null); if (next !== 'mentor') setMentorInitialPrompt(null); setPage(next) }
  const openLearningLesson = (lessonId: string) => { setLearningStartLessonId(lessonId); setPage('learning') }
  const openMentorWithPrompt = (prompt: string) => { setMentorInitialPrompt(prompt); setPage('mentor') }
  return <div className="app-shell min-h-screen">
    {mobileNavOpen && <button className="mobile-nav-backdrop" type="button" aria-label="Close navigation" onClick={() => setMobileNavOpen(false)} />}
    <Sidebar activePage={page} onNavigate={(next) => { navigate(next); setMobileNavOpen(false) }} userEmail={auth.user.email} role={activeWorkspace?.role ?? null} workspaceName={workspaceName} workspaces={auth.workspaces} activeWorkspaceId={activeWorkspaceId} onWorkspaceChange={handleWorkspaceChange} onLogout={handleLogout} mobileOpen={mobileNavOpen} onClose={() => setMobileNavOpen(false)} />
    <main className="main-area"><header className="topbar"><button ref={mobileNavToggleRef} className="mobile-nav-toggle" type="button" aria-label="Open navigation" aria-controls="workspace-navigation-drawer" aria-expanded={mobileNavOpen} onClick={() => setMobileNavOpen((open) => !open)}><Menu size={19}/></button><div className="breadcrumb">Workspace <span>/</span> <b>{pageTitles[page]}</b></div><div className="top-actions"><div className={`connection ${online ? 'connected' : ''}`}><span className="status-dot" />{online ? 'All systems operational' : 'Backend disconnected'}</div><div className="top-avatar" aria-label={`Signed in as ${auth.user.email}`}>{initials}</div></div></header>
      {!activeWorkspaceId ? <section className="workspace-required"><h1>{auth.workspaces.length ? 'Select a workspace' : 'No workspace access'}</h1><p>{auth.workspaces.length ? 'Choose a workspace you belong to before opening its data.' : 'Your account is not currently a member of a workspace. Ask a workspace owner to add your account.'}</p></section>
        : page === 'mentor' ? <AIMentorPage key={`mentor-${activeWorkspaceId}`} initialPrompt={mentorInitialPrompt} onPromptConsumed={() => setMentorInitialPrompt(null)} />
          : page === 'assets' ? <AssetInventoryPage key={`assets-${activeWorkspaceId}`} role={activeWorkspace?.role ?? 'member'} onOpenScopes={() => setPage('scopes')} />
            : page === 'scopes' ? <ScopeManagementPage key={`scopes-${activeWorkspaceId}`} role={activeWorkspace?.role ?? 'member'} />
              : page === 'learning' ? <LearningCenterPage key={`learning-${activeWorkspaceId}`} workspaceId={activeWorkspaceId} startLessonId={learningStartLessonId} onStartLessonHandled={() => setLearningStartLessonId(null)} onAskMentor={openMentorWithPrompt} />
                : page === 'overview' ? <OverviewPage key={`overview-${activeWorkspaceId}`} workspaceId={activeWorkspaceId} userEmail={auth.user.email} onNavigate={navigate} onOpenLesson={openLearningLesson} />
                  : page === 'scans' ? <ScansPage key={`scans-${activeWorkspaceId}`} role={activeWorkspace?.role ?? 'member'} />
                    : page === 'findings' ? <FindingsPage key={`findings-${activeWorkspaceId}`} />
                      : page === 'reports' ? <ReportsPage key={`reports-${activeWorkspaceId}`} />
                        : page === 'activity' ? <ActivityPage key={`activity-${activeWorkspaceId}`} />
                          : page === 'settings' ? <SettingsPage key={`settings-${activeWorkspaceId}`} workspaceId={activeWorkspaceId} workspaceName={workspaceName} userEmail={auth.user.email} role={activeWorkspace?.role ?? 'member'} onWorkspaceRenamed={handleWorkspaceRenamed} />
                        : <UnavailablePage page={page} onNavigate={navigate} />}
    </main>
  </div>
}
