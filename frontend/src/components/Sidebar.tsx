import { Activity, BookOpen, Bot, Bug, ChevronDown, FileCheck2, FileSearch, LayoutDashboard, LogOut, Package, Radar, Settings, Shield, X } from 'lucide-react'
import { AuthWorkspace } from '../services/api'

export type AppPage = 'overview' | 'mentor' | 'assets' | 'scopes' | 'learning' | 'scans' | 'findings' | 'reports' | 'activity' | 'settings'
type SidebarProps = { activePage: AppPage; onNavigate: (page: AppPage) => void; userEmail: string; role: AuthWorkspace['role'] | null; workspaceName: string; workspaces: AuthWorkspace[]; activeWorkspaceId: string | null; onWorkspaceChange: (id: string) => void; onLogout: () => void; mobileOpen?: boolean; onClose?: () => void }
const workspaceLinks = [
  { label: 'Overview', icon: LayoutDashboard, page: 'overview' as const },
  { label: 'Assets', icon: Package, page: 'assets' as const },
  { label: 'Scopes', icon: FileCheck2, page: 'scopes' as const },
  { label: 'Scans', icon: Radar, page: 'scans' as const },
  { label: 'Findings', icon: Bug, page: 'findings' as const },
  { label: 'Reports', icon: FileSearch, page: 'reports' as const },
]

export function Sidebar({ activePage, onNavigate, userEmail, role, workspaceName, workspaces, activeWorkspaceId, onWorkspaceChange, onLogout, mobileOpen = false, onClose = () => undefined }: SidebarProps) {
  const initials = userEmail.slice(0, 2).toUpperCase()
  const navigate = (page: AppPage) => { onNavigate(page); onClose() }
  return <aside id="workspace-navigation-drawer" className={`sidebar${mobileOpen ? ' mobile-open' : ''}`} aria-label="Workspace navigation" role={mobileOpen ? 'dialog' : undefined} aria-modal={mobileOpen || undefined}><div className="brand"><div className="brand-mark"><Shield size={19} strokeWidth={2.4} /></div><span>vulnmate<span className="brand-ai">.ai</span></span><button className="mobile-drawer-close" type="button" aria-label="Close navigation" onClick={onClose}><X size={19}/></button></div>
    <label className="workspace workspace-selector"><div className="workspace-icon">{workspaceName.slice(0, 1).toUpperCase()}</div><span><b>{workspaceName}</b><small>Workspace</small></span>{workspaces.length > 1 ? <><select aria-label="Active workspace" value={activeWorkspaceId ?? ''} onChange={(event) => onWorkspaceChange(event.target.value)}><option value="" disabled>Select workspace</option>{workspaces.map((workspace) => <option key={workspace.id} value={workspace.id}>{workspace.name}</option>)}</select><ChevronDown size={15} /></> : null}</label>
    <div className="nav-label">WORKSPACE</div><nav aria-label="Workspace navigation">{workspaceLinks.map(({ label, icon: Icon, page }) => <NavButton key={page} label={label} icon={<Icon size={17} />} active={page === activePage} onClick={() => navigate(page)} />)}</nav>
    <div className="nav-label tools-label">LEARN & REVIEW</div><nav aria-label="Learning and activity"><NavButton label="Activity" icon={<Activity size={17} />} active={activePage === 'activity'} onClick={() => navigate('activity')} /><NavButton label="AI Mentor" icon={<Bot size={17} />} active={activePage === 'mentor'} onClick={() => navigate('mentor')} /><NavButton label="Learning Center" icon={<BookOpen size={17} />} active={activePage === 'learning'} onClick={() => navigate('learning')} /></nav>
    <div className="sidebar-bottom"><NavButton label="Settings" icon={<Settings size={17} />} active={activePage === 'settings'} onClick={() => navigate('settings')} /><div className="profile"><div className="avatar">{initials}</div><span className="profile-email"><b>{userEmail}</b><small>{role === 'owner' ? 'Workspace owner' : 'Workspace member'}</small></span><button className="logout-button" type="button" onClick={() => { onLogout(); onClose() }} aria-label="Sign out" title="Sign out"><LogOut size={16} /></button></div></div>
  </aside>
}

function NavButton({ label, icon, active, onClick }: { label: string; icon: React.ReactNode; active: boolean; onClick: () => void }) {
  return <button type="button" className={`nav-item ${active ? 'active' : ''}`} aria-current={active ? 'page' : undefined} aria-label={label} title={label} onClick={onClick}>{icon}<span>{label}</span></button>
}
