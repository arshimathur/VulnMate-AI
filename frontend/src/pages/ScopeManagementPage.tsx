import { FormEvent, useEffect, useMemo, useState } from 'react'
import { AlertTriangle, ArrowLeft, ArrowUpRight, ChevronLeft, ChevronRight, FileCheck2, Plus, ShieldAlert, ShieldCheck, Trash2, X } from 'lucide-react'
import { ConfirmDialog } from '../components/ConfirmDialog'
import { addScopeEvidence, addScopeRule, activateScope, Asset, AuthorizationEvidence, createScope, deleteScopeEvidence, deleteScopeRule, getScope, listAssets, listScopes, revokeScope, Scope, ScopeList, ScopeRule, ScopeRuleEffect, ScopeRuleType, ScopeStatus, updateScope, updateScopeRule, WorkspaceRole } from '../services/api'

type ScopeManagementPageProps = { role: WorkspaceRole }
type PendingDelete = { kind: 'rule'; id: string; label: string } | { kind: 'evidence'; id: string; label: string } | null
const statusOptions: Array<{ value: '' | ScopeStatus | 'expired'; label: string }> = [
  { value: '', label: 'All statuses' }, { value: 'draft', label: 'Draft' }, { value: 'active', label: 'Active' },
  { value: 'expired', label: 'Expired' }, { value: 'revoked', label: 'Revoked' },
]
const SCOPE_PAGE_SIZE = 25

