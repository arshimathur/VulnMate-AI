import { FormEvent, useState } from 'react'
import { Eye, EyeOff, Shield } from 'lucide-react'
import { AuthResponse, ApiRequestError, registerAccount } from '../services/api'
import { getPasswordRequirementState, isPasswordStrong, isValidRegistrationEmail } from '../services/authValidation'

type RegistrationPageProps = {
  onRegistered: (auth: AuthResponse) => void
  onSignIn: () => void
}

export function RegistrationPage({ onRegistered, onSignIn }: RegistrationPageProps) {
  const [name, setName] = useState('')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [confirmation, setConfirmation] = useState('')
  const [showPassword, setShowPassword] = useState(false)
  const [showConfirmation, setShowConfirmation] = useState(false)
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(false)
  const requirements = getPasswordRequirementState(password)

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setError('')
    const normalizedName = name.trim()
    if (!normalizedName) {
      setError('Enter your name to continue.')
      return
    }
    if (!isValidRegistrationEmail(email)) {
      setError('Enter a valid email address.')
      return
    }
    if (!isPasswordStrong(password)) {
      setError('Choose a password that meets at least three of the listed character requirements.')
      return
    }
    if (password !== confirmation) {
      setError('Password confirmation does not match.')
      return
    }

    setLoading(true)
    try {
      const auth = await registerAccount({
        name: normalizedName,
        email: email.trim(),
        password,
        password_confirmation: confirmation,
      })
      setPassword('')
      setConfirmation('')
      onRegistered(auth)
    } catch (reason) {
      if (reason instanceof ApiRequestError && reason.status === 409) {
        setError('An account with this email already exists. Sign in instead.')
      } else if (reason instanceof ApiRequestError && reason.status === 422) {
        setError('Check your name, email, and password requirements, then try again.')
      } else {
        setError('Unable to create your account right now. Please try again.')
      }
    } finally {
      setLoading(false)
    }
  }

  return <main className="auth-screen"><section className="auth-card">
    <div className="auth-brand"><span className="brand-mark"><Shield size={19} strokeWidth={2.4} /></span><b>vulnmate<span>.ai</span></b></div>
    <p className="eyebrow">SECURE WORKSPACE</p><h1>Create your account</h1><p className="auth-copy">Set up your account and personal security workspace.</p>
    <form onSubmit={submit} className="auth-form" noValidate>
      <label htmlFor="register-name">Name</label>
      <input id="register-name" type="text" autoComplete="name" required maxLength={100} value={name} onChange={(event) => setName(event.target.value)} />
      <label htmlFor="register-email">Email</label>
      <input id="register-email" type="email" autoComplete="email" required maxLength={320} value={email} onChange={(event) => setEmail(event.target.value)} />
      <label htmlFor="register-password">Password</label>
      <div className="auth-password-control"><input id="register-password" type={showPassword ? 'text' : 'password'} autoComplete="new-password" required maxLength={1024} value={password} onChange={(event) => setPassword(event.target.value)} aria-describedby="register-password-requirements" /><button type="button" onClick={() => setShowPassword((visible) => !visible)} aria-label={showPassword ? 'Hide password' : 'Show password'}>{showPassword ? <EyeOff size={16} /> : <Eye size={16} />}</button></div>
      <ul id="register-password-requirements" className="auth-password-requirements" aria-label="Password requirements">
        {requirements.map((requirement) => <li key={requirement.id} className={requirement.valid ? 'valid' : ''}>{requirement.valid ? '✓' : '·'} {requirement.label}</li>)}
        <li className={requirements.filter((item) => item.id !== 'length' && item.valid).length >= 3 ? 'valid' : ''}>Use at least three character types</li>
      </ul>
      <label htmlFor="register-confirm-password">Confirm password</label>
      <div className="auth-password-control"><input id="register-confirm-password" type={showConfirmation ? 'text' : 'password'} autoComplete="new-password" required maxLength={1024} value={confirmation} onChange={(event) => setConfirmation(event.target.value)} /><button type="button" onClick={() => setShowConfirmation((visible) => !visible)} aria-label={showConfirmation ? 'Hide confirmation password' : 'Show confirmation password'}>{showConfirmation ? <EyeOff size={16} /> : <Eye size={16} />}</button></div>
      {confirmation && password !== confirmation && <p className="auth-field-hint" role="status">Passwords do not match yet.</p>}
      {error && <p className="auth-error" role="alert">{error}</p>}
      <button className="primary-button auth-submit" type="submit" disabled={loading}>{loading ? 'Creating account…' : 'Create account'}</button>
    </form>
    <p className="auth-switch">Already have an account? <button type="button" onClick={onSignIn}>Sign in</button></p>
  </section></main>
}
