import {
  ArrowLeft,
  Bot,
  CheckCircle2,
  Download,
  MessageSquare,
  Pause,
  Play,
  Search,
  Send,
  ThumbsDown,
  ThumbsUp,
} from 'lucide-react'
import { useCallback, useEffect, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { Alert, Empty, PageHeader } from '../../components/ui/index.jsx'
import { chatbotApi, conversationApi, errorMessage, teamApi } from '../../services/api'
import { formatDate } from '../../utils/format'

export function BotFilter({ value, onChange }) {
  const [bots, setBots] = useState([])
  useEffect(() => {
    chatbotApi.list().then(setBots).catch(() => setBots([]))
  }, [])
  return (
    <select value={value} onChange={(e) => onChange(e.target.value)} style={{ maxWidth: 220 }}>
      <option value="">All chatbots</option>
      {bots.map((b) => (
        <option key={b.id} value={b.id}>
          {b.name}
        </option>
      ))}
    </select>
  )
}

export default function Conversations() {
  const [chatbotId, setChatbotId] = useState('')
  const [statusFilter, setStatusFilter] = useState('')
  const [rows, setRows] = useState(null)
  const [unanswered, setUnanswered] = useState([])
  const [view, setView] = useState('inbox')
  const [q, setQ] = useState('')

  const loadUnanswered = useCallback(() => {
    if (!chatbotId) {
      setUnanswered([])
      return
    }
    conversationApi
      .unanswered(chatbotId, { resolved: false, limit: 50 })
      .then(setUnanswered)
      .catch(() => setUnanswered([]))
  }, [chatbotId])

  useEffect(() => {
    let active = true
    conversationApi
      .list({
        chatbot_id: chatbotId || undefined,
        status: statusFilter || undefined,
        limit: 100,
      })
      .then((data) => {
        if (active) setRows(data)
      })
      .catch(() => {
        if (active) setRows([])
      })
    const unansweredReq = chatbotId
      ? conversationApi.unanswered(chatbotId, { resolved: false, limit: 50 })
      : Promise.resolve([])
    unansweredReq
      .then((items) => {
        if (active) setUnanswered(items)
      })
      .catch(() => {
        if (active) setUnanswered([])
      })
    return () => {
      active = false
    }
  }, [chatbotId, statusFilter])

  async function resolveQuestion(item) {
    await conversationApi.resolveUnanswered(item.id, true)
    loadUnanswered()
  }

  async function exportCsv() {
    const blob = await conversationApi.exportConversations({
      chatbot_id: chatbotId || undefined,
      status: statusFilter || undefined,
    })
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = 'conversations.csv'
    a.click()
    URL.revokeObjectURL(url)
  }

  const filtered = (rows || []).filter(
    (r) => !q || (r.last_message || '').toLowerCase().includes(q.toLowerCase()),
  )

  return (
    <>
      <PageHeader
        title="Conversations"
        subtitle="Monitor visitor chats, take over live conversations, and review unanswered questions."
        actions={
          <>
            <BotFilter value={chatbotId} onChange={setChatbotId} />
            <select value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)} style={{ maxWidth: 140 }}>
              <option value="">All status</option>
              <option value="open">Open</option>
              <option value="pending">Pending</option>
              <option value="closed">Closed</option>
            </select>
            <button type="button" className="btn" onClick={exportCsv}>
              <Download size={15} /> Export CSV
            </button>
          </>
        }
      />
      <div
        style={{
          display: 'flex',
          justifyContent: 'space-between',
          alignItems: 'center',
          gap: 12,
          flexWrap: 'wrap',
          marginBottom: 14,
        }}
      >
        <div className="input-wrap" style={{ maxWidth: 340, flex: 1 }}>
          <Search className="input-prefix" size={15} />
          <input placeholder="Search conversations…" value={q} onChange={(e) => setQ(e.target.value)} />
        </div>
        <div className="segmented">
          <button type="button" className={view === 'inbox' ? 'active' : ''} onClick={() => setView('inbox')}>
            All conversations
          </button>
          <button
            type="button"
            className={view === 'unanswered' ? 'active' : ''}
            onClick={() => setView('unanswered')}
          >
            Unanswered {unanswered.length > 0 ? `(${unanswered.length})` : ''}
          </button>
        </div>
      </div>

      {view === 'unanswered' ? (
        !chatbotId ? (
          <Empty title="Select a chatbot">
            Choose a chatbot above to review its unanswered or negatively rated questions.
          </Empty>
        ) : unanswered.length === 0 ? (
          <Empty title="No unanswered questions">All captured questions for this chatbot have been resolved.</Empty>
        ) : (
          <div className="card">
            <div className="list">
              {unanswered.map((item) => (
                <div key={item.id} className="list-item">
                  <div className="grow">
                    <strong>{item.question}</strong>
                    <div className="muted small" style={{ marginTop: 4 }}>
                      <span className="badge badge-amber" style={{ marginRight: 8 }}>
                        {item.reason}
                      </span>
                      {formatDate(item.created_at)}
                      {item.conversation_id && (
                        <>
                          {' · '}
                          <Link to={`/conversations/${item.conversation_id}`}>View chat</Link>
                        </>
                      )}
                    </div>
                  </div>
                  <button type="button" className="btn" onClick={() => resolveQuestion(item)}>
                    <CheckCircle2 size={14} /> Mark resolved
                  </button>
                </div>
              ))}
            </div>
          </div>
        )
      ) : rows === null ? (
        <div className="card" style={{ height: 280 }} />
      ) : filtered.length === 0 ? (
        <Empty title="No conversations yet">Install a chatbot on your site to begin.</Empty>
      ) : (
        <div className="card" style={{ padding: 0, overflow: 'hidden' }}>
          {filtered.map((c) => (
            <Link
              key={c.id}
              to={`/conversations/${c.id}`}
              className="recent-row"
              style={{ padding: '14px 16px', color: 'var(--text)' }}
            >
              <div className="avatar" style={{ width: 40, height: 40 }}>
                <Bot size={17} />
              </div>
              <div className="grow" style={{ minWidth: 0 }}>
                <div style={{ display: 'flex', justifyContent: 'space-between', gap: 10 }}>
                  <strong>{c.last_message || '(no message)'}</strong>
                  <span className="muted small">{formatDate(c.updated_at)}</span>
                </div>
                <div className="muted small" style={{ marginTop: 4 }}>
                  {c.message_count || 0} messages · {c.page_url || 'Unknown page'}
                  <span className="badge" style={{ marginLeft: 7 }}>
                    {c.status}
                  </span>
                  {c.bot_paused && (
                    <span className="badge badge-green" style={{ marginLeft: 7 }}>
                      human takeover
                    </span>
                  )}
                  {c.meta?.handoff && (
                    <span className="badge badge-amber" style={{ marginLeft: 7 }}>
                      handoff
                    </span>
                  )}
                </div>
              </div>
            </Link>
          ))}
        </div>
      )}
    </>
  )
}

