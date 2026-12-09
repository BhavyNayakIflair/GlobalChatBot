import { Bot, Grid3X3, List, Plus, Search } from 'lucide-react'
import { useCallback, useEffect, useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import { Alert, Empty, PageHeader } from '../../components/ui/index.jsx'
import { chatbotApi, errorMessage } from '../../services/api'
import { formatDate } from '../../utils/format'

export default function ChatbotList() {
  const [bots, setBots] = useState(null)
  const [error, setError] = useState('')
  const [query, setQuery] = useState('')
  const [view, setView] = useState('grid')

  const loadChatbots = useCallback(async () => {
    setError('')
    try {
      const result = await chatbotApi.list()
      if (!Array.isArray(result)) throw new Error('The chatbot list response was not a list.')
      setBots(result)
    } catch (loadError) {
      setError(errorMessage(loadError))
    }
  }, [])

  useEffect(() => {
    let active = true
    chatbotApi
      .list()
      .then((result) => {
        if (!active) return
        if (!Array.isArray(result)) throw new Error('The chatbot list response was not a list.')
        setError('')
        setBots(result)
      })
      .catch((loadError) => {
        if (active) setError(errorMessage(loadError))
      })
    return () => {
      active = false
    }
  }, [])

  const filtered = useMemo(
    () => (bots || []).filter((bot) => (bot.name || '').toLowerCase().includes(query.toLowerCase())),
    [bots, query],
  )

  return (
    <>
      <PageHeader
        title="Chatbots"
        subtitle="Build and manage every AI experience."
        actions={
          <>
            <div className="segmented">
              <button type="button" aria-label="Grid view" className={view === 'grid' ? 'active' : ''} onClick={() => setView('grid')}>
                <Grid3X3 size={15} />
              </button>
              <button type="button" aria-label="List view" className={view === 'list' ? 'active' : ''} onClick={() => setView('list')}>
                <List size={15} />
              </button>
            </div>
            <Link className="btn btn-primary" to="/chatbots/new">
              <Plus size={16} /> New chatbot
            </Link>
          </>
        }
      />
      <div className="input-wrap" style={{ maxWidth: 340, marginBottom: 14 }}>
        <Search className="input-prefix" size={15} />
        <input placeholder="Search chatbots…" value={query} onChange={(event) => setQuery(event.target.value)} />
      </div>
      {error ? (
        <div className="stack">
          <Alert>{error}</Alert>
          <button type="button" className="btn" onClick={loadChatbots}>
            Retry
          </button>
        </div>
      ) : bots === null ? (
        <div className="grid">
          {[1, 2, 3].map((item) => (
            <div className="card" style={{ height: 170 }} key={item} />
          ))}
        </div>
      ) : filtered.length === 0 ? (
        <Empty title={query ? 'No matching chatbots' : 'Create your first chatbot'}>
          {query ? 'Try another search.' : <Link to="/chatbots/new">Create chatbot</Link>}
        </Empty>
      ) : (
        <div className={view === 'grid' ? 'grid' : 'stack'}>
          {filtered.map((bot) => (
            <Link
              key={bot.id}
              to={`/chatbots/${bot.id}`}
              className="card bot-card"
              style={{ minHeight: view === 'grid' ? 176 : 92 }}
            >
              <div
                className="bot-icon"
                style={{ background: `linear-gradient(135deg,${bot.theme?.primary_color || '#6366f1'},#8b5cf6)` }}
              >
                <Bot size={20} color="white" />
              </div>
              <div className="grow">
                <div style={{ display: 'flex', justifyContent: 'space-between', gap: 8 }}>
                  <strong>{bot.name}</strong>
                  <span className={`badge ${bot.is_active ? 'badge-green' : ''}`}>{bot.is_active ? 'Active' : 'Paused'}</span>
                </div>
                <div className="muted small" style={{ marginTop: 7 }}>
                  Created {formatDate(bot.created_at)}
                </div>
                {view === 'grid' && (
                  <div style={{ display: 'flex', gap: 7, marginTop: 18 }}>
                    <span className="badge">Widget</span>
                    <span className="badge">AI</span>
                  </div>
                )}
              </div>
            </Link>
          ))}
        </div>
      )}
    </>
  )
}
