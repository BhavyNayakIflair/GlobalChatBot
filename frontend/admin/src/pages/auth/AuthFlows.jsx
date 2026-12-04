import { Bot } from 'lucide-react'
import { useEffect, useState } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { Alert, Field } from '../../components/ui/index.jsx'
import { useAuth } from '../../context/AuthContext'
import { authApi, errorMessage } from '../../services/api'

function AuthShell({ title, children }) {
  return (
    <div className="auth-page">
      <aside className="auth-brand">
        <div className="brand brand-lg">
          <span className="brand-mark">
            <Bot size={20} />
          </span>
          Global Chatbot
        </div>
        <div>
          <h2>Secure team access.</h2>
          <p>Manage AI assistants, knowledge bases, and customer conversations with role-based permissions.</p>
        </div>
      </aside>
      <main className="auth-form">
        <div className="auth-card">
          <div className="brand-mark" style={{ width: 44, height: 44 }}>
            <Bot size={22} />
          </div>
          <h2>{title}</h2>
          {children}
        </div>
      </main>
    </div>
  )
}

export function ForgotPassword() {
  const [email, setEmail] = useState('')
  const [info, setInfo] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  async function submit(e) {
    e.preventDefault()
    setBusy(true)
    setError('')
    try {
      const res = await authApi.forgotPassword({ email })
      setInfo(res.message)
    } catch (err) {
      setError(errorMessage(err))
    } finally {
      setBusy(false)
    }
  }

  return (
    <AuthShell title="Reset your password">
      <form className="form" onSubmit={submit}>
        <Alert>{error}</Alert>
        <Alert kind="info">{info}</Alert>
        <Field label="Email">
          <input type="email" required value={email} onChange={(e) => setEmail(e.target.value)} />
        </Field>
        <button className="btn btn-primary btn-block" disabled={busy}>
          {busy ? 'Sending…' : 'Send reset link'}
        </button>
        <p className="muted center small">
          <Link to="/login">Back to sign in</Link>
        </p>
      </form>
    </AuthShell>
  )
}

export function ResetPassword() {
  const [params] = useSearchParams()
  const navigate = useNavigate()
  const token = params.get('token') || ''
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  async function submit(e) {
    e.preventDefault()
    setBusy(true)
    setError('')
    try {
      await authApi.resetPassword({ token, new_password: password })
      navigate('/login')
    } catch (err) {
      setError(errorMessage(err))
    } finally {
      setBusy(false)
    }
  }

  return (
    <AuthShell title="Choose a new password">
      <form className="form" onSubmit={submit}>
        <Alert>{error}</Alert>
        {!token && <Alert>Missing reset token in URL.</Alert>}
        <Field label="New password" hint="At least 8 characters, including a letter and a number">
          <input
            type="password"
            required
            minLength={8}
            value={password}
            onChange={(e) => setPassword(e.target.value)}
          />
        </Field>
        <button className="btn btn-primary btn-block" disabled={busy || !token}>
          {busy ? 'Resetting…' : 'Reset password'}
        </button>
      </form>
    </AuthShell>
  )
}

export function AcceptInvite() {
  const [params] = useSearchParams()
  const navigate = useNavigate()
  const { acceptInvite } = useAuth()
  const token = params.get('token') || ''
  const [fullName, setFullName] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  async function submit(e) {
    e.preventDefault()
    setBusy(true)
    setError('')
    try {
      await acceptInvite({ token, full_name: fullName, password })
      navigate('/')
    } catch (err) {
      setError(errorMessage(err))
    } finally {
      setBusy(false)
    }
  }

  return (
    <AuthShell title="Accept workspace invitation">
      <form className="form" onSubmit={submit}>
        <Alert>{error}</Alert>
        {!token && <Alert>Missing invitation token in URL.</Alert>}
        <Field label="Your name">
          <input required value={fullName} onChange={(e) => setFullName(e.target.value)} />
        </Field>
        <Field label="Password" hint="At least 8 characters, including a letter and a number">
          <input
            type="password"
            required
            minLength={8}
            value={password}
            onChange={(e) => setPassword(e.target.value)}
          />
        </Field>
        <button className="btn btn-primary btn-block" disabled={busy || !token}>
          {busy ? 'Joining…' : 'Join workspace'}
        </button>
      </form>
    </AuthShell>
  )
}

export function VerifyEmail() {
  const [params] = useSearchParams()
  const token = params.get('token') || ''
  const [status, setStatus] = useState(() => ({
    busy: !!token,
    error: token ? '' : 'Missing verification token.',
    ok: false,
  }))

  useEffect(() => {
    if (!token) return
    authApi
      .verifyEmail({ token })
      .then(() => setStatus({ busy: false, error: '', ok: true }))
      .catch((err) => setStatus({ busy: false, error: errorMessage(err), ok: false }))
  }, [token])

  return (
    <AuthShell title="Email verification">
      {status.busy && <p className="muted">Verifying your email…</p>}
      <Alert>{status.error}</Alert>
      {status.ok && (
        <div className="stack">
          <div className="alert alert-info">Email verified! You can now sign in.</div>
          <Link className="btn btn-primary btn-block" to="/login">
            Go to sign in
          </Link>
        </div>
      )}
    </AuthShell>
  )
}
