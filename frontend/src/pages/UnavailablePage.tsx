import { ArrowRight, Database, FileSearch, ShieldAlert } from 'lucide-react'
import { AppPage } from '../components/Sidebar'

const details: Record<'findings' | 'reports' | 'activity', { title: string; eyebrow: string; summary: string; dependency: string }> = {
  findings: { title: 'Findings', eyebrow: 'VULNERABILITY MANAGEMENT', summary: 'Review, triage, and remediate verified assessment findings.', dependency: 'A findings data model and workspace-scoped findings API are not implemented yet. No findings are generated from assets or scopes.' },
  reports: { title: 'Reports', eyebrow: 'ASSESSMENT REPORTS', summary: 'Executive summaries and technical assessment reports.', dependency: 'Report records, detail APIs, and PDF export are not implemented yet. No reports or summaries are fabricated.' },
  activity: { title: 'Activity', eyebrow: 'WORKSPACE AUDIT TRAIL', summary: 'Security-sensitive workspace actions and audit history.', dependency: 'The backend writes append-only audit events, but does not provide a workspace-scoped audit read endpoint yet. No activity feed is synthesized.' },
}

export function UnavailablePage({ page, onNavigate }: { page: 'findings' | 'reports' | 'activity'; onNavigate: (page: AppPage) => void }) {
  const item = details[page]
  const Icon = page === 'activity' ? Database : page === 'reports' ? FileSearch : ShieldAlert
  return <div className="page-content feature-page"><div className="page-heading-row"><div><p className="eyebrow">{item.eyebrow}</p><h1>{item.title}</h1><p>{item.summary}</p></div></div><section className="panel unavailable-feature"><span className="unavailable-feature-icon"><Icon size={22} /></span><h2>This feature is not connected yet</h2><p>{item.dependency}</p><div className="unavailable-feature-actions"><button className="secondary-button" onClick={() => onNavigate('assets')}>Open assets <ArrowRight size={14} /></button><button className="secondary-button" onClick={() => onNavigate('scopes')}>Review scopes <ArrowRight size={14} /></button></div></section></div>
}