export function ScopeManagementPage({ role }: ScopeManagementPageProps) {
  const owner = role === 'owner'
  const [result, setResult] = useState<ScopeList | null>(null)
  const [assets, setAssets] = useState<Asset[]>([])
  const [activeAssets, setActiveAssets] = useState<Asset[]>([])
  const [loading, setLoading] = useState(true)
  const [listError, setListError] = useState('')
  const [filter, setFilter] = useState<'' | ScopeStatus | 'expired'>('')
  const [scopePage, setScopePage] = useState(0)
  const [selectedId, setSelectedId] = useState<string | null>(null)
  const [selected, setSelected] = useState<Scope | null>(null)
  const [detailLoading, setDetailLoading] = useState(false)
  const [detailError, setDetailError] = useState('')
  const [refreshKey, setRefreshKey] = useState(0)
  const [actionError, setActionError] = useState('')
  const [actionMessage, setActionMessage] = useState('')
  const [createOpen, setCreateOpen] = useState(false)
  const [createExpiry, setCreateExpiry] = useState('')
  const [createAssetId, setCreateAssetId] = useState('')
  const [createBusy, setCreateBusy] = useState(false)
  const [createError, setCreateError] = useState('')
  const [expiryDraft, setExpiryDraft] = useState('')
  const [assetDraft, setAssetDraft] = useState('')
  const [metadataBusy, setMetadataBusy] = useState(false)
  const [ruleType, setRuleType] = useState<ScopeRuleType>('domain')
  const [ruleEffect, setRuleEffect] = useState<ScopeRuleEffect>('include')
  const [ruleValue, setRuleValue] = useState('')
  const [ruleBusy, setRuleBusy] = useState(false)
  const [editingRuleId, setEditingRuleId] = useState<string | null>(null)
  const [editingRuleType, setEditingRuleType] = useState<ScopeRuleType>('domain')
  const [editingRuleEffect, setEditingRuleEffect] = useState<ScopeRuleEffect>('include')
  const [editingRuleValue, setEditingRuleValue] = useState('')
  const [evidenceType, setEvidenceType] = useState<AuthorizationEvidence['evidence_type']>('contract_reference')
  const [referenceCode, setReferenceCode] = useState('')
  const [evidenceValidFrom, setEvidenceValidFrom] = useState('')
  const [evidenceExpiry, setEvidenceExpiry] = useState('')
  const [evidenceBusy, setEvidenceBusy] = useState(false)
  const [pendingDelete, setPendingDelete] = useState<PendingDelete>(null)
  const [deleteBusy, setDeleteBusy] = useState(false)
  const [activationReviewOpen, setActivationReviewOpen] = useState(false)
  const [privateAcknowledged, setPrivateAcknowledged] = useState(false)
  const [activationBusy, setActivationBusy] = useState(false)
  const [revokeOpen, setRevokeOpen] = useState(false)
  const [revokeBusy, setRevokeBusy] = useState(false)

  useEffect(() => {
    let cancelled = false
    setLoading(true)
    setListError('')
    void Promise.all([
      listScopes({ limit: SCOPE_PAGE_SIZE, offset: scopePage * SCOPE_PAGE_SIZE, status: filter || undefined }),
      listAssets({ limit: 100, offset: 0 }),
      listAssets({ limit: 100, offset: 0, status: 'active' }),
    ]).then(([scopes, assetList, activeAssetList]) => {
      if (!cancelled) { setResult(scopes); setAssets(assetList.items); setActiveAssets(activeAssetList.items) }
    }).catch(() => {
      if (!cancelled) setListError('Scopes and assets could not be loaded for this workspace. Please try again.')
    }).finally(() => { if (!cancelled) setLoading(false) })
    return () => { cancelled = true }
  }, [filter, refreshKey, scopePage])

  useEffect(() => {
    if (!selectedId) { setSelected(null); return }
    let cancelled = false
    setDetailLoading(true)
    setDetailError('')
    void getScope(selectedId).then((scope) => {
      if (!cancelled) { setSelected(scope); setExpiryDraft(toLocalInput(scope.expires_at)); setAssetDraft(scope.asset_id ?? '') }
    }).catch(() => { if (!cancelled) { setSelected(null); setDetailError('This scope is unavailable in the selected workspace.') } })
      .finally(() => { if (!cancelled) setDetailLoading(false) })
    return () => { cancelled = true }
  }, [selectedId, refreshKey])

  const assetNames = useMemo(() => new Map(assets.map((asset) => [asset.id, asset.display_value])), [assets])
  const linkedAssetUnavailable = Boolean(selected?.asset_id && !activeAssets.some((asset) => asset.id === selected.asset_id))
  const canEdit = owner && selected?.status === 'draft'
  const effectiveStatus = selected?.effective_status
  const scopePageCount = Math.max(1, Math.ceil((result?.total ?? 0) / SCOPE_PAGE_SIZE))

  async function refreshSelected(scope: Scope) {
    setSelected(scope)
    setSelectedId(scope.id)
    setExpiryDraft(toLocalInput(scope.expires_at))
    setAssetDraft(scope.asset_id ?? '')
    setRefreshKey((value) => value + 1)
  }

  async function submitCreate(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setCreateBusy(true); setCreateError('')
    try {
      const scope = await createScope({ asset_id: createAssetId || null, expires_at: createExpiry ? new Date(createExpiry).toISOString() : null })
      setCreateOpen(false); setCreateExpiry(''); setCreateAssetId(''); setActionMessage('Draft scope created. Add explicit rules and evidence before activation.')
      setSelectedId(scope.id); setRefreshKey((value) => value + 1)
    } catch (error) { setCreateError(messageOf(error, 'The draft scope could not be created.')) }
    finally { setCreateBusy(false) }
  }

  async function saveMetadata() {
    if (!selected) return
    setMetadataBusy(true); setActionError(''); setActionMessage('')
    try {
      const updated = await updateScope(selected.id, { asset_id: assetDraft || null, expires_at: expiryDraft ? new Date(expiryDraft).toISOString() : null })
      await refreshSelected(updated); setActionMessage('Draft scope details saved.')
    } catch (error) { setActionError(messageOf(error, 'Scope details could not be saved.')) }
    finally { setMetadataBusy(false) }
  }

  async function submitRule(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!selected) return
    setRuleBusy(true); setActionError(''); setActionMessage('')
    try {
      const updated = await addScopeRule(selected.id, { rule_type: ruleType, effect: ruleEffect, value: ruleValue.trim() })
      await refreshSelected(updated); setRuleValue(''); setActionMessage('Scope rule added.')
    } catch (error) { setActionError(messageOf(error, 'The rule was rejected. Check its type and canonical value.')) }
    finally { setRuleBusy(false) }
  }

  function beginRuleEdit(rule: ScopeRule) {
    setEditingRuleId(rule.id); setEditingRuleType(rule.rule_type); setEditingRuleEffect(rule.effect); setEditingRuleValue(rule.canonical_value)
  }

  async function saveRuleEdit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!selected || !editingRuleId) return
    setRuleBusy(true); setActionError('')
    try {
      const updated = await updateScopeRule(selected.id, editingRuleId, { rule_type: editingRuleType, effect: editingRuleEffect, value: editingRuleValue.trim() })
      await refreshSelected(updated); setEditingRuleId(null); setActionMessage('Scope rule updated.')
    } catch (error) { setActionError(messageOf(error, 'The rule could not be updated.')) }
    finally { setRuleBusy(false) }
  }

  async function submitEvidence(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!selected) return
    setEvidenceBusy(true); setActionError(''); setActionMessage('')
    try {
      await addScopeEvidence(selected.id, {
        evidence_type: evidenceType, reference_code: referenceCode.trim(),
        valid_from: evidenceValidFrom ? new Date(evidenceValidFrom).toISOString() : null,
        expires_at: evidenceExpiry ? new Date(evidenceExpiry).toISOString() : null,
      })
      const updated = await getScope(selected.id); await refreshSelected(updated)
      setReferenceCode(''); setEvidenceValidFrom(''); setEvidenceExpiry(''); setActionMessage('Evidence metadata added to the draft.')
    } catch (error) { setActionError(messageOf(error, 'Evidence metadata could not be added.')) }
    finally { setEvidenceBusy(false) }
  }

  async function confirmDelete() {
    if (!selected || !pendingDelete) return
    setDeleteBusy(true); setActionError('')
    try {
      if (pendingDelete.kind === 'rule') await deleteScopeRule(selected.id, pendingDelete.id)
      else await deleteScopeEvidence(selected.id, pendingDelete.id)
      const updated = await getScope(selected.id); await refreshSelected(updated)
      setPendingDelete(null); setActionMessage(pendingDelete.kind === 'rule' ? 'Rule removed from the draft.' : 'Evidence metadata removed from the draft.')
    } catch (error) { setActionError(messageOf(error, 'The draft item could not be removed.')) }
    finally { setDeleteBusy(false) }
  }

  async function confirmActivation() {
    if (!selected) return
    setActivationBusy(true); setActionError('')
    try {
      const activated = await activateScope(selected.id, privateAcknowledged)
      setActivationReviewOpen(false); setPrivateAcknowledged(false); await refreshSelected(activated)
      setActionMessage(activated.effective_status === 'active' ? 'The backend confirmed this scope is active.' : 'The backend did not confirm an active scope.')
    } catch (error) { setActionError(messageOf(error, 'The scope could not be activated. Review the backend validation requirements.')) }
    finally { setActivationBusy(false) }
  }

  async function confirmRevoke() {
    if (!selected) return
    setRevokeBusy(true); setActionError('')
    try {
      const revoked = await revokeScope(selected.id)
      setRevokeOpen(false); await refreshSelected(revoked); setActionMessage('The backend confirmed this scope was revoked.')
    } catch (error) { setActionError(messageOf(error, 'The scope could not be revoked.')) }
    finally { setRevokeBusy(false) }
  }

  return <div className="page-content scope-page">
    <div className="page-heading-row"><div><p className="eyebrow">EXPLICIT AUTHORIZATION</p><h1>Scopes</h1><p>Scopes define explicit boundaries. Assets and evidence alone do not authorize assessment.</p></div>{owner && <button className="primary-button" onClick={() => { setCreateError(''); setCreateOpen(true) }}><Plus size={16} /> New draft scope</button>}</div>
    {(actionError || actionMessage) && <p className={actionError ? 'feedback-error' : 'feedback-success'} role={actionError ? 'alert' : 'status'}>{actionError || actionMessage}</p>}
    <div className="scope-filter-row"><label className="filter-field"><span>Status</span><select value={filter} onChange={(event) => { setSelectedId(null); setScopePage(0); setFilter(event.target.value as typeof filter) }}>{statusOptions.map((option) => <option value={option.value} key={option.value || 'all'}>{option.label}</option>)}</select></label><span className="scope-count">{result?.total ?? 0} scope{result?.total === 1 ? '' : 's'}</span></div>
    <div className="scope-workspace-grid">
      <section className="panel scope-list-panel">
        {loading ? <div className="loading-state" role="status">Loading scopes…</div> : listError ? <div className="empty-panel error-panel"><b>Unable to load scopes</b><span>{listError}</span><button className="secondary-button" onClick={() => setRefreshKey((value) => value + 1)}>Try again</button></div> : result?.items.length ? <><div className="scope-list">{result.items.map((scope) => <button key={scope.id} className={`scope-list-item ${selectedId === scope.id ? 'selected' : ''}`} onClick={() => { setActionError(''); setActionMessage(''); setSelectedId(scope.id) }}><span className={`scope-list-icon ${scope.effective_status}`}><FileCheck2 size={16} /></span><span className="scope-list-copy"><b>{scope.asset_id ? assetNames.get(scope.asset_id) ?? 'Associated asset' : 'Unlinked scope'}</b><small>Expires {scope.expires_at ? formatDate(scope.expires_at) : 'not set'}</small></span><ScopeBadge status={scope.effective_status} /><ChevronRight size={15} /></button>)}</div><div className="pagination-row"><span>Page {scopePage + 1} of {scopePageCount}</span><div><button className="secondary-button compact" aria-label="Previous scope page" disabled={scopePage === 0} onClick={() => { setSelectedId(null); setScopePage((value) => Math.max(0, value - 1)) }}><ChevronLeft size={15} /></button><button className="secondary-button compact" aria-label="Next scope page" disabled={scopePage + 1 >= scopePageCount} onClick={() => { setSelectedId(null); setScopePage((value) => value + 1) }}><ChevronRight size={15} /></button></div></div></> : <div className="empty-panel"><span className="empty-icon"><FileCheck2 size={18} /></span><b>No scopes to display</b><span>{filter ? 'No scopes match this status filter.' : 'Create a draft scope when you are ready to define explicit assessment boundaries.'}</span>{owner && !filter && <button className="secondary-button" onClick={() => setCreateOpen(true)}><Plus size={14} /> Create draft</button>}</div>}
      </section>

      <section className="panel scope-detail-panel">
        {!selectedId ? <div className="scope-placeholder"><ShieldCheck size={25} /><b>Select a scope</b><span>Review its lifecycle, rules, evidence expiry, and associated asset.</span></div> : detailLoading ? <div className="loading-state" role="status">Loading scope details…</div> : detailError ? <div className="empty-panel error-panel"><b>Scope unavailable</b><span>{detailError}</span><button className="secondary-button" onClick={() => setSelectedId(null)}><ArrowLeft size={14} /> Back to scopes</button></div> : selected ? <>
          <div className="scope-detail-heading"><div><button className="text-button back-link" onClick={() => setSelectedId(null)}><ArrowLeft size={14} /> All scopes</button><p className="eyebrow">SCOPE DETAILS</p><h2>{selected.asset_id ? assetNames.get(selected.asset_id) ?? 'Associated asset' : 'Unlinked scope'}</h2></div><ScopeBadge status={effectiveStatus ?? selected.status} /></div>
          <p className="scope-safety-note"><ShieldAlert size={15} /> Lifecycle status only. This page does not perform scans or independently verify authorization evidence.</p>
          <div className="scope-meta-grid"><div><span>Scope expiry</span><b>{selected.expires_at ? formatDate(selected.expires_at) : 'Not set'}</b></div><div><span>Associated asset</span><b>{selected.asset_id ? assetNames.get(selected.asset_id) ?? 'Unavailable' : 'None'}</b></div><div><span>Created</span><b>{formatDate(selected.created_at)}</b></div><div><span>Updated</span><b>{formatDate(selected.updated_at)}</b></div></div>

          {canEdit && <section className="scope-editor-block"><h3>Draft settings</h3><div className="draft-settings"><label>Associated active asset<select value={assetDraft} onChange={(event) => setAssetDraft(event.target.value)}><option value="">No associated asset</option>{linkedAssetUnavailable && selected.asset_id && <option value={selected.asset_id}>{assetNames.get(selected.asset_id) ?? 'Unavailable asset'} · no longer active</option>}{activeAssets.map((asset) => <option key={asset.id} value={asset.id}>{asset.display_value} · {asset.asset_type.replace('_', ' ')}</option>)}</select></label><label>Scope expiry<input type="datetime-local" value={expiryDraft} onChange={(event) => setExpiryDraft(event.target.value)} /></label><button className="secondary-button" onClick={() => { void saveMetadata() }} disabled={metadataBusy}>{metadataBusy ? 'Saving…' : 'Save draft settings'}</button></div></section>}

          <section className="scope-editor-block"><div className="block-heading"><div><h3>Rules</h3><p>Exact canonical targets only. Exclusions always take precedence.</p></div><span className="count-chip">{selected.rules.length}</span></div>
            {selected.rules.length ? <div className="rule-list">{selected.rules.map((rule) => <div className={`rule-card ${rule.effect}`} key={rule.id}>{editingRuleId === rule.id ? <form className="rule-edit-form" onSubmit={(event) => { void saveRuleEdit(event) }}><div className="form-row"><label>Type<select value={editingRuleType} onChange={(event) => setEditingRuleType(event.target.value as ScopeRuleType)}>{ruleTypeOptions()}</select></label><label>Effect<select value={editingRuleEffect} onChange={(event) => setEditingRuleEffect(event.target.value as ScopeRuleEffect)}><option value="include">Include</option><option value="exclude">Exclude</option></select></label></div><label>Canonical target<input required maxLength={2048} value={editingRuleValue} onChange={(event) => setEditingRuleValue(event.target.value)} /></label><div className="inline-actions"><button className="secondary-button compact" type="button" onClick={() => setEditingRuleId(null)}>Cancel</button><button className="primary-button compact" disabled={ruleBusy}>{ruleBusy ? 'Saving…' : 'Save rule'}</button></div></form> : <><div><span className={`rule-effect-label ${rule.effect}`}>{rule.effect === 'include' ? 'Include' : 'Exclude'}</span><small>{rule.rule_type.toUpperCase()}</small></div><b>{rule.canonical_value}</b>{canEdit && <div className="rule-actions"><button className="text-button" onClick={() => beginRuleEdit(rule)}>Edit</button><button className="icon-button danger-icon" aria-label="Remove rule" onClick={() => setPendingDelete({ kind: 'rule', id: rule.id, label: rule.canonical_value })}><Trash2 size={14} /></button></div>}</>}</div>)}</div> : <div className="inline-empty">No rules have been added yet.</div>}
            {canEdit && <form className="add-rule-form" onSubmit={(event) => { void submitRule(event) }}><div className="form-row"><label>Type<select value={ruleType} onChange={(event) => setRuleType(event.target.value as ScopeRuleType)}>{ruleTypeOptions()}</select></label><label>Effect<select value={ruleEffect} onChange={(event) => setRuleEffect(event.target.value as ScopeRuleEffect)}><option value="include">Include</option><option value="exclude">Exclude</option></select></label></div><label>Target value<input required maxLength={2048} value={ruleValue} onChange={(event) => setRuleValue(event.target.value)} placeholder={ruleType === 'domain' ? 'example.com' : ruleType === 'ip' ? '8.8.8.8' : ruleType === 'cidr' ? '8.8.8.0/24' : 'https://example.com/path'} /></label><button className="secondary-button" disabled={ruleBusy}><Plus size={14} /> {ruleBusy ? 'Adding…' : 'Add rule'}</button></form>}
          </section>

          <section className="scope-editor-block"><div className="block-heading"><div><h3>Authorization evidence metadata</h3><p>References and dates only; a person must verify the underlying authorization.</p></div><span className="count-chip">{selected.evidence.length}</span></div>
            {selected.evidence.length ? <div className="evidence-list">{selected.evidence.map((evidence) => <div className="evidence-card" key={evidence.id}><span className="evidence-icon"><FileCheck2 size={15} /></span><div><b>{evidence.reference_code}</b><small>{evidence.evidence_type.replace(/_/g, ' ')} · Expires {evidence.expires_at ? formatDate(evidence.expires_at) : 'No expiry recorded'}</small></div>{canEdit && <button className="icon-button danger-icon" aria-label="Remove evidence" onClick={() => setPendingDelete({ kind: 'evidence', id: evidence.id, label: evidence.reference_code })}><Trash2 size={14} /></button>}</div>)}</div> : <div className="inline-empty">No evidence metadata has been attached.</div>}
            {canEdit && <form className="evidence-form" onSubmit={(event) => { void submitEvidence(event) }}><h4>Add evidence reference</h4><div className="form-row"><label>Reference type<select value={evidenceType} onChange={(event) => setEvidenceType(event.target.value as AuthorizationEvidence['evidence_type'])}><option value="contract_reference">Contract reference</option><option value="ticket_reference">Ticket reference</option><option value="email_reference">Email reference</option><option value="other_reference">Other reference</option></select></label><label>Reference code<input required maxLength={255} value={referenceCode} onChange={(event) => setReferenceCode(event.target.value)} /></label></div><div className="form-row"><label>Valid from <span className="optional">Optional</span><input type="datetime-local" value={evidenceValidFrom} onChange={(event) => setEvidenceValidFrom(event.target.value)} /></label><label>Evidence expiry <input required type="datetime-local" value={evidenceExpiry} onChange={(event) => setEvidenceExpiry(event.target.value)} /></label></div><p className="helper-text">Evidence must be current when activating the scope. Expiry is checked again when evaluating a target.</p><button className="secondary-button" disabled={evidenceBusy}><Plus size={14} /> {evidenceBusy ? 'Adding…' : 'Add evidence'}</button></form>}
          </section>

          {canEdit && <section className="scope-activation-block"><div><b>Ready for review?</b><span>Activation is validated by the backend and makes this scope immutable.</span></div><button className="primary-button" disabled={!selected.rules.some((rule) => rule.effect === 'include') || !selected.evidence.length || !selected.expires_at} onClick={() => { setPrivateAcknowledged(false); setActivationReviewOpen(true) }}>Review activation <ArrowUpRight size={14} /></button></section>}
          {owner && selected.status === 'active' && effectiveStatus === 'active' && <section className="scope-activation-block revoke-block"><div><b>Revoke this scope</b><span>Revocation is terminal and stops future authorization decisions.</span></div><button className="secondary-button danger-outline" onClick={() => setRevokeOpen(true)}><X size={14} /> Revoke scope</button></section>}
          {effectiveStatus === 'expired' && <p className="warning-note"><AlertTriangle size={15} /> This scope has expired and cannot authorize future assessment.</p>}
        </> : null}
      </section>
    </div>

    {createOpen && <div className="dialog-backdrop" role="presentation"><section className="dialog-card form-dialog" role="dialog" aria-modal="true" aria-labelledby="create-scope-title"><button className="dialog-close" aria-label="Close dialog" type="button" onClick={() => setCreateOpen(false)} disabled={createBusy}><X size={17} /></button><p className="eyebrow">SCOPE MANAGEMENT</p><h2 id="create-scope-title">Create a draft scope</h2><p className="dialog-description">A draft is not authorization. Add explicit rules and current evidence before requesting activation.</p><form className="form-stack" onSubmit={(event) => { void submitCreate(event) }}><label>Associated active asset <span className="optional">Optional</span><select value={createAssetId} onChange={(event) => setCreateAssetId(event.target.value)}><option value="">No associated asset</option>{activeAssets.map((asset) => <option key={asset.id} value={asset.id}>{asset.display_value}</option>)}</select></label><label>Scope expiry<input required type="datetime-local" value={createExpiry} onChange={(event) => setCreateExpiry(event.target.value)} /></label>{createError && <p className="form-error" role="alert">{createError}</p>}<div className="dialog-actions"><button type="button" className="secondary-button" onClick={() => setCreateOpen(false)} disabled={createBusy}>Cancel</button><button className="primary-button" disabled={createBusy}>{createBusy ? 'Creating…' : 'Create draft'}</button></div></form></section></div>}

    {activationReviewOpen && selected && <ActivationReview scope={selected} assetName={selected.asset_id ? assetNames.get(selected.asset_id) : undefined} acknowledged={privateAcknowledged} onAcknowledge={setPrivateAcknowledged} busy={activationBusy} onActivate={() => { void confirmActivation() }} onClose={() => !activationBusy && setActivationReviewOpen(false)} />}
    {revokeOpen && selected && <ConfirmDialog title="Revoke this scope?" description={<><p>Revocation is permanent. <b>{selected.rules.filter((rule) => rule.effect === 'include').length}</b> included rule(s) will stop authorizing future assessment.</p><p>This change is recorded in the workspace audit history.</p></>} confirmLabel="Revoke scope" busy={revokeBusy} onConfirm={() => { void confirmRevoke() }} onClose={() => !revokeBusy && setRevokeOpen(false)} />}
    {pendingDelete && <ConfirmDialog title={`Remove ${pendingDelete.kind === 'rule' ? 'this rule' : 'this evidence reference'}?`} description={<p><b>{pendingDelete.label}</b> will be removed from this draft. Active scopes are immutable.</p>} confirmLabel="Remove from draft" busy={deleteBusy} onConfirm={() => { void confirmDelete() }} onClose={() => !deleteBusy && setPendingDelete(null)} />}
  </div>
}

