import { Download } from 'lucide-react'
import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { Empty, PageHeader } from '../../components/ui'
import { formatDate } from '../../utils/format'
import { conversationApi } from '../../services/api'
import { BotFilter } from '../conversations/Conversations'

export default function Leads() {
  const [chatbotId, setChatbotId] = useState('')
  const [leads, setLeads] = useState(null)

  useEffect(() => {
    conversationApi.leads({ chatbot_id: chatbotId || undefined }).then(setLeads)
  }, [chatbotId])

  async function exportCsv() {
    const blob = await conversationApi.exportLeads({ chatbot_id: chatbotId || undefined })
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = 'leads.csv'
    a.click()
    URL.revokeObjectURL(url)
  }

  return (
    <>
      <PageHeader
        title="Leads"
        subtitle="Contact details collected by your chatbots."
        actions={
          <>
            <BotFilter value={chatbotId} onChange={setChatbotId} />
            <button type="button" className="btn" onClick={exportCsv}>
              <Download size={16} /> Export CSV
            </button>
          </>
        }
      />
      {leads === null ? (
        <p className="muted">Loading…</p>
      ) : leads.length === 0 ? (
        <Empty>No leads yet. Enable the “Lead capture” action on a chatbot.</Empty>
      ) : (
        <div className="card table-wrap">
          <table>
            <thead>
              <tr>
                <th>Name</th>
                <th>Email</th>
                <th>Phone</th>
                <th>Note</th>
                <th>Date</th>
              </tr>
            </thead>
            <tbody>
              {leads.map((l) => (
                <tr key={l.id}>
                  <td>{l.name || '–'}</td>
                  <td>{l.email ? <a href={`mailto:${l.email}`}>{l.email}</a> : '–'}</td>
                  <td>{l.phone || '–'}</td>
                  <td className="truncate">
                    {l.conversation_id ? <Link to={`/conversations/${l.conversation_id}`}>{l.note || 'View chat'}</Link> : l.note}
                  </td>
                  <td className="muted">{formatDate(l.created_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </>
  )
}
