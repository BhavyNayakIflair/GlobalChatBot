import { ArrowLeft, ExternalLink, RefreshCw, Save, Trash2, Upload, X } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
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

const PREVIEW_REPLY = 'I’m here to help!'

function AppearanceReplyPreview({ animation }) {
  const [frame, setFrame] = useState(() => {
    if (!['typewriter', 'scramble'].includes(animation) || window.matchMedia?.('(prefers-reduced-motion: reduce)').matches) {
      return PREVIEW_REPLY
    }
    return animation === 'typewriter' ? '' : PREVIEW_REPLY.replace(/[^\s]/g, '·')
  })

  useEffect(() => {
    if (!['typewriter', 'scramble'].includes(animation) || window.matchMedia?.('(prefers-reduced-motion: reduce)').matches) {
      return undefined
    }

    const characters = Array.from(PREVIEW_REPLY)
    if (animation === 'typewriter') {
      let revealed = 0
      const intervalId = window.setInterval(() => {
        revealed = Math.min(characters.length, revealed + 1)
        setFrame(characters.slice(0, revealed).join(''))
        if (revealed === characters.length) window.clearInterval(intervalId)
      }, 45)
      return () => window.clearInterval(intervalId)
    }

    let revealed = 0
    const intervalId = window.setInterval(() => {
      revealed = Math.min(characters.length, revealed + 1)
      setFrame(characters.map((character, index) => {
        if (/\s/.test(character) || index < revealed) return character
        return 'ABCDEFGHJKLMNPQRSTUVWXYZ'[Math.floor(Math.random() * 24)]
      }).join(''))
      if (revealed === characters.length) window.clearInterval(intervalId)
    }, 55)
    return () => window.clearInterval(intervalId)
  }, [animation])

  if (animation === 'fade') return <span className="preview-reply-fade">{PREVIEW_REPLY}</span>
  return frame
}

