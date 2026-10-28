import { Bot, Plus } from 'lucide-react'
import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { Empty, PageHeader } from '../../components/ui'
import { formatDate } from '../../utils/format'
import { chatbotApi } from '../../services/api'

export default function ChatbotList() {
  const [bots, setBots] = useState(null)

  useEffect(() => {
    chatbotApi.list().then(setBots)
  }, [])

  return (
    <>
      <PageHeader
        title="Chatbots"
        subtitle="Each chatbot has its own knowledge, behaviour, look and integrations."
        actions={
          <Link className="btn btn-primary" to="/chatbots/new">
            <Plus size={16} /> New chatbot
          </Link>
        }
      />
      {bots === null ? (
        <p className="muted">Loading…</p>
      ) : bots.length === 0 ? (
        <Empty>
          No chatbots yet. <Link to="/chatbots/new">Create your first one</Link>.
        </Empty>
      ) : (
        <div className="grid">
          {bots.map((bot) => (
            <Link key={bot.id} to={`/chatbots/${bot.id}`} className="card bot-card">
              <div className="bot-icon" style={{ background: bot.theme?.primary_color }}>
                <Bot size={20} color={bot.theme?.text_color || '#fff'} />
              </div>
              <div>
                <strong>{bot.name}</strong>
                <div className="muted small">
                  <span className={`badge ${bot.is_active ? 'badge-green' : ''}`}>{bot.is_active ? 'Active' : 'Paused'}</span>{' '}
                  Created {formatDate(bot.created_at)}
                </div>
              </div>
            </Link>
          ))}
        </div>
      )}
    </>
  )
}
