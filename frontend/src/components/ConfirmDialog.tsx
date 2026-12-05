import { ReactNode } from 'react'
import { AlertTriangle, X } from 'lucide-react'

type ConfirmDialogProps = {
  title: string
  description: ReactNode
  confirmLabel: string
  busy?: boolean
  tone?: 'danger' | 'primary'
  onConfirm: () => void
  onClose: () => void
}

export function ConfirmDialog({ title, description, confirmLabel, busy = false, tone = 'danger', onConfirm, onClose }: ConfirmDialogProps) {
  return <div className="dialog-backdrop" role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget && !busy) onClose() }}>
    <section className="dialog-card" role="dialog" aria-modal="true" aria-labelledby="confirm-title">
      <button className="dialog-close" type="button" aria-label="Close dialog" onClick={onClose} disabled={busy}><X size={17} /></button>
      <span className={`dialog-icon ${tone}`}><AlertTriangle size={19} /></span>
      <h2 id="confirm-title">{title}</h2>
      <div className="dialog-description">{description}</div>
      <div className="dialog-actions"><button type="button" className="secondary-button" onClick={onClose} disabled={busy}>Cancel</button><button type="button" className={`primary-button ${tone === 'danger' ? 'danger-button' : ''}`} onClick={onConfirm} disabled={busy}>{busy ? 'Please wait…' : confirmLabel}</button></div>
    </section>
  </div>
}