function ActivationReview({ scope, assetName, acknowledged, onAcknowledge, busy, onActivate, onClose }: {
  scope: Scope; assetName?: string; acknowledged: boolean; onAcknowledge: (value: boolean) => void; busy: boolean; onActivate: () => void; onClose: () => void
}) {
  const includes = scope.rules.filter((rule) => rule.effect === 'include')
  const excludes = scope.rules.filter((rule) => rule.effect === 'exclude')
  return <div className="dialog-backdrop" role="presentation"><section className="dialog-card activation-dialog" role="dialog" aria-modal="true" aria-labelledby="activation-title"><button className="dialog-close" type="button" aria-label="Close dialog" onClick={onClose} disabled={busy}><X size={17} /></button><p className="eyebrow">OWNER REVIEW</p><h2 id="activation-title">Review scope activation</h2><p className="dialog-description">Confirm the explicit boundaries and dates. The backend performs final validation.</p><div className="review-meta"><div><span>Associated asset</span><b>{assetName ?? 'None'}</b></div><div><span>Scope expiry</span><b>{scope.expires_at ? formatDateTime(scope.expires_at) : 'Not set'}</b></div></div><div className="review-rule-groups"><ReviewRuleGroup title="Included targets" tone="include" rules={includes} /><ReviewRuleGroup title="Excluded targets" tone="exclude" rules={excludes} /></div><section className="review-evidence"><h3>Evidence expiry</h3>{scope.evidence.length ? scope.evidence.map((item) => <div className="review-evidence-row" key={item.id}><span><b>{item.reference_code}</b><small>{item.evidence_type.replace(/_/g, ' ')}</small></span><b>{item.expires_at ? formatDateTime(item.expires_at) : 'No expiry — activation will fail'}</b></div>) : <p>No evidence metadata — activation will fail.</p>}</section><label className="acknowledgement-check"><input type="checkbox" checked={acknowledged} onChange={(event) => onAcknowledge(event.target.checked)} /><span><b>Owner acknowledgement for private networks</b><small>Check only if you explicitly authorize RFC1918/IPv6 ULA targets included in this scope. This is unchecked by default; the backend will reject missing acknowledgement when required.</small></span></label><div className="review-warning"><AlertTriangle size={15} /><span>Evidence references are metadata and do not prove authorization. Verify the source documents separately.</span></div><div className="dialog-actions"><button className="secondary-button" onClick={onClose} disabled={busy}>Back to draft</button><button className="primary-button" onClick={onActivate} disabled={busy || includes.length === 0 || !scope.expires_at || scope.evidence.length === 0}>{busy ? 'Validating…' : 'Request activation'}</button></div></section></div>
}

