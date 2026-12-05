import { useEffect, useState } from 'react'
import { Archive, ArrowLeft, ArrowUpRight, ChevronLeft, ChevronRight, ClipboardList, Edit3, Package, Plus, Search, ShieldCheck } from 'lucide-react'
import { ConfirmDialog } from '../components/ConfirmDialog'
import { AssetForm } from '../components/assets/AssetForm'
import { archiveAsset, Asset, AssetList, AssetScopeSummary, AssetStatus, AssetType, createAsset, getAsset, listAssetScopes, listAssets, updateAsset, WorkspaceRole } from '../services/api'

const PAGE_SIZE = 25
const assetTypeLabels: Record<AssetType, string> = { domain: 'Domain', ip: 'IP address', web_app: 'Web application' }

type AssetInventoryPageProps = { role: WorkspaceRole; onOpenScopes: () => void }

export function AssetInventoryPage({ role, onOpenScopes }: AssetInventoryPageProps) {
  const [result, setResult] = useState<AssetList | null>(null)
  const [loading, setLoading] = useState(true)
  const [page, setPage] = useState(0)
  const [assetType, setAssetType] = useState<AssetType | ''>('')
  const [status, setStatus] = useState<AssetStatus | ''>('active')
  const [searchInput, setSearchInput] = useState('')
  const [search, setSearch] = useState('')
  const [selectedId, setSelectedId] = useState<string | null>(null)
  const [selected, setSelected] = useState<Asset | null>(null)
  const [scopes, setScopes] = useState<AssetScopeSummary[]>([])
  const [detailLoading, setDetailLoading] = useState(false)
  const [listError, setListError] = useState('')
  const [detailError, setDetailError] = useState('')
  const [actionMessage, setActionMessage] = useState('')
  const [actionError, setActionError] = useState('')
  const [refreshKey, setRefreshKey] = useState(0)
  const [form, setForm] = useState<'create' | 'edit' | null>(null)
  const [formBusy, setFormBusy] = useState(false)
  const [formError, setFormError] = useState('')
  const [archiveOpen, setArchiveOpen] = useState(false)
  const [archiveBusy, setArchiveBusy] = useState(false)

  useEffect(() => {
    const timer = window.setTimeout(() => setSearch(searchInput.trim()), 250)
    return () => window.clearTimeout(timer)
  }, [searchInput])

  useEffect(() => {
    let cancelled = false
    setLoading(true)
    setListError('')
    void listAssets({ limit: PAGE_SIZE, offset: page * PAGE_SIZE, asset_type: assetType || undefined, status: status || undefined, search: search || undefined })
      .then((value) => { if (!cancelled) setResult(value) })
      .catch(() => { if (!cancelled) setListError('Assets could not be loaded. Check your workspace connection and try again.') })
      .finally(() => { if (!cancelled) setLoading(false) })
    return () => { cancelled = true }
  }, [page, assetType, status, search, refreshKey])

  useEffect(() => {
    if (!selectedId) {
      setSelected(null)
      setScopes([])
      setDetailError('')
      return
    }
    let cancelled = false
    setDetailLoading(true)
    setDetailError('')
    void Promise.all([getAsset(selectedId), listAssetScopes(selectedId)])
      .then(([asset, assetScopes]) => { if (!cancelled) { setSelected(asset); setScopes(assetScopes) } })
      .catch(() => { if (!cancelled) { setSelected(null); setScopes([]); setDetailError('Asset details are unavailable in this workspace.') } })
      .finally(() => { if (!cancelled) setDetailLoading(false) })
    return () => { cancelled = true }
  }, [selectedId, refreshKey])

  function filtersChanged() { setPage(0); setSelectedId(null); setActionMessage(''); setActionError('') }

  async function submitAsset(value: { asset_type: AssetType; value: string; display_name: string | null; description: string | null }) {
    setFormBusy(true)
    setFormError('')
    try {
      if (form === 'edit' && selected) {
        await updateAsset(selected.id, { display_name: value.display_name, description: value.description })
        setActionMessage('Asset details updated.')
      } else {
        const created = await createAsset(value)
        setSelectedId(created.id)
        setPage(0); setSearchInput(''); setSearch(''); setAssetType('')
        setStatus('')
        setActionMessage('Asset registered. Assessment authorization is managed separately by scopes.')
      }
      setForm(null)
      setRefreshKey((current) => current + 1)
    } catch (error) {
      setFormError(error instanceof Error ? error.message : 'The asset could not be saved. Please review the fields and try again.')
    } finally { setFormBusy(false) }
  }

  async function confirmArchive() {
    if (!selected) return
    setArchiveBusy(true)
    setActionError('')
    try {
      await archiveAsset(selected.id)
      setArchiveOpen(false)
      setSelectedId(null)
      setPage(0)
      setStatus('archived')
      setActionMessage('Asset archived. Its history has been preserved.')
      setRefreshKey((current) => current + 1)
    } catch (error) {
      setActionError(error instanceof Error ? error.message : 'The asset could not be archived. An active scope may still be associated with it.')
    } finally { setArchiveBusy(false) }
  }

  const assets = result?.items ?? []
  const pageCount = Math.max(1, Math.ceil((result?.total ?? 0) / PAGE_SIZE))

  return <div className="page-content asset-page">
    <div className="page-heading-row"><div><p className="eyebrow">WORKSPACE INVENTORY</p><h1>Assets</h1><p>Registered assets describe your inventory; they do not authorize assessment.</p></div><button className="primary-button" onClick={() => { setFormError(''); setForm('create') }}><Plus size={16} /> Register asset</button></div>
    {(actionMessage || actionError) && <p className={actionError ? 'feedback-error' : 'feedback-success'} role={actionError ? 'alert' : 'status'}>{actionError || actionMessage}</p>}
    <section className="panel inventory-panel">
      <div className="inventory-toolbar"><label className="search-field"><Search size={16} /><input aria-label="Search assets" value={searchInput} onChange={(event) => { setSearchInput(event.target.value); filtersChanged() }} placeholder="Search assets" /></label><label className="filter-field"><span>Type</span><select value={assetType} onChange={(event) => { setAssetType(event.target.value as AssetType | ''); filtersChanged() }}><option value="">All types</option><option value="domain">Domains</option><option value="ip">IP addresses</option><option value="web_app">Web applications</option></select></label><label className="filter-field"><span>Status</span><select value={status} onChange={(event) => { setStatus(event.target.value as AssetStatus | ''); filtersChanged() }}><option value="">All statuses</option><option value="active">Active</option><option value="archived">Archived</option></select></label></div>
        {loading ? <div className="loading-state" role="status">Loading assets…</div> : listError ? <div className="empty-panel error-panel"><b>Unable to load inventory</b><span>{listError}</span><button className="secondary-button" onClick={() => setRefreshKey((current) => current + 1)}>Try again</button></div> : assets.length === 0 ? <div className="empty-panel"><span className="empty-icon"><Package size={18} /></span><b>{search || assetType || status !== 'active' ? 'No matching assets' : 'No assets registered yet'}</b><span>{search || assetType || status !== 'active' ? 'Adjust the filters or search terms.' : 'Register a domain, IP address, or web application to start your inventory.'}</span>{!search && <button className="secondary-button" onClick={() => setForm('create')}><Plus size={14} /> Register an asset</button>}</div> : <>
        <div className="asset-table-wrap"><table className="data-table"><thead><tr><th>Asset</th><th>Type</th><th>Status</th><th>Updated</th><th /></tr></thead><tbody>{assets.map((asset) => <tr key={asset.id} className={selectedId === asset.id ? 'selected-row' : ''}><td><button className="table-primary" onClick={() => { setSelectedId(asset.id); setActionError(''); setActionMessage('') }}><b>{asset.display_value}</b><small>{asset.display_name && asset.display_name !== asset.canonical_value ? asset.canonical_value : asset.description || 'No description'}</small></button></td><td>{assetTypeLabels[asset.asset_type]}</td><td><StatusBadge status={asset.status} /></td><td>{formatDate(asset.updated_at)}</td><td><button className="icon-button" aria-label={`View ${asset.display_value}`} onClick={() => setSelectedId(asset.id)}><ArrowUpRight size={15} /></button></td></tr>)}</tbody></table></div>
        <div className="pagination-row"><span>{result?.total ?? 0} assets</span><div><button className="secondary-button compact" aria-label="Previous page" disabled={page === 0} onClick={() => setPage((value) => Math.max(0, value - 1))}><ChevronLeft size={15} /></button><span>Page {page + 1} of {pageCount}</span><button className="secondary-button compact" aria-label="Next page" disabled={page + 1 >= pageCount} onClick={() => setPage((value) => value + 1)}><ChevronRight size={15} /></button></div></div>
      </>}
    </section>

    {(detailLoading || selected || detailError) && <section className="panel asset-detail-panel">
      {detailLoading ? <div className="loading-state" role="status">Loading asset details…</div> : detailError ? <div className="detail-error"><button className="text-button" onClick={() => setSelectedId(null)}><ArrowLeft size={14} /> Back to inventory</button><p role="alert">{detailError}</p></div> : selected ? <>
        <div className="detail-title-row"><div><button className="text-button back-link" onClick={() => setSelectedId(null)}><ArrowLeft size={14} /> Inventory</button><p className="eyebrow">ASSET DETAILS</p><h2>{selected.display_value}</h2><p className="asset-canonical">{selected.canonical_value}</p></div><div className="detail-actions"><button className="secondary-button" onClick={() => { setFormError(''); setForm('edit') }} disabled={selected.status === 'archived'}><Edit3 size={14} /> Edit details</button>{role === 'owner' && selected.status === 'active' && <button className="secondary-button danger-outline" onClick={() => { setActionError(''); setArchiveOpen(true) }}><Archive size={14} /> Archive</button>}</div></div>
        <div className="asset-detail-grid"><div><span>Type</span><b>{assetTypeLabels[selected.asset_type]}</b></div><div><span>Status</span><StatusBadge status={selected.status} /></div><div><span>Created</span><b>{formatDate(selected.created_at)}</b></div><div><span>Updated</span><b>{formatDate(selected.updated_at)}</b></div></div>
        {selected.description && <div className="description-block"><span>Description</span><p>{selected.description}</p></div>}
        <div className="scope-summary-heading"><div><h3>Associated scopes</h3><p>Only an active, unexpired scope can authorize future assessment.</p></div><button className="text-button" onClick={onOpenScopes}>Manage scopes <ArrowUpRight size={14} /></button></div>
        {scopes.length ? <div className="scope-summary-list">{scopes.map((scope) => <div className="scope-summary-row" key={scope.id}><span className="scope-mini-icon"><ShieldCheck size={15} /></span><span><b>{scope.effective_status[0].toUpperCase() + scope.effective_status.slice(1)}</b><small>Expires {scope.expires_at ? formatDate(scope.expires_at) : 'not set'}</small></span><button className="text-button" onClick={onOpenScopes}>View <ArrowUpRight size={13} /></button></div>)}</div> : <div className="inline-empty"><ClipboardList size={17} /><span>No scopes are associated with this asset.</span><button className="text-button" onClick={onOpenScopes}>Create or view scopes</button></div>}
      </> : null}
    </section>}

    {form && <AssetForm asset={form === 'edit' ? selected ?? undefined : undefined} busy={formBusy} error={formError} onClose={() => !formBusy && setForm(null)} onSubmit={submitAsset} />}
    {archiveOpen && selected && <ConfirmDialog title="Archive this asset?" description={<><p>This removes <b>{selected.display_value}</b> from the active inventory. Its record and history remain preserved.</p><p>An active, unexpired associated scope will prevent archiving.</p></>} confirmLabel="Archive asset" busy={archiveBusy} onConfirm={() => { void confirmArchive() }} onClose={() => !archiveBusy && setArchiveOpen(false)} />}
  </div>
}

function StatusBadge({ status }: { status: AssetStatus }) {
  return <span className={`status-badge ${status}`}>{status === 'active' ? 'Active' : 'Archived'}</span>
}

function formatDate(value: string): string {
  const date = new Date(value)
  return Number.isNaN(date.valueOf()) ? 'Unknown' : date.toLocaleDateString(undefined, { year: 'numeric', month: 'short', day: 'numeric' })
}