export function ConversationDetail() {
  const { id } = useParams()
  const [conversation, setConversation] = useState(null)
  const [teamUsers, setTeamUsers] = useState([])
  const [reply, setReply] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  const load = useCallback(() => {
    conversationApi.get(id).then(setConversation).catch(() => setConversation(null))
  }, [id])

  useEffect(() => {
    load()
    teamApi.users().then(setTeamUsers).catch(() => setTeamUsers([]))
    const timer = window.setInterval(load, 4000)
    return () => window.clearInterval(timer)
  }, [load])

  async function updateConv(patch) {
    setError('')
    try {
      await conversationApi.update(id, patch)
      load()
    } catch (err) {
      setError(errorMessage(err))
    }
  }

  async function sendReply(e) {
    e.preventDefault()
    if (!reply.trim() || busy) return
    setBusy(true)
    setError('')
    try {
      await conversationApi.reply(id, { content: reply.trim(), pause_bot: true })
      setReply('')
      load()
    } catch (err) {
      setError(errorMessage(err))
    } finally {
      setBusy(false)
    }
  }

  if (!conversation) {
    return (
      <div className="card">
        <p className="muted">Loading conversation…</p>
      </div>
    )
  }

  return (
    <>
      <Link to="/conversations" className="back">
        <ArrowLeft size={16} />
        Conversations
      </Link>
      <PageHeader
        title="Conversation"
        subtitle={`Started ${formatDate(conversation.created_at)} · ${conversation.page_url || 'unknown page'}`}
        actions={
          <>
            <select
              aria-label="Conversation status"
              value={conversation.status}
              onChange={(e) => updateConv({ status: e.target.value })}
              style={{ maxWidth: 130 }}
            >
              <option value="open">open</option>
              <option value="pending">pending</option>
              <option value="closed">closed</option>
            </select>
            <select
              aria-label="Assign teammate"
              value={conversation.assigned_user_id || ''}
              onChange={(e) => updateConv({ assigned_user_id: e.target.value || null })}
              style={{ maxWidth: 190 }}
            >
              <option value="">Unassigned</option>
              {teamUsers.map((u) => (
                <option key={u.id} value={u.id}>
                  {u.full_name || u.email}
                </option>
              ))}
            </select>
            <button
              type="button"
              className={`btn ${conversation.bot_paused ? 'btn-primary' : ''}`}
              onClick={() => updateConv({ bot_paused: !conversation.bot_paused })}
            >
              {conversation.bot_paused ? <Play size={14} /> : <Pause size={14} />}
              {conversation.bot_paused ? 'Resume AI bot' : 'Take over (pause bot)'}
            </button>
            <span className="badge">
              <MessageSquare size={13} />
              {conversation.messages?.length || 0} messages
            </span>
          </>
        }
      />
      <Alert>{error}</Alert>
      <div className="card transcript" style={{ minHeight: 420 }}>
        {conversation.messages
          .filter((m) => m.role === 'user' || m.role === 'assistant')
          .map((m) => (
            <div key={m.id} className={`bubble bubble-${m.role}`}>
              <div className="bubble-text">{m.content}</div>
              <div className="bubble-meta" style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
                <span>
                  {formatDate(m.created_at)}
                  {m.meta?.human_agent && ` · Human (${m.meta.agent_name || 'agent'})`}
                  {m.meta?.sources?.length > 0 && ` · sources: ${m.meta.sources.join(', ')}`}
                  {m.meta?.tools?.length > 0 && ` · actions: ${m.meta.tools.map((t) => t.name).join(', ')}`}
                </span>
                {m.feedback_rating === 'up' && (
                  <span className="badge badge-green">
                    <ThumbsUp size={11} /> Helpful
                  </span>
                )}
                {m.feedback_rating === 'down' && (
                  <span className="badge badge-amber">
                    <ThumbsDown size={11} /> Not helpful
                  </span>
                )}
              </div>
            </div>
          ))}
      </div>

      <form
        className="card"
        style={{ marginTop: 12, display: 'flex', gap: 10, alignItems: 'flex-end' }}
        onSubmit={sendReply}
      >
        <div className="grow">
          <div className="muted small" style={{ marginBottom: 6 }}>
            {conversation.bot_paused
              ? 'AI is paused. Replies are delivered directly to the visitor.'
              : 'Sending a reply will automatically pause the AI bot for live takeover.'}
          </div>
          <textarea
            rows={2}
            placeholder="Write a human agent reply to the visitor…"
            value={reply}
            onChange={(e) => setReply(e.target.value)}
          />
        </div>
        <button className="btn btn-primary" disabled={busy || !reply.trim()}>
          <Send size={15} /> {busy ? 'Sending…' : 'Send reply'}
        </button>
      </form>

      <section className="card" style={{ marginTop: 14 }}>
        <strong>Integration calls</strong>
        <div className="muted small" style={{ margin: '5px 0 12px' }}>
          External APIs invoked while handling this conversation.
        </div>
        {!conversation.integration_calls?.length ? (
          <div className="muted small">No integration calls recorded.</div>
        ) : (
          <div className="integration-call-list">
            {conversation.integration_calls.map((call) => (
              <div className="integration-call-row" key={call.id}>
                <div>
                  <strong>{call.api_name}</strong>
                  <div className="muted small">
                    {call.integration_name || call.integration_type}
                    {call.crm_type ? ` · ${call.crm_type}` : ''}
                    {call.status_code ? ` · HTTP ${call.status_code}` : ''}
                    {call.latency_ms != null ? ` · ${call.latency_ms} ms` : ''}
                  </div>
                  {call.error_message && (
                    <div className="small warn" style={{ marginTop: 4 }}>
                      {call.error_message}
                    </div>
                  )}
                </div>
                <div style={{ textAlign: 'right' }}>
                  <span
                    className={`badge ${call.status === 'success' ? 'badge-green' : call.status === 'failed' ? 'badge-amber' : ''}`}
                  >
                    {call.status}
                  </span>
                  <div className="muted small">{formatDate(call.created_at)}</div>
                </div>
              </div>
            ))}
          </div>
        )}
      </section>
    </>
  )
}
