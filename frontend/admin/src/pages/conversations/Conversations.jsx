import { ArrowLeft } from 'lucide-react'
import { useEffect, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { Empty, PageHeader } from '../../components/ui'
import { formatDate } from '../../utils/format'
import { chatbotApi, conversationApi } from '../../services/api'

export function BotFilter({ value, onChange }) {
  const [bots, setBots] = useState([])
  useEffect(() => {
    chatbotApi.list().then(setBots)
  }, [])
  return (
    <select value={value} onChange={(e) => onChange(e.target.value)}>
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
  const [rows, setRows] = useState(null)

  useEffect(() => {
    conversationApi.list({ chatbot_id: chatbotId || undefined, limit: 100 }).then(setRows)
  }, [chatbotId])

  return (
    <>
      <PageHeader title="Conversations" actions={<BotFilter value={chatbotId} onChange={setChatbotId} />} />
      {rows === null ? (
        <p className="muted">Loading…</p>
      ) : rows.length === 0 ? (
        <Empty>No conversations yet.</Empty>
      ) : (
        <div className="card table-wrap">
          <table>
            <thead>
              <tr>
                <th>Last visitor message</th>
                <th>Page</th>
                <th>Messages</th>
                <th>Updated</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((c) => (
                <tr key={c.id}>
                  <td>
                    <Link to={`/conversations/${c.id}`}>{c.last_message || '(no message)'}</Link>
                    {c.meta?.handoff && <span className="badge badge-amber">handoff</span>}
                  </td>
                  <td className="muted truncate">{c.page_url}</td>
                  <td>{c.message_count}</td>
                  <td className="muted">{formatDate(c.updated_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </>
  )
}

export function ConversationDetail() {
  const { id } = useParams()
  const [conversation, setConversation] = useState(null)

  useEffect(() => {
    conversationApi.get(id).then(setConversation)
  }, [id])

  if (!conversation) return <p className="muted">Loading…</p>

  return (
    <>
      <Link to="/conversations" className="back">
        <ArrowLeft size={16} /> Conversations
      </Link>
      <PageHeader title="Conversation" subtitle={`Started ${formatDate(conversation.created_at)} · ${conversation.page_url || 'unknown page'}`} />
      <div className="card transcript">
        {conversation.messages
          .filter((m) => m.role === 'user' || m.role === 'assistant')
          .map((m) => (
            <div key={m.id} className={`bubble bubble-${m.role}`}>
              <div className="bubble-text">{m.content}</div>
              <div className="bubble-meta">
                {formatDate(m.created_at)}
                {m.meta?.sources?.length > 0 && ` · sources: ${m.meta.sources.join(', ')}`}
                {m.meta?.tools?.length > 0 && ` · actions: ${m.meta.tools.map((t) => t.name).join(', ')}`}
              </div>
            </div>
          ))}
      </div>
    </>
  )
}
