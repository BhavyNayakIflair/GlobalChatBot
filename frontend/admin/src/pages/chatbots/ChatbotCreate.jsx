import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { Alert, Field, PageHeader } from '../../components/ui'
import { chatbotApi, errorMessage } from '../../services/api'

export default function ChatbotCreate() {
  const navigate = useNavigate()
  const [form, setForm] = useState({ name: '', welcome_message: '', website: '' })
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  async function submit(e) {
    e.preventDefault()
    setBusy(true)
    try {
      const bot = await chatbotApi.create({
        name: form.name,
        welcome_message: form.welcome_message || undefined,
        allowed_domains: form.website ? [form.website] : [],
        enabled_tools: ['capture_lead'],
      })
      navigate(`/chatbots/${bot.id}?tab=knowledge`)
    } catch (err) {
      setError(errorMessage(err))
      setBusy(false)
    }
  }

  return (
    <>
      <PageHeader title="New chatbot" subtitle="You can change everything later." />
      <form className="card form narrow" onSubmit={submit}>
        <Alert>{error}</Alert>
        <Field label="Name" hint="Shown in the chat header, e.g. 'Acme Support'">
          <input required value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} />
        </Field>
        <Field label="Welcome message">
          <textarea
            rows={2}
            placeholder="Hi! 👋 How can I help you today?"
            value={form.welcome_message}
            onChange={(e) => setForm({ ...form, welcome_message: e.target.value })}
          />
        </Field>
        <Field label="Website domain" hint="Only this domain (and its subdomains) may load the bot. Leave empty to allow any.">
          <input placeholder="example.com" value={form.website} onChange={(e) => setForm({ ...form, website: e.target.value })} />
        </Field>
        <button className="btn btn-primary" disabled={busy}>
          {busy ? 'Creating…' : 'Create chatbot'}
        </button>
      </form>
    </>
  )
}
