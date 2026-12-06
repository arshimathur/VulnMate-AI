import { useEffect, useState } from 'react'
import { AlertTriangle, Check, Clock3, Database, Info, Play, Plus, Radar, RefreshCw, ShieldCheck, XCircle } from 'lucide-react'
import { ConfirmDialog } from '../components/ConfirmDialog'
import { Assessment, AssessmentStatus, AssessmentType, Asset, Scope, cancelAssessment, confirmAssessmentAuthorization, createAssessment, listAssessments, listAssets, listEligibleScopesForAsset, listScopes, startAssessment } from '../services/api'

const statusLabel: Record<AssessmentStatus, string> = { draft: 'Draft', pending_authorization: 'Pending authorization', queued: 'Queued', running: 'Running', completed: 'Completed', failed: 'Failed', cancelled: 'Cancelled' }
const typeLabel: Record<AssessmentType, string> = { web_baseline: 'Web configuration baseline', tls_observation: 'TLS certificate observation', configuration_review: 'Configuration review' }

export function ScansPage({ role = 'member' }: { role?: 'owner' | 'member' }) {
  const [assets, setAssets] = useState<Asset[]>([]); const [scopes, setScopes] = useState<Scope[]>([]); const [assessments, setAssessments] = useState<Assessment[]>([])
  const [eligibleScopes, setEligibleScopes] = useState<Scope[]>([]); const [scopeLoading, setScopeLoading] = useState(false); const [scopeError, setScopeError] = useState('')
  const [assetId, setAssetId] = useState(''); const [scopeId, setScopeId] = useState(''); const [assessmentType, setAssessmentType] = useState<AssessmentType>('web_baseline')
  const [selected, setSelected] = useState<Assessment | null>(null); const [review, setReview] = useState<Assessment | null>(null)
  const [loading, setLoading] = useState(true); const [busy, setBusy] = useState(false); const [error, setError] = useState(''); const [notice, setNotice] = useState(''); const [reload, setReload] = useState(0)
  const activeAsset = assets.find((item) => item.id === assetId); const activeScope = eligibleScopes.find((item) => item.id === scopeId)
  const authorizedScope = activeScope?.effective_status === 'active' && activeScope.asset_id === assetId
  useEffect(() => {
    let cancelled = false
    setLoading(true); setError(''); setSelected(null); setReview(null)
    void Promise.all([listAssets({ limit: 100, status: 'active' }), listScopes({ limit: 100 }), listAssessments({ limit: 100 })])
      .then(([assetRows, scopeRows, assessmentRows]) => { if (!cancelled) { setAssets(assetRows.items); setScopes(scopeRows.items); setAssessments(assessmentRows.items); setAssetId((current) => assetRows.items.some((item) => item.id === current) ? current : ''); setScopeId(''); setEligibleScopes([]) } })
      .catch((reason: unknown) => { if (!cancelled) setError(reason instanceof Error ? reason.message : 'Assessment workspace could not be loaded.') })
      .finally(() => { if (!cancelled) setLoading(false) })
    return () => { cancelled = true }
  }, [reload])

  useEffect(() => {
    let cancelled = false
    setScopeId(''); setEligibleScopes([]); setScopeError('')
    if (!assetId) { setScopeLoading(false); return () => { cancelled = true } }
    setScopeLoading(true)
    void listEligibleScopesForAsset(assetId)
      .then((items) => { if (!cancelled) setEligibleScopes(items) })
      .catch((reason: unknown) => { if (!cancelled) setScopeError(reason instanceof Error ? reason.message : 'Eligible scopes could not be loaded.') })
      .finally(() => { if (!cancelled) setScopeLoading(false) })
    return () => { cancelled = true }
  }, [assetId, reload])

  async function refreshAssessment(id: string) {
    const rows = await listAssessments({ limit: 100 })
    setAssessments(rows.items)
    setSelected(rows.items.find((item) => item.id === id) ?? null)
  }
  async function createDraft() {
    if (!assetId || !scopeId) return
    setBusy(true); setError(''); setNotice('')
    try { const row = await createAssessment({ asset_id: assetId, scope_id: scopeId, assessment_type: assessmentType }); setSelected(row); setNotice('Draft created. Review the target and boundaries before owner authorization.'); await refreshAssessment(row.id) }
    catch (reason) { setError(reason instanceof Error ? reason.message : 'Assessment could not be created.') }
    finally { setBusy(false) }
  }
  async function authorize() {
    if (!review) return
    setBusy(true); setError('')
    try { const row = await confirmAssessmentAuthorization(review.id); setReview(null); setNotice('Authorization was confirmed by the backend. The assessment is queued, but no target traffic has been sent.'); await refreshAssessment(row.id) }
    catch (reason) { setError(reason instanceof Error ? reason.message : 'Authorization could not be confirmed.') }
    finally { setBusy(false) }
  }
  async function start() {
    if (!selected) return
    setBusy(true); setError(''); setNotice('')
    try { await startAssessment(selected.id); await refreshAssessment(selected.id) }
    catch (reason) { setError(reason instanceof Error ? reason.message : 'Assessment could not start.'); await refreshAssessment(selected.id).catch(() => undefined) }
    finally { setBusy(false) }
  }
  async function cancel() {
    if (!selected) return
    setBusy(true); setError('')
    try { await cancelAssessment(selected.id); await refreshAssessment(selected.id); setNotice('Assessment cancelled.') }
    catch (reason) { setError(reason instanceof Error ? reason.message : 'Assessment could not be cancelled.') }
    finally { setBusy(false) }
  }

  const reviewAsset = review ? assets.find((item) => item.id === review.asset_id) : null
  const reviewScope = review ? scopes.find((item) => item.id === review.scope_id) : null
  return <div className="page-content feature-page assessment-page">
    <div className="page-heading-row"><div><p className="eyebrow">ASSESSMENT WORKSPACE</p><h1>Assessments</h1><p>Create an authorized assessment record and review its execution status.</p></div><button className="secondary-button" disabled={loading || busy} onClick={() => setReload((value) => value + 1)}><RefreshCw size={14} /> Refresh</button></div>
    <div className="education-notice warning-notice"><span><AlertTriangle size={17} /></span><div><b>Target scanning is not available</b><p>No DNS destination pinning, isolated worker or scanner is installed. Starting a queued assessment is blocked before any network request; VulnMate will not claim a target was scanned.</p></div></div>
    {error && <div className="notice error" role="alert"><span>{error}</span><button className="secondary-button" onClick={() => setError('')}>Dismiss</button></div>}
    {notice && <div className="notice success" role="status"><Check size={15}/>{notice}</div>}
    <section className="panel assessment-create-panel"><div className="panel-heading"><div><h3>New assessment</h3><p>Only a current backend-validated scope linked to this asset is eligible.</p></div><span className="disabled-pill">No target traffic</span></div>
      {loading ? <div className="loading-state">Loading workspace assets and scopes…</div> : <><div className="planning-select-grid"><label className="filter-field"><span>Registered asset</span><select value={assetId} onChange={(event) => { setAssetId(event.target.value); setScopeId(''); setEligibleScopes([]); setScopeError(''); setSelected(null); setReview(null) }}><option value="">Choose an active asset</option>{assets.map((asset) => <option value={asset.id} key={asset.id}>{asset.display_name || asset.display_value} · {asset.asset_type}</option>)}</select></label><label className="filter-field"><span>Authorization scope</span><select value={scopeId} onChange={(event) => setScopeId(event.target.value)} disabled={!assetId || scopeLoading || eligibleScopes.length === 0}><option value="">{scopeLoading ? 'Checking authorized scopes…' : 'Choose an eligible scope'}</option>{eligibleScopes.map((scope) => <option value={scope.id} key={scope.id}>{scope.rules.find((rule) => rule.effect === 'include')?.canonical_value ?? 'Scope'} · active</option>)}</select></label><label className="filter-field"><span>Assessment profile</span><select value={assessmentType} onChange={(event) => setAssessmentType(event.target.value as AssessmentType)}>{Object.entries(typeLabel).map(([value, label]) => <option key={value} value={value}>{label}</option>)}</select></label></div>
        {scopeError && <div className="notice error" role="alert">{scopeError}</div>}
        {!scopeLoading && !scopeError && assetId && eligibleScopes.length === 0 && <div className="empty-panel eligible-scope-empty"><ShieldCheck size={18}/><b>No eligible authorization scopes</b><span>This asset has no linked scope that is active, current, evidence-backed, and authorizes its exact canonical target. Draft, revoked, expired, excluded, and mismatched scopes are not selectable.</span></div>}
        {!assetId && <p className="assessment-role-note">Choose an active asset to load its eligible authorization scopes.</p>}
        {activeAsset && <div className="planning-selection"><span className="overview-record-icon"><Database size={16}/></span><div><small>EXACT TARGET</small><b>{activeAsset.canonical_value}</b><span>Registered asset · {activeAsset.asset_type}</span></div></div>}
        {activeScope && <div className="planning-selection"><span className={`overview-record-icon ${authorizedScope ? 'green' : ''}`}><ShieldCheck size={16}/></span><div><small>BACKEND EFFECTIVE SCOPE STATUS</small><b>{activeScope.effective_status.toUpperCase()}</b><span>Scope expires {activeScope.expires_at ? new Date(activeScope.expires_at).toLocaleString() : 'not set'} · evidence expiries {activeScope.evidence.map((item) => item.expires_at ? new Date(item.expires_at).toLocaleDateString() : 'missing').join(', ') || 'none'}</span></div></div>}
        {activeScope && !authorizedScope && <p className="notice warning"><Info size={14}/>Asset registration or a non-active scope does not authorize an assessment.</p>}
        <button className="primary-button" disabled={busy || scopeLoading || !activeAsset || !authorizedScope} onClick={() => void createDraft()}><Plus size={15}/>{busy ? 'Creating…' : 'Create draft'}</button>
      </>}
    </section>
    {selected && <section className="panel assessment-detail-panel"><div className="panel-heading"><div><h3>Assessment details</h3><p>{selected.id}</p></div><span className={`status-pill status-${selected.status}`}>{statusLabel[selected.status]}</span></div>
      <div className="assessment-detail-grid"><div><small>TARGET</small><b>{selected.target_value}</b></div><div><small>PROFILE</small><b>{typeLabel[selected.assessment_type]}</b></div><div><small>FINDINGS</small><b>{selected.findings_count}</b></div><div><small>CREATED</small><b>{new Date(selected.created_at).toLocaleString()}</b></div></div>
      {selected.status === 'draft' && role === 'owner' && <button className="primary-button" onClick={() => setReview(selected)} disabled={busy}><ShieldCheck size={15}/>Review authorization</button>}
      {selected.status === 'queued' && role === 'owner' && <div className="assessment-execution-actions"><p>Authorization was revalidated. Execution will be blocked because a safe isolated scanner is unavailable.</p><button className="primary-button" onClick={() => void start()} disabled={busy}><Play size={14}/>Attempt execution</button><button className="secondary-button" onClick={() => void cancel()} disabled={busy}>Cancel</button></div>}
      {selected.status === 'failed' && <p className="notice warning"><XCircle size={15}/>Execution blocked: no scanner request was made. Failure code: {selected.failure_code ?? 'unavailable'}.</p>}
      {(selected.status === 'draft' || selected.status === 'queued') && selected.status !== 'queued' && <p className="assessment-role-note">{role === 'owner' ? 'Owner authorization is required to queue this assessment.' : 'A workspace owner must confirm the authorization review.'}</p>}
      {selected.status === 'queued' && role !== 'owner' && <p className="assessment-role-note">Only a workspace owner can attempt execution or cancel this assessment.</p>}
    </section>}
    <section className="panel assessment-history-panel"><div className="panel-heading"><div><h3>Assessment history</h3><p>Workspace records, not fabricated scan results</p></div><span className="count-badge">{assessments.length}</span></div>
      {loading ? <div className="loading-state">Loading assessment history…</div> : !assessments.length ? <div className="empty-panel"><Radar size={18}/><b>No assessment records</b><span>Create a draft to begin an authorization review. No target will be contacted.</span></div> : <div className="assessment-list">{assessments.map((item) => <button key={item.id} className={`assessment-list-row ${selected?.id === item.id ? 'selected' : ''}`} onClick={() => setSelected(item)}><span className="overview-record-icon"><Clock3 size={15}/></span><span className="assessment-list-main"><b>{item.target_value}</b><small>{typeLabel[item.assessment_type]} · {new Date(item.created_at).toLocaleString()}</small></span><span className={`status-pill status-${item.status}`}>{statusLabel[item.status]}</span></button>)}</div>}
    </section>
    {review && reviewScope && <ConfirmDialog title="Review assessment authorization" tone="primary" confirmLabel="Confirm authorization" busy={busy} onClose={() => setReview(null)} onConfirm={() => void authorize()} description={<div className="authorization-review"><p><b>Exact asset target:</b> {reviewAsset?.canonical_value ?? review.target_value}</p><p><b>Assessment:</b> {typeLabel[review.assessment_type]}</p><p><b>Scope status:</b> {reviewScope.effective_status}</p><p><b>Scope expires:</b> {reviewScope.expires_at ? new Date(reviewScope.expires_at).toLocaleString() : 'Missing'}</p><h4>Included targets</h4><ul>{reviewScope.rules.filter((rule) => rule.effect === 'include').map((rule) => <li key={rule.id}>{rule.rule_type}: {rule.canonical_value}</li>)}</ul><h4>Excluded targets</h4><ul>{reviewScope.rules.filter((rule) => rule.effect === 'exclude').map((rule) => <li key={rule.id}>{rule.rule_type}: {rule.canonical_value}</li>)}</ul><h4>Authorization evidence expiry</h4><ul>{reviewScope.evidence.map((item) => <li key={item.id}>{item.evidence_type} · {item.expires_at ? new Date(item.expires_at).toLocaleString() : 'Missing expiry'}</li>)}</ul><p className="notice warning">Evidence references are metadata and are not independently verified. Confirmation records your authorization. The backend will revalidate scope before execution; current scanner safety boundaries block all target requests.</p></div>}/>}
  </div>
}