function ReviewRuleGroup({ title, tone, rules }: { title: string; tone: ScopeRuleEffect; rules: ScopeRule[] }) {
  return <section className={`review-rule-group ${tone}`}><h3>{title}<span>{rules.length}</span></h3>{rules.length ? rules.map((rule) => <div className="review-rule-row" key={rule.id}><small>{rule.rule_type.toUpperCase()}</small><code>{rule.canonical_value}</code></div>) : <p>None</p>}</section>
}

function ScopeBadge({ status }: { status: Scope['effective_status'] }) {
  return <span className={`status-badge scope-status ${status}`}>{status[0].toUpperCase() + status.slice(1)}</span>
}

function ruleTypeOptions() {
  return <><option value="domain">Domain</option><option value="ip">IP address</option><option value="cidr">CIDR range</option><option value="web_url">Web URL</option></>
}

function toLocalInput(value: string | null): string {
  if (!value) return ''
  const date = new Date(value)
  if (Number.isNaN(date.valueOf())) return ''
  const local = new Date(date.getTime() - date.getTimezoneOffset() * 60_000)
  return local.toISOString().slice(0, 16)
}

function formatDate(value: string): string {
  const date = new Date(value)
  return Number.isNaN(date.valueOf()) ? 'Unknown' : date.toLocaleDateString(undefined, { year: 'numeric', month: 'short', day: 'numeric' })
}

function formatDateTime(value: string): string {
  const date = new Date(value)
  return Number.isNaN(date.valueOf()) ? 'Unknown' : date.toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' })
}

function messageOf(error: unknown, fallback: string): string { return error instanceof Error ? error.message : fallback }
