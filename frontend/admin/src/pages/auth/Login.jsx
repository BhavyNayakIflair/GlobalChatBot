import { Bot } from 'lucide-react'
import { useState } from 'react'
import { Link, Navigate, useNavigate } from 'react-router-dom'
import { Alert, Field } from '../../components/ui'
import { useAuth } from '../../context/AuthContext'
import { errorMessage } from '../../services/api'

export default function Login({ mode = 'login' }) {
  const isRegister = mode === 'register'
  const { user, login, register } = useAuth()
  const navigate = useNavigate()
  const [form, setForm] = useState({ company_name: '', full_name: '', email: '', password: '' })
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  if (user) return <Navigate to="/" replace />

  const set = (key) => (e) => setForm({ ...form, [key]: e.target.value })

  async function submit(e) {
    e.preventDefault()
    setBusy(true)
    setError('')
    try {
      if (isRegister) await register(form)
      else await login({ email: form.email, password: form.password })
      navigate('/')
    } catch (err) {
      setError(errorMessage(err))
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="auth-page">
      <form className="card auth-card" onSubmit={submit}>
        <div className="brand brand-lg">
          <Bot size={26} /> Global Chatbot
        </div>
        <h2>{isRegister ? 'Create your account' : 'Sign in'}</h2>
        <Alert>{error}</Alert>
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
        <Field label="Password" hint={isRegister ? 'At least 8 characters' : undefined}>
          <input
            type="password"
            required
            minLength={isRegister ? 8 : undefined}
            autoComplete={isRegister ? 'new-password' : 'current-password'}
            value={form.password}
            onChange={set('password')}
          />
        </Field>
        <button className="btn btn-primary btn-block" disabled={busy}>
          {busy ? 'Please wait…' : isRegister ? 'Create account' : 'Sign in'}
        </button>
        <p className="muted center">
          {isRegister ? (
            <>
              Already have an account? <Link to="/login">Sign in</Link>
            </>
          ) : (
            <>
              New here? <Link to="/register">Create an account</Link>
            </>
          )}
        </p>
      </form>
    </div>
  )
}
