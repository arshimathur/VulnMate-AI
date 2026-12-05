import { FormEvent, useEffect, useState } from 'react'
import { KeyRound, Plus, RefreshCw, Save, Settings2, Trash2, Users } from 'lucide-react'
import { ConfirmDialog } from '../components/ConfirmDialog'
import { addWorkspaceMember, listWorkspaceMembers, removeWorkspaceMember, renameWorkspace, updateWorkspaceMember, WorkspaceMember, WorkspaceRole } from '../services/api'

type SettingsPageProps = { workspaceId: string; workspaceName: string; userEmail: string; role: WorkspaceRole; onWorkspaceRenamed: (name: string) => void }

export function SettingsPage({ workspaceId, workspaceName, userEmail, role, onWorkspaceRenamed }: SettingsPageProps) {
  const owner = role === 'owner'
  const [name, setName] = useState(workspaceName)
  const [members, setMembers] = useState<WorkspaceMember[]>([])
  const [membersLoading, setMembersLoading] = useState(false)
  const [membersError, setMembersError] = useState('')
  const [notice, setNotice] = useState('')
  const [error, setError] = useState('')
  const [saving, setSaving] = useState(false)
  const [userId, setUserId] = useState('')
  const [newRole, setNewRole] = useState<WorkspaceRole>('member')
  const [memberBusyId, setMemberBusyId] = useState('')
  const [pendingRemove, setPendingRemove] = useState<WorkspaceMember | null>(null)
  const [reload, setReload] = useState(0)

  useEffect(() => { setName(workspaceName) }, [workspaceId, workspaceName])
  useEffect(() => {
    if (!owner) { setMembers([]); return }
    let cancelled = false
    setMembersLoading(true); setMembersError('')
    void listWorkspaceMembers().then((result) => { if (!cancelled) setMembers(result) })
      .catch((reason: unknown) => { if (!cancelled) setMembersError(reason instanceof Error ? reason.message : 'Workspace members could not be loaded.') })
      .finally(() => { if (!cancelled) setMembersLoading(false) })
    return () => { cancelled = true }
  }, [owner, workspaceId, reload])

  async function saveName(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); setSaving(true); setError(''); setNotice('')
    try { await renameWorkspace(name.trim()); onWorkspaceRenamed(name.trim()); setNotice('Workspace name updated.') }
    catch (reason) { setError(reason instanceof Error ? reason.message : 'Workspace settings could not be saved.') }
    finally { setSaving(false) }
  }

  async function addMember(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); setMemberBusyId('new'); setError(''); setNotice('')
    try { const created = await addWorkspaceMember(userId.trim(), newRole); setMembers((current) => [...current, created].sort((a, b) => a.email.localeCompare(b.email))); setUserId(''); setNotice('Existing user added to this workspace.') }
    catch (reason) { setError(reason instanceof Error ? reason.message : 'The user could not be added. Confirm the user ID and workspace access.') }
    finally { setMemberBusyId('') }
  }

  async function changeRole(member: WorkspaceMember, nextRole: WorkspaceRole) {
    setMemberBusyId(member.user_id); setError(''); setNotice('')
    try { const updated = await updateWorkspaceMember(member.user_id, nextRole); setMembers((current) => current.map((item) => item.user_id === updated.user_id ? updated : item)); setNotice(`Role updated for ${updated.email}.`) }
    catch (reason) { setError(reason instanceof Error ? reason.message : 'The member role could not be changed.'); setReload((value) => value + 1) }
    finally { setMemberBusyId('') }
  }

  async function confirmRemove() {
    if (!pendingRemove) return
    setMemberBusyId(pendingRemove.user_id); setError('')
    try { await removeWorkspaceMember(pendingRemove.user_id); setMembers((current) => current.filter((member) => member.user_id !== pendingRemove.user_id)); setNotice('Workspace membership removed.'); setPendingRemove(null) }
    catch (reason) { setError(reason instanceof Error ? reason.message : 'Membership could not be removed.') }
    finally { setMemberBusyId('') }
  }

  return <div className="page-content feature-page settings-page"><div className="page-heading-row"><div><p className="eyebrow">WORKSPACE PREFERENCES</p><h1>Settings</h1><p>Account and workspace controls supported by the current backend.</p></div></div>
    {(notice || error) && <p className={error ? 'feedback-error' : 'feedback-success'} role={error ? 'alert' : 'status'}>{error || notice}</p>}
    <section className="panel settings-section"><div className="settings-section-title"><span><KeyRound size={17} /></span><div><h2>Account</h2><p>Signed-in identity for this browser session.</p></div></div><div className="settings-account-row"><label>Email address<input value={userEmail} readOnly /></label><span className="settings-readonly-note">Account email and password changes are not exposed by the current API.</span></div></section>
    <section className="panel settings-section"><div className="settings-section-title"><span><Settings2 size={17} /></span><div><h2>Workspace</h2><p>Workspace configuration and role.</p></div></div>{owner ? <form className="settings-workspace-form" onSubmit={(event) => void saveName(event)}><label>Workspace name<input value={name} minLength={1} maxLength={120} onChange={(event) => setName(event.target.value)} required /></label><button className="primary-button" disabled={saving || !name.trim() || name.trim() === workspaceName}><Save size={14} /> {saving ? 'Saving…' : 'Save name'}</button></form> : <div className="settings-member-view"><b>{workspaceName}</b><span>Role: Member · Workspace settings are managed by an owner.</span></div>}</section>
    {owner && <section className="panel settings-section"><div className="settings-section-title"><span><Users size={17} /></span><div><h2>Workspace members</h2><p>Manage existing VulnMate accounts. This does not create accounts or enable public registration.</p></div><button className="secondary-button" onClick={() => setReload((value) => value + 1)} disabled={membersLoading}><RefreshCw size={14} /> Refresh</button></div>
      <form className="add-member-form" onSubmit={(event) => void addMember(event)}><label>User ID<input value={userId} onChange={(event) => setUserId(event.target.value)} placeholder="Existing account UUID" required /></label><label>Role<select value={newRole} onChange={(event) => setNewRole(event.target.value as WorkspaceRole)}><option value="member">Member</option><option value="owner">Owner</option></select></label><button className="primary-button" disabled={memberBusyId === 'new'}><Plus size={14} /> Add existing user</button><p>Backend membership creation requires the existing account’s user ID; there is no email lookup or invitation endpoint.</p></form>
      {membersLoading ? <div className="loading-state">Loading workspace members…</div> : membersError ? <div className="notice error" role="alert"><span>{membersError}</span><button className="secondary-button" onClick={() => setReload((value) => value + 1)}>Try again</button></div> : members.length ? <div className="member-table-wrap"><table className="data-table member-table"><thead><tr><th>Member</th><th>Added</th><th>Role</th><th>Actions</th></tr></thead><tbody>{members.map((member) => <tr key={member.user_id}><td><b>{member.email}</b><small className="member-id">{member.user_id}</small></td><td>{new Date(member.created_at).toLocaleDateString()}</td><td><select aria-label={`Role for ${member.email}`} value={member.role} disabled={memberBusyId === member.user_id} onChange={(event) => void changeRole(member, event.target.value as WorkspaceRole)}><option value="owner">Owner</option><option value="member">Member</option></select></td><td><button className="icon-button danger-action" aria-label={`Remove ${member.email}`} title="Remove member" disabled={memberBusyId === member.user_id} onClick={() => setPendingRemove(member)}><Trash2 size={15} /></button></td></tr>)}</tbody></table></div> : <div className="empty-panel"><Users size={18} /><b>No workspace members found</b><span>Refresh to load the current workspace membership list.</span></div>}
    </section>}
    {pendingRemove && <ConfirmDialog title="Remove workspace member?" description={<p>Remove <b>{pendingRemove.email}</b> from this workspace? Their user account and other memberships will remain unchanged. The last owner cannot be removed.</p>} confirmLabel="Remove member" busy={memberBusyId === pendingRemove.user_id} onConfirm={() => void confirmRemove()} onClose={() => setPendingRemove(null)} />}
  </div>
}
