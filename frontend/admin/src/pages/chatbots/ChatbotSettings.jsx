import { ArrowLeft, ExternalLink, RefreshCw, Save, Trash2 } from 'lucide-react'
import { useEffect, useState } from 'react'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { Alert, CopyButton, Field, PageHeader } from '../../components/ui/index.jsx'
import { chatbotApi, errorMessage, integrationApi } from '../../services/api'
import Integrations from '../integrations/Integrations'
import KnowledgeBase from '../knowledge/KnowledgeBase'

const TABS = [
  { id: 'general', label: 'General & AI' },
  { id: 'appearance', label: 'Appearance' },
  { id: 'knowledge', label: 'Knowledge' },
  { id: 'integrations', label: 'Integrations' },
  { id: 'install', label: 'Install & test' },
]

const lines = (text) => text.split('\n').map((s) => s.trim()).filter(Boolean)
const DEFAULT_NVIDIA_MODEL_IDS = new Set([
  'nvidia/nemotron-3-super-120b-a12b',
  'nvidia/nemotron-3.5-lightning-30b-a3b',
])

export default function ChatbotSettings() {
  const { id } = useParams()
  const navigate = useNavigate()
  const [params, setParams] = useSearchParams()
  const tab = params.get('tab') || 'general'
  const [bot, setBot] = useState(null)
  const [error, setError] = useState('')

  useEffect(() => {
    chatbotApi.get(id).then(setBot).catch((e) => setError(errorMessage(e)))
  }, [id])

  async function remove() {
    if (!window.confirm(`Delete "${bot.name}" and all its conversations, leads and knowledge? This cannot be undone.`)) return
    await chatbotApi.remove(id)
    navigate('/chatbots')
  }

  if (error) return <Alert>{error}</Alert>
  if (!bot) return <p className="muted">Loading…</p>

  return (
    <>
      <Link to="/chatbots" className="back">
        <ArrowLeft size={16} /> Chatbots
      </Link>
      <PageHeader
        title={bot.name}
        subtitle={<span className={`badge ${bot.is_active ? 'badge-green' : ''}`}>{bot.is_active ? 'Active' : 'Paused'}</span>}
        actions={
          <><Link className="btn" to={`/chatbots/${bot.id}/playground`}>Playground</Link><button type="button" className="btn btn-danger" onClick={remove}>
            <Trash2 size={16} /> Delete
          </button></>
        }
      />
      <div className="tabs">
        {TABS.map((t) => (
          <button key={t.id} type="button" className={tab === t.id ? 'active' : ''} onClick={() => setParams({ tab: t.id })}>
            {t.label}
          </button>
        ))}
      </div>

      {tab === 'general' && <GeneralTab bot={bot} onSaved={setBot} />}
      {tab === 'appearance' && <AppearanceTab bot={bot} onSaved={setBot} />}
      {tab === 'knowledge' && <KnowledgeBase chatbotId={bot.id} />}
      {tab === 'integrations' && <Integrations chatbotId={bot.id} />}
      {tab === 'install' && <InstallTab bot={bot} onSaved={setBot} />}
    </>
  )
}

function useSaver(bot, onSaved) {
  const [status, setStatus] = useState({})
  async function save(body) {
    setStatus({ busy: true })
    try {
      onSaved(await chatbotApi.update(bot.id, body))
      setStatus({ ok: 'Saved' })
    } catch (e) {
      setStatus({ error: errorMessage(e) })
    }
  }
  return [status, save]
}

