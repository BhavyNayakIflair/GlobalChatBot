import { Bot, MessageSquare, Plus, Users } from 'lucide-react'
import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { Empty, PageHeader } from '../../components/ui'
import { formatDate } from '../../utils/format'
import { chatbotApi, conversationApi } from '../../services/api'

export default function Dashboard() {
  const [stats, setStats] = useState(null)
  const [conversations, setConversations] = useState([])
  const [options, setOptions] = useState(null)

  useEffect(() => {
    conversationApi.stats().then(setStats)
    conversationApi.list({ limit: 8 }).then(setConversations)
    chatbotApi.options().then(setOptions)
  }, [])

  const tiles = [
    { label: 'Chatbots', value: stats?.chatbots, icon: Bot },
    { label: 'Conversations', value: stats?.conversations, icon: MessageSquare },
    { label: 'Visitor messages', value: stats?.messages, icon: MessageSquare },
    { label: 'Leads', value: stats?.leads, icon: Users },
  ]

  return (
    <>
      <PageHeader
        title="Dashboard"
        actions={
          <Link className="btn btn-primary" to="/chatbots/new">
            <Plus size={16} /> New chatbot 
          </Link>
        }
      />
      {options?.default_provider === 'mock' && (
        <div className="alert alert-info">
          Running with the offline <strong>mock</strong> AI. Set <code>OPENAI_API_KEY</code> in <code>backend/.env</code> for
          real answers. 
        </div>
      )}
      <div className="stats">
        {tiles.map(({ label, value, icon: Icon }) => (
          <div key={label} className="card stat">
            <Icon size={20} className="muted" />
            <div className="stat-value">{value ?? '–'}</div>
            <div className="muted">{label}</div>
          </div>
        ))}
      </div>

      <h2>Recent conversations</h2>
      {conversations.length === 0 ? (
        <Empty>No conversations yet. Install a chatbot on your site to get started.</Empty>
      ) : (
        <div className="card table-wrap">
          <table> 
            <thead>
              <tr>
                <th>Last visitor message</th>
                <th>Messages</th>
                <th>Updated</th>
              </tr>
            </thead>
            <tbody>
              {conversations.map((c) => (
                <tr key={c.id}>
                  <td>
                    <Link to={`/conversations/${c.id}`}>{c.last_message || '(no message)'}</Link>
                  </td>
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
