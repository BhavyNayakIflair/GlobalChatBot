import { Bot, Eye, EyeOff, Sparkles } from 'lucide-react'
import { useEffect, useState } from 'react'
import { Link, Navigate, useNavigate } from 'react-router-dom'
import { Alert, Field } from '../../components/ui/index.jsx'
import { useAuth } from '../../context/AuthContext'
import { authApi, errorMessage } from '../../services/api'

export default function Login({ mode = 'login' }) {
  const isRegister = mode === 'register'
  const { user, login, register } = useAuth()
  const navigate = useNavigate()
  const [form, setForm] = useState({ company_name: '', full_name: '', email: '', password: '' })
  const [error, setError] = useState('')
  const [info, setInfo] = useState('')
  const [busy, setBusy] = useState(false)
  const [show, setShow] = useState(false)
  const [regMode, setRegMode] = useState('open')

  useEffect(() => {
    authApi.config().then((cfg) => setRegMode(cfg.registration_mode || 'open')).catch(() => {})
  }, [])

  if (user) return <Navigate to="/" replace />
  const set = (key) => (e) => setForm({ ...form, [key]: e.target.value })

  async function submit(e) {
    e.preventDefault()
    setBusy(true)
    setError('')
    setInfo('')
    try {
      if (isRegister) {
        const res = await register(form)
        if (res?.requires_verification) {
          setInfo('Account created! Check your email for the verification link before signing in.')
          return
        }
      } else {
        await login({ email: form.email, password: form.password })
      }
      navigate('/')
    } catch (err) {
      setError(errorMessage(err))
    } finally {
      setBusy(false)
    }
  }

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
          <h2>Turn every conversation into momentum.</h2>
          <p>Build, train, and deploy AI experiences across every customer touchpoint.</p>
        </div>
        <div className="muted small">
          <Sparkles size={14} style={{ verticalAlign: 'middle', marginRight: 6 }} />
          AI support that feels unmistakably human
        </div>
      </aside>
      <main className="auth-form">
        <form className="auth-card" onSubmit={submit}>
          <div className="brand-mark" style={{ width: 44, height: 44 }}>
            <Bot size={22} />
          </div>
          <h2>{isRegister ? 'Create your workspace' : 'Welcome back'}</h2>
          <Alert>{error}</Alert>
          <Alert kind="info">{info}</Alert>

          {isRegister && regMode !== 'open' ? (
            <div className="stack">
              <div className="alert alert-info">
                {regMode === 'closed'
                  ? 'Self-registration is closed on this workspace.'
                  : 'Registration is invite-only. Ask your workspace owner for an invite link.'}
              </div>
              <Link className="btn btn-primary btn-block" to="/login">
                Back to sign in
              </Link>
            </div>
          ) : (
            <>
              {isRegister && (
                <>
                  <Field label="Company name">
                    <input required value={form.company_name} onChange={set('company_name')} />
                  </Field>
                  <Field label="Your name">
                    <input value={form.full_name} onChange={set('full_name')} />
                  </Field>
                </>
              )}
              <Field label="Email">
                <input type="email" required autoComplete="email" value={form.email} onChange={set('email')} />
              </Field>
              <Field label="Password">
                <div className="input-wrap">
                  <input
                    style={{ paddingRight: 44 }}
                    type={show ? 'text' : 'password'}
                    required
                    minLength={isRegister ? 8 : undefined}
                    autoComplete={isRegister ? 'new-password' : 'current-password'}
                    value={form.password}
                    onChange={set('password')}
                  />
                  <button
                    type="button"
                    className="icon-button"
                    style={{ position: 'absolute', right: 4, top: 3, border: 0 }}
                    onClick={() => setShow((v) => !v)}
                    aria-label="Toggle password visibility"
                  >
                    {show ? <EyeOff size={16} /> : <Eye size={16} />}
                  </button>
                </div>
                {isRegister && <span className="hint">At least 8 characters, including a letter and a number</span>}
              </Field>
              {!isRegister && (
                <div style={{ display: 'flex', justifyContent: 'flex-end', marginBottom: 12 }}>
                  <Link className="small" to="/forgot-password">
                    Forgot password?
                  </Link>
                </div>
              )}
              <button className="btn btn-primary btn-block" disabled={busy}>
                {busy ? 'Please wait…' : isRegister ? 'Create account' : 'Sign in'}
              </button>
              <p className="muted center small" style={{ marginTop: 18 }}>
                {isRegister ? (
                  <>
                    Already have an account? <Link to="/login">Sign in</Link>
                  </>
                ) : regMode === 'open' ? (
                  <>
                    New here? <Link to="/register">Create an account</Link>
                  </>
                ) : (
                  'Invite-only workspace'
                )}
              </p>
            </>
          )}
        </form>
      </main>
    </div>
  )
}