function GeneralTab({ bot, onSaved }) {
  const [form, setForm] = useState({
    name: bot.name,
    is_active: bot.is_active,
    welcome_message: bot.welcome_message,
    suggested_questions: (bot.suggested_questions || []).join('\n'),
    system_prompt: bot.system_prompt,
    llm_provider: bot.llm_provider || '',
    llm_model: DEFAULT_NVIDIA_MODEL_IDS.has(bot.llm_model) ? '' : bot.llm_model || '',
    temperature: bot.temperature,
    max_tokens: bot.max_tokens,
    enabled_tools: bot.enabled_tools || [],
  })
  const [options, setOptions] = useState(null)
  const [integrationTypes, setIntegrationTypes] = useState([])
  const [status, save] = useSaver(bot, onSaved)

  useEffect(() => {
    chatbotApi.options().then(setOptions)
    integrationApi.list(bot.id).then((rows) => setIntegrationTypes(rows.filter((r) => r.is_enabled).map((r) => r.type)))
  }, [bot.id])

  const set = (key) => (e) => setForm({ ...form, [key]: e.target.type === 'checkbox' ? e.target.checked : e.target.value })
  const toggleTool = (name) =>
    setForm({
      ...form,
      enabled_tools: form.enabled_tools.includes(name) ? form.enabled_tools.filter((t) => t !== name) : [...form.enabled_tools, name],
    })

  function submit(e) {
    e.preventDefault()
    save({
      ...form,
      suggested_questions: lines(form.suggested_questions),
      llm_provider: form.llm_provider || null,
      llm_model: form.llm_model || null,
      temperature: Number(form.temperature),
      max_tokens: Number(form.max_tokens),
    })
  }

  return (
    <form className="card form" onSubmit={submit}>
      <Alert>{status.error}</Alert>
      <div className="row">
        <Field label="Name">
          <input required value={form.name} onChange={set('name')} />
        </Field>
        <label className="checkbox">
          <input type="checkbox" checked={form.is_active} onChange={set('is_active')} /> Active (visible on websites)
        </label>
      </div>
      <Field label="Welcome message">
        <textarea rows={2} value={form.welcome_message} onChange={set('welcome_message')} />
      </Field>
      <Field label="Suggested questions" hint="One per line. Shown as quick-reply buttons before the first message.">
        <textarea rows={3} value={form.suggested_questions} onChange={set('suggested_questions')} />
      </Field>
      <Field label="Instructions (system prompt)" hint="Who the bot is, its tone, what it should and shouldn't do.">
        <textarea rows={7} value={form.system_prompt} onChange={set('system_prompt')} />
      </Field>

      <h3>AI model</h3>
      <div className="row">
        <Field label="Provider" hint={`Platform default: ${options?.default_provider ?? '…'}`}>
          <select value={form.llm_provider} onChange={set('llm_provider')}>
            <option value="">Platform default</option>
            {options?.provider_details?.map((p) => (
              <option key={p.name} value={p.name} disabled={!p.configured && p.name !== 'mock'}>
                {p.label}{!p.configured && p.name !== 'mock' ? ' (not configured)' : ''}
              </option>
            ))}
          </select>
        </Field>
        <Field label="Model" hint={`Provider default: ${options?.provider_details?.find((p) => p.name === form.llm_provider)?.model || options?.default_model || '…'}`}>
          <input
            placeholder={options?.provider_details?.find((p) => p.name === form.llm_provider)?.model || options?.default_model}
            value={form.llm_model}
            onChange={set('llm_model')}
          />
        </Field>
        <Field label="Temperature" hint="0 = precise, 1 = creative">
          <input type="number" min="0" max="2" step="0.1" value={form.temperature} onChange={set('temperature')} />
        </Field>
        <Field label="Max reply tokens" hint="Caps the length of each reply">
          <input type="number" min="50" max="8000" value={form.max_tokens} onChange={set('max_tokens')} />
        </Field>
      </div>

      <h3>Actions the bot can take</h3>
      <div className="tool-list">
        {options?.tools.map((tool) => {
          const missing = tool.requires_integration && !integrationTypes.includes(tool.requires_integration)
          return (
            <label key={tool.name} className="tool">
              <input type="checkbox" checked={form.enabled_tools.includes(tool.name)} onChange={() => toggleTool(tool.name)} />
              <div>
                <strong>{tool.label}</strong>
                <p className="muted small">{tool.description}</p>
                {missing && (
                  <p className="small warn">
                    Needs the “{tool.requires_integration}” integration; add it on the Integrations tab.
                  </p>
                )}
              </div>
            </label>
          )
        })}
      </div>
      <p className="muted small">Custom API integrations are always available to the bot as extra tools.</p>

      <SaveBar status={status} />
    </form>
  )
}

