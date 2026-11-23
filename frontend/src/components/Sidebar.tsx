import { Activity, BookOpen, Bot, Bug, ChevronDown, Command, FileSearch, LayoutDashboard, Settings, Shield, Users } from 'lucide-react'

export type AppPage = 'overview' | 'mentor'
type SidebarProps = { activePage: AppPage; onNavigate: (page: AppPage) => void }
const links = [{ label: 'Overview', icon: LayoutDashboard, page: 'overview' as const }, { label: 'Assets', icon: Command }, { label: 'Findings', icon: Bug }, { label: 'Reports', icon: FileSearch }]

export function Sidebar({ activePage, onNavigate }: SidebarProps) {
  return <aside className="sidebar"><div className="brand"><div className="brand-mark"><Shield size={19} strokeWidth={2.4} /></div><span>vulnmate<span className="brand-ai">.ai</span></span></div>
    <button className="workspace"><div className="workspace-icon">A</div><span><b>Acme Security</b><small>Free workspace</small></span><ChevronDown size={15} /></button>
    <div className="nav-label">WORKSPACE</div><nav>{links.map(({ label, icon: Icon, page }) => <a key={label} className={`nav-item ${page === activePage ? 'active' : ''}`} href="#" onClick={(event) => { event.preventDefault(); if (page) onNavigate(page) }}><Icon size={17} /><span>{label}</span>{label === 'Findings' && <span className="nav-count">0</span>}</a>)}</nav>
    <div className="nav-label tools-label">TOOLS</div><nav><a className="nav-item" href="#"><Activity size={17} /><span>Activity</span></a><a className={`nav-item ${activePage === 'mentor' ? 'active' : ''}`} href="#" onClick={(event) => { event.preventDefault(); onNavigate('mentor') }}><Bot size={17} /><span>AI Mentor</span></a><a className="nav-item" href="#"><BookOpen size={17} /><span>Learning center</span></a></nav>
    <div className="sidebar-bottom"><a className="nav-item" href="#"><Users size={17} /><span>Team members</span></a><a className="nav-item" href="#"><Settings size={17} /><span>Settings</span></a><div className="profile"><div className="avatar">JD</div><span><b>Jordan Davis</b><small>Security analyst</small></span><ChevronDown size={15} /></div></div></aside>
}
