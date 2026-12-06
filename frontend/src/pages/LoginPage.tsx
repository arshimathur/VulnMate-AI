import { FormEvent, useState } from 'react'
import { Shield } from 'lucide-react'
import { AuthResponse, login } from '../services/api'

type LoginPageProps = { onLogin: (auth: AuthResponse) => void; onCreateAccount: () => void }

export function LoginPage({ onLogin, onCreateAccount }: LoginPageProps) {
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(false)

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setError('')
    setLoading(true)
    try {
      onLogin(await login(email, password))
      setPassword('')
    } catch {
      setError('Unable to sign in with those credentials. Check them and try again.')
    } finally {
      setLoading(false)
    }
  }

  return <main className="auth-screen"><section className="auth-card">
    <div className="auth-brand"><span className="brand-mark"><Shield size={19} strokeWidth={2.4} /></span><b>vulnmate<span>.ai</span></b></div>
    <p className="eyebrow">SECURE WORKSPACE</p><h1>Welcome back</h1><p className="auth-copy">Sign in to continue to your security workspace.</p>
    <form onSubmit={submit} className="auth-form">
      <label htmlFor="login-email">Email</label>
      <input id="login-email" type="email" autoComplete="username" required maxLength={320} value={email} onChange={(event) => setEmail(event.target.value)} />
      <label htmlFor="login-password">Password</label>
      <input id="login-password" type="password" autoComplete="current-password" required maxLength={1024} value={password} onChange={(event) => setPassword(event.target.value)} />
      {error && <p className="auth-error" role="alert">{error}</p>}
      <button className="primary-button auth-submit" type="submit" disabled={loading}>{loading ? 'Signing in…' : 'Sign in'}</button>
    </form>
    <p className="auth-switch">New to VulnMate AI? <button type="button" onClick={onCreateAccount}>Create an account</button></p>
  </section></main>
}