function AppearanceTab({ bot, onSaved }) {
  const [theme, setTheme] = useState(bot.theme)
  const [status, save] = useSaver(bot, onSaved)
  const [avatarError, setAvatarError] = useState('')
  const fileRef = useRef(null)
  const emojiOptions = ['🤖', '✨', '💬', '👋', '🧠', '🚀', '🌟', '🐼', '🦊', '🐸', '🐱', '🦄']
  const set = (key) => (e) => setTheme({ ...theme, [key]: e.target.value })

  function chooseAvatar(file) {
    if (!file) return
    if (!['image/png', 'image/jpeg', 'image/webp', 'image/gif'].includes(file.type)) {
      setAvatarError('Choose a PNG, JPG, WebP, or GIF image.')
      return
    }
    if (file.size > 1024 * 1024) {
      setAvatarError('Choose an image smaller than 1 MB.')
      return
    }
    setAvatarError('')
    const reader = new FileReader()
    reader.onload = () => setTheme({ ...theme, avatar_url: reader.result, avatar_emoji: '' })
    reader.onerror = () => setAvatarError('Could not read the selected image.')
    reader.readAsDataURL(file)
  }

  return (
    <form
      className="card form"
      onSubmit={(e) => {
        e.preventDefault()
        save({ theme })
      }}
    >
      <Alert>{status.error}</Alert>
      <div className="appearance-layout">
        <div className="appearance-controls">
          <section className="appearance-section">
            <div>
              <h3>Brand colors</h3>
              <p className="muted small">Tune the widget to fit your brand.</p>
            </div>
            <div className="row">
              <Field label="Primary color">
                <div className="color-control">
                  <input type="color" value={theme.primary_color} onChange={set('primary_color')} />
                  <input aria-label="Primary color hex value" value={theme.primary_color} onChange={set('primary_color')} />
                </div>
              </Field>
              <Field label="Text on primary">
                <div className="color-control">
                  <input type="color" value={theme.text_color} onChange={set('text_color')} />
                  <input aria-label="Text color hex value" value={theme.text_color} onChange={set('text_color')} />
                </div>
              </Field>
            </div>
            <div className="swatch-row" aria-label="Suggested brand colors">
              {['#4f46e5', '#7c3aed', '#0891b2', '#0f766e', '#ea580c', '#db2777', '#111827'].map((color) => (
                <button
                  type="button"
                  key={color}
                  className={`color-swatch ${theme.primary_color?.toLowerCase() === color ? 'selected' : ''}`}
                  style={{ '--swatch': color }}
                  aria-label={`Set primary color to ${color}`}
                  title={color}
                  onClick={() => setTheme({ ...theme, primary_color: color })}
                />
              ))}
            </div>
          </section>

          <section className="appearance-section">
            <div>
              <h3>Agent identity</h3>
              <p className="muted small">Choose an emoji avatar or upload your own image.</p>
            </div>
            <div className="emoji-picker" role="group" aria-label="Agent avatar emoji">
              {emojiOptions.map((emoji) => (
                <button
                  type="button"
                  key={emoji}
                  className={`emoji-option ${theme.avatar_emoji === emoji ? 'selected' : ''}`}
                  aria-label={`Use ${emoji} as agent avatar`}
                  aria-pressed={theme.avatar_emoji === emoji}
                  onClick={() => {
                    setAvatarError('')
                    setTheme({ ...theme, avatar_emoji: emoji, avatar_url: '' })
                  }}
                >
                  {emoji}
                </button>
              ))}
            </div>
            <div className="avatar-upload-row">
              <div className="avatar-preview" style={{ '--avatar-color': theme.primary_color }}>
                {theme.avatar_url ? <img src={theme.avatar_url} alt="Current agent avatar" /> : theme.avatar_emoji || '🤖'}
              </div>
              <div className="avatar-upload-actions">
                <input
                  ref={fileRef}
                  className="visually-hidden"
                  type="file"
                  accept="image/png,image/jpeg,image/webp,image/gif"
                  aria-label="Upload agent avatar image"
                  onChange={(event) => {
                    chooseAvatar(event.target.files?.[0])
                    event.target.value = ''
                  }}
                />
                <button type="button" className="btn" onClick={() => fileRef.current?.click()}>
                  <Upload size={15} /> Upload image
                </button>
                {(theme.avatar_url || theme.avatar_emoji) && (
                  <button
                    type="button"
                    className="btn"
                    onClick={() => {
                      setAvatarError('')
                      setTheme({ ...theme, avatar_emoji: '', avatar_url: '' })
                    }}
                  >
                    <X size={15} /> Clear
                  </button>
                )}
              </div>
            </div>
            <Alert>{avatarError}</Alert>
            <Field label="Or use an image URL" hint="PNG, JPG, WebP, or GIF. Image URLs are loaded by the visitor's browser.">
              <input
                value={theme.avatar_url?.startsWith('data:') ? '' : theme.avatar_url || ''}
                onChange={(event) => {
                  setAvatarError('')
                  setTheme({ ...theme, avatar_url: event.target.value, avatar_emoji: '' })
                }}
                placeholder="https://example.com/agent.png"
              />
            </Field>
          </section>

          <section className="appearance-section">
            <h3>Widget behavior</h3>
            <div className="row">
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
              <Field label="Launcher label" hint="Optional text next to the chat bubble.">
                <input value={theme.launcher_text || ''} onChange={set('launcher_text')} placeholder="Chat with us" maxLength={32} />
              </Field>
            </div>
          </section>

          <section className="appearance-section">
            <div>
              <h3>Reply animation</h3>
              <p className="muted small">Choose how assistant replies appear in the chat widget.</p>
            </div>
            <Field label="Text effect" hint="Visitors who prefer reduced motion will see replies without animation.">
              <select value={theme.text_animation || 'stream'} onChange={set('text_animation')}>
                <option value="stream">Natural streaming</option>
                <option value="typewriter">Typewriter reveal</option>
                <option value="scramble">Scramble reveal</option>
                <option value="fade">Fade in after reply</option>
                <option value="none">No animation</option>
              </select>
            </Field>
          </section>
        </div>

        <aside className="appearance-preview-column">
          <div className="appearance-preview-heading">
            <div><h3>Live preview</h3><span className="muted small">Updates as you customize</span></div>
            <span className="badge badge-green">Preview</span>
          </div>
          <div
            className={`appearance-preview ${theme.color_scheme === 'dark' ? 'appearance-preview-dark' : ''}`}
            style={{ '--preview-primary': theme.primary_color, '--preview-on-primary': theme.text_color }}
          >
            <div className="appearance-preview-header">
              <div className="avatar-preview avatar-preview-small" style={{ '--avatar-color': theme.primary_color }}>
                {theme.avatar_url ? <img src={theme.avatar_url} alt="" /> : theme.avatar_emoji || '🤖'}
              </div>
              <div className="preview-agent-title"><strong>{bot.name}</strong><span>Typically replies instantly</span></div>
              <span className="preview-header-icon">↻</span><span className="preview-header-icon">×</span>
            </div>
            <div className="appearance-preview-body">
              <div className="preview-bubble">{bot.welcome_message || 'Hi! How can I help you today?'}</div>
              <div className="preview-bubble preview-bubble-user">Hello! 👋</div>
              <div className="preview-bubble preview-bubble-reply">
                <AppearanceReplyPreview key={theme.text_animation || 'stream'} animation={theme.text_animation || 'stream'} />
              </div>
            </div>
            <div className="appearance-preview-composer"><span>Type your message…</span><span className="preview-send">➤</span></div>
            <div className="appearance-preview-launcher" style={{ background: theme.primary_color, color: theme.text_color }}>✦</div>
          </div>
          <p className="muted small">This preview is illustrative. Your saved settings appear on the live widget.</p>
        </aside>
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
        <pre className="code install-code">{embed?.snippet || 'Loading install snippet…'}</pre>
        <div className="actions install-actions">
          <CopyButton text={embed?.snippet || ''} label="Copy code" />
          <a className="btn" href={`${embed?.api_url}/demo/${bot.public_key}`} target="_blank" rel="noreferrer">
            <ExternalLink size={16} /> Open test page
          </a>
          <button type="button" className="btn" onClick={rotate}>
            <RefreshCw size={16} /> Regenerate key
          </button>
        </div>
        <p className="muted small install-api-hint">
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

      <div className="card install-test-card">
        <div>
          <h3>3. Try it</h3>
          <p className="muted small">Preview the chatbot in a responsive demo page.</p>
        </div>
        <div className="demo-frame-wrap">
          <iframe className="demo-frame" title="Chatbot test" src={embed ? `${embed.api_url}/demo/${bot.public_key}` : undefined} />
        </div>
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
