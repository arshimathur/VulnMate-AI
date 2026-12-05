import { FormEvent, useState } from 'react'
import { X } from 'lucide-react'
import { Asset, AssetType } from '../../services/api'

type AssetFormProps = {
  asset?: Asset
  busy?: boolean
  error?: string
  onClose: () => void
  onSubmit: (value: { asset_type: AssetType; value: string; display_name: string | null; description: string | null }) => void
}

export function AssetForm({ asset, busy = false, error, onClose, onSubmit }: AssetFormProps) {
  const [assetType, setAssetType] = useState<AssetType>(asset?.asset_type ?? 'domain')
  const [value, setValue] = useState(asset?.canonical_value ?? '')
  const [displayName, setDisplayName] = useState(asset?.display_name ?? '')
  const [description, setDescription] = useState(asset?.description ?? '')

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    onSubmit({ asset_type: assetType, value: asset ? asset.canonical_value : value.trim(), display_name: displayName.trim() || null, description: description.trim() || null })
  }

  return <div className="dialog-backdrop" role="presentation">
    <section className="dialog-card form-dialog" role="dialog" aria-modal="true" aria-labelledby="asset-form-title">
      <button className="dialog-close" type="button" aria-label="Close dialog" onClick={onClose} disabled={busy}><X size={17} /></button>
      <p className="eyebrow">ASSET INVENTORY</p><h2 id="asset-form-title">{asset ? 'Edit asset details' : 'Register an asset'}</h2>
      <p className="dialog-description">Registration adds an inventory record. It does not authorize assessment.</p>
      <form className="form-stack" onSubmit={submit}>
        {!asset ? <>
          <label>Asset type<select value={assetType} onChange={(event) => setAssetType(event.target.value as AssetType)}><option value="domain">Domain</option><option value="ip">IP address</option><option value="web_app">Web application</option></select></label>
          <label>{assetType === 'domain' ? 'Domain' : assetType === 'ip' ? 'IP address' : 'HTTP(S) URL'}<input required maxLength={2048} value={value} onChange={(event) => setValue(event.target.value)} placeholder={assetType === 'domain' ? 'example.com' : assetType === 'ip' ? '203.0.113.10' : 'https://example.com/app'} /></label>
        </> : <div className="identity-preview"><small>Canonical identity · {asset.asset_type.replace('_', ' ')}</small><b>{asset.canonical_value}</b><span>Identity and type cannot be changed.</span></div>}
        <label>Display name <span className="optional">Optional</span><input maxLength={160} value={displayName} onChange={(event) => setDisplayName(event.target.value)} placeholder="Production website" /></label>
        <label>Description <span className="optional">Optional</span><textarea maxLength={4000} rows={3} value={description} onChange={(event) => setDescription(event.target.value)} placeholder="Descriptive notes for your team" /></label>
        {error && <p className="form-error" role="alert">{error}</p>}
        <div className="dialog-actions"><button className="secondary-button" type="button" onClick={onClose} disabled={busy}>Cancel</button><button className="primary-button" type="submit" disabled={busy}>{busy ? 'Saving…' : asset ? 'Save details' : 'Register asset'}</button></div>
      </form>
    </section>
  </div>
}