function AppearanceTab({ bot, onSaved }) {
  const [theme, setTheme] = useState(bot.theme)
  const [status, save] = useSaver(bot, onSaved)
  const set = (key) => (e) => setTheme({ ...theme, [key]: e.target.value })

  return (
    <form
      className="card form"
      onSubmit={(e) => {
        e.preventDefault()
        save({ theme })
      }}
    >
      <Alert>{status.error}</Alert>
      <div className="row">
        <Field label="Brand color">
          <input type="color" value={theme.primary_color} onChange={set('primary_color')} />
        </Field>
        <Field label="Text on brand color">
          <input type="color" value={theme.text_color} onChange={set('text_color')} />
        </Field>
        <Field label="Position">
          <select value={theme.position} onChange={set('position')}>
            <option value="right">Bottom right</option>
            <option value="left">Bottom left</option>
          </select>
        </Field>
        <Field label="Color scheme">
          <select value={theme.color_scheme || 'light'} onChange={set('color_scheme')}>
            <option value="light">Light</option>
            <option value="dark">Dark</option>
            <option value="auto">Follow visitor's device</option>
          </select>
        </Field>
      </div>
      <Field label="Avatar image URL" hint="Optional, shown in the chat header.">
        <input value={theme.avatar_url} onChange={set('avatar_url')} placeholder="https://…/logo.png" />
      </Field>
      <Field label="Launcher label" hint="Optional text next to the chat bubble, e.g. 'Chat with us'.">
        <input value={theme.launcher_text} onChange={set('launcher_text')} />
      </Field>

      <div className="preview" style={{ '--p': theme.primary_color, '--t': theme.text_color }}>
        <div className="preview-header">{bot.name}</div>
        <div className="preview-body">
          <div className="preview-msg">{bot.welcome_message}</div>
          <div className="preview-msg preview-user">Hello!</div>
        </div>
      </div>
      <SaveBar status={status} />
    </form>
  )
}

function InstallTab({ bot, onSaved }) {
  const [embed, setEmbed] = useState(null)
  const [domains, setDomains] = useState((bot.allowed_domains || []).join('\n'))
  const [status, save] = useSaver(bot, onSaved)

  useEffect(() => {
    chatbotApi.embed(bot.id).then(setEmbed)
  }, [bot.id, bot.public_key])

  async function rotate() {
    if (!window.confirm('Generate a new key? The old embed code will stop working on all websites.')) return
    onSaved(await chatbotApi.rotateKey(bot.id))
  }

  return (
    <div className="stack">
      <div className="card">
        <h3>1. Add this code to your website</h3>
        <p className="muted">
          Paste it just before <code>&lt;/body&gt;</code> on every page (or once in your site template / WordPress footer / tag
          manager).
        </p>
        <pre className="code">{embed?.snippet}</pre>
        <div className="actions">
          <CopyButton text={embed?.snippet || ''} label="Copy code" />
          <a className="btn" href={`${embed?.api_url}/demo/${bot.public_key}`} target="_blank" rel="noreferrer">
            <ExternalLink size={16} /> Open test page
          </a>
          <button type="button" className="btn" onClick={rotate}>
            <RefreshCw size={16} /> Regenerate key
          </button>
        </div>
        <p className="muted small">
          JavaScript API on the page: <code>GlobalChatbot.open()</code>, <code>.close()</code>, <code>.toggle()</code>,{' '}
          <code>.sendMessage(text)</code>, <code>.reset()</code>
        </p>
      </div>

      <form
        className="card form"
        onSubmit={(e) => {
          e.preventDefault()
          save({ allowed_domains: lines(domains) })
        }}
      >
        <h3>2. Allowed websites</h3>
        <Alert>{status.error}</Alert>
        <Field label="Domains" hint="One per line. Subdomains are included. Leave empty to allow any website (not recommended in production).">
          <textarea rows={3} value={domains} onChange={(e) => setDomains(e.target.value)} placeholder={'example.com\nshop.example.com'} />
        </Field>
        <SaveBar status={status} />
      </form>

      <div className="card">
        <h3>3. Try it</h3>
        <iframe className="demo-frame" title="Chatbot test" src={embed ? `${embed.api_url}/demo/${bot.public_key}` : undefined} />
      </div>
    </div>
  )
}

function SaveBar({ status }) {
  return (
    <div className="save-bar">
      <button className="btn btn-primary" disabled={status.busy}>
        <Save size={16} /> {status.busy ? 'Saving…' : 'Save changes'}
      </button>
      {status.ok && <span className="ok">{status.ok}</span>}
    </div>
  )
}
