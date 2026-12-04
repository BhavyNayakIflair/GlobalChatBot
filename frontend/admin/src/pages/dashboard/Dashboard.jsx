import { Area, AreaChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis } from 'recharts'
import { Activity, Bot, MessageSquare, Plus, RefreshCw, Users, Plug } from 'lucide-react'
import { useEffect, useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import { motion, useReducedMotion } from 'framer-motion'
import { Empty, PageHeader, Skeleton } from '../../components/ui/index.jsx'
import { useAuth } from '../../context/AuthContext'
import { chatbotApi, conversationApi, errorMessage } from '../../services/api'
import { formatDate } from '../../utils/format'

const PERIODS = [
  { days: 7, label: '7D' },
  { days: 30, label: '30D' },
  { days: 90, label: '90D' },
]

const DASHBOARD_QUOTES = [
  'Great things are done by a series of small things brought together.',
  'The secret of getting ahead is getting started.',
  'It always seems impossible until it is done.',
  'Success is the sum of small efforts, repeated day in and day out.',
  'The way to get started is to quit talking and begin doing.',
  'Alone we can do so little; together we can do so much.',
  'Believe you can and you are halfway there.',
  'Your only limit is your mind.',
  'Dream big, start small, act now.',
  'Discipline is the bridge between goals and accomplishment.',
  'Great things never come from comfort zones.',
  'Do something today that your future self will thank you for.',
  'Success does not come to you; you go to it.',
  'The harder you work, the luckier you get.',
  'Focus on progress, not perfection.',
  'Small steps every day lead to big results.',
  'Don’t watch the clock; do what it does. Keep going.',
  'Your future is created by what you do today, not tomorrow.',
  'The best way out is always through.',
  'Opportunities don’t happen. You create them.',
  'Action is the foundational key to all success.',
  'Success is walking from failure to failure with no loss of enthusiasm.',
  'Greatness begins where excuses end.',
  'Make each day your masterpiece.',
  'Work hard in silence; let success make the noise.',
  'The journey of a thousand miles begins with one step.',
  'Consistency transforms average into excellence.',
  'Every accomplishment starts with the decision to try.',
  'Stay focused, stay humble, keep moving forward.',
  'Nothing worth having comes easy.',
  'Your mindset determines your direction.',
  'Hard work beats talent when talent doesn’t work hard.',
  'Turn your obstacles into opportunities.',
  'Growth begins at the end of your comfort zone.',
  'Success is not final, failure is not fatal; it is the courage to continue that counts.',
  'Be stronger than your excuses.',
  'The difference between ordinary and extraordinary is that little extra.',
  'If you can dream it, you can do it.',
  'Strive for progress, not perfection.',
  'A goal without a plan is just a wish.',
  'The only way to do great work is to love what you do.',
  'Don’t stop when you’re tired. Stop when you’re done.',
  'Everything you can imagine is real.',
  'It’s never too late to be what you might have been.',
  'Keep your eyes on the stars and your feet on the ground.',
  'You don’t have to be perfect to be amazing.',
  'Success is built on persistence, patience, and purpose.',
  'The mind is everything. What you think, you become.',
  'Start where you are. Use what you have. Do what you can.',
  'Every day is another chance to get better.',
];

function dayLabel(isoDate, days) {
  const date = new Date(`${isoDate}T00:00:00Z`)
  return days === 7
    ? date.toLocaleDateString(undefined, { weekday: 'short', timeZone: 'UTC' })
    : date.toLocaleDateString(undefined, { month: 'short', day: 'numeric', timeZone: 'UTC' })
}

function timeGreeting(date) {
  const hour = date.getHours()
  if (hour >= 5 && hour < 12) return 'Good morning'
  if (hour >= 12 && hour < 17) return 'Good afternoon'
  if (hour >= 17 && hour < 22) return 'Good evening'
  return 'Good night'
}

export default function Dashboard() {
  const { user } = useAuth()
  const reduceMotion = useReducedMotion()
  const [stats, setStats] = useState(null)
  const [conversations, setConversations] = useState(null)
  const [bots, setBots] = useState(null)
  const [analytics, setAnalytics] = useState(null)
  const [now, setNow] = useState(() => new Date())
  const [quote] = useState(() => DASHBOARD_QUOTES[Math.floor(Math.random() * DASHBOARD_QUOTES.length)])
  const [period, setPeriod] = useState(30)
  const [reloadId, setReloadId] = useState(0)
  const [error, setError] = useState('')
  const [refreshing, setRefreshing] = useState(false)
  const [updatedAt, setUpdatedAt] = useState(null)

  useEffect(() => {
    const intervalId = window.setInterval(() => setNow(new Date()), 60_000)
    return () => window.clearInterval(intervalId)
  }, [])

  useEffect(() => {
    let active = true
    const load = async () => {
      setRefreshing(true)
      try {
        const [nextStats, recentConversations, nextBots, nextAnalytics] = await Promise.all([
          conversationApi.stats(),
          conversationApi.list({ limit: 8 }),
          chatbotApi.list(),
          conversationApi.analytics(period),
        ])
        if (!Array.isArray(recentConversations) || !Array.isArray(nextBots)) {
          throw new Error('The dashboard API returned an unexpected response.')
        }
        if (!active) return
        setStats(nextStats)
        setConversations(recentConversations)
        setBots(nextBots)
        setAnalytics(nextAnalytics)
        setUpdatedAt(new Date())
        setError('')
      } catch (loadError) {
        if (active) setError(errorMessage(loadError))
      } finally {
        if (active) setRefreshing(false)
      }
    }

    load()
    const intervalId = window.setInterval(load, 60_000)
    return () => {
      active = false
      window.clearInterval(intervalId)
    }
  }, [period, reloadId])

  const chartData = useMemo(
    () =>
      (analytics?.daily || []).map((day) => ({
        ...day,
        label: dayLabel(day.date, period),
      })),
    [analytics, period],
  )

  const loading = stats === null || analytics === null || conversations === null || bots === null
  const firstName = user?.full_name?.trim().split(/\s+/)[0] || 'there'
  const tiles = [
    { label: 'Chatbots', value: stats?.chatbots, detail: 'Total in workspace', icon: Bot },
    { label: 'Active chatbots', value: stats?.active_chatbots, detail: 'Currently enabled', icon: Activity },
    { label: 'Conversations', value: stats?.conversations, detail: 'All time', icon: MessageSquare },
    { label: 'Visitor messages', value: stats?.messages, detail: 'All time', icon: MessageSquare },
    { label: 'Leads', value: stats?.leads, detail: 'All time', icon: Users },
    { label: 'API calls', value: stats?.integration_calls, detail: 'Tracked integrations', icon: Plug },
  ]

  return (
    <>
      <div className="hero card">
        <span className="badge badge-green">Workspace analytics</span>
        <motion.h2
          key={`${timeGreeting(now)}-${firstName}`}
          initial={reduceMotion ? false : { opacity: 0, y: 10 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: reduceMotion ? 0 : 0.45, ease: 'easeOut' }}
          style={{ marginTop: 14 }}
        >
          {timeGreeting(now)}, {firstName}.
        </motion.h2>
        <motion.p
          className="hero-quote"
          initial={reduceMotion ? false : { opacity: 0, y: 6 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: reduceMotion ? 0 : 0.5, delay: reduceMotion ? 0 : 0.12, ease: 'easeOut' }}
        >
          “{quote}”
        </motion.p>
        <p>Live totals and complete activity trends across your workspace.</p>
        <div className="hero-actions">
          <Link className="btn btn-primary" to="/chatbots/new">
            <Plus size={16} /> Create chatbot
          </Link>
        </div>
      </div>
      <PageHeader
        title="Command center"
        subtitle="All-time KPI totals · daily trends use the selected UTC date range."
        actions={
          <button type="button" className="btn" onClick={() => setReloadId((current) => current + 1)} disabled={refreshing}>
            <RefreshCw size={15} className={refreshing ? 'spin' : ''} />
            {refreshing ? 'Refreshing…' : 'Refresh'}
          </button>
        }
      />
      {error && <div className="alert" role="alert">Dashboard refresh failed: {error}. Showing the last successfully loaded data where available.</div>}
      {loading ? (
        <div className="stats">
          {[1, 2, 3, 4, 5].map((item) => (
            <div className="card stat-card" key={item}>
              <Skeleton style={{ height: 38 }} />
              <Skeleton style={{ height: 28, width: 70, marginTop: 14 }} />
            </div>
          ))}
        </div>
      ) : (
        <div className="stats">
          {tiles.map(({ label, value, detail, icon: Icon }, index) => (
            <motion.div
              className="card stat-card"
              key={label}
              initial={{ opacity: 0, y: 8 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ delay: index * 0.04 }}
            >
              <div className="stat-top">
                <span className="stat-label">{label}</span>
                <span className="stat-icon"><Icon size={17} /></span>
              </div>
              <div className="stat-value">{value ?? 0}</div>
              <div className="muted small">{detail}</div>
            </motion.div>
          ))}
        </div>
      )}

      <div className="dashboard-grid" style={{ marginTop: 14 }}>
        <section className="card chart-card">
          <div className="chart-heading">
            <div>
              <strong>Conversations &amp; leads over time</strong>
              <div className="muted small">
                Exact created-date counts · {analytics?.start_date || '—'} to {analytics?.end_date || '—'} UTC
              </div>
            </div>
            <div className="segmented" aria-label="Analytics date range">
              {PERIODS.map(({ days, label }) => (
                <button
                  type="button"
                  key={days}
                  className={period === days ? 'active' : ''}
                  aria-pressed={period === days}
                  onClick={() => setPeriod(days)}
                >
                  {label}
                </button>
              ))}
            </div>
          </div>
          {chartData.length ? (
            <ResponsiveContainer width="100%" height={260}>
              <AreaChart data={chartData} margin={{ top: 10, right: 8, left: -18, bottom: 0 }}>
                <defs>
                  <linearGradient id="conversations-fill" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="0%" stopColor="#818cf8" stopOpacity={0.28} />
                    <stop offset="100%" stopColor="#818cf8" stopOpacity={0} />
                  </linearGradient>
                  <linearGradient id="leads-fill" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="0%" stopColor="#22d3ee" stopOpacity={0.2} />
                    <stop offset="100%" stopColor="#22d3ee" stopOpacity={0} />
                  </linearGradient>
                </defs>
                <CartesianGrid vertical={false} stroke="var(--border)" strokeDasharray="3 5" />
                <XAxis dataKey="label" tick={{ fill: 'var(--muted)', fontSize: 11 }} axisLine={false} tickLine={false} minTickGap={20} />
                <Tooltip
                  labelFormatter={(_, rows) => rows?.[0]?.payload?.date || ''}
                  formatter={(value, name) => [value, name === 'Conversations' ? 'Conversations' : 'Leads']}
                  contentStyle={{ background: 'var(--surface-2)', border: '1px solid var(--border)', borderRadius: 10 }}
                />
                <Area type="monotone" dataKey="conversations" name="Conversations" stroke="#818cf8" strokeWidth={2} fill="url(#conversations-fill)" />
                <Area type="monotone" dataKey="leads" name="Leads" stroke="#22d3ee" strokeWidth={2} fill="url(#leads-fill)" />
              </AreaChart>
            </ResponsiveContainer>
          ) : (
            <Empty title="Analytics unavailable" illustration={false}>No daily analytics were returned for this date range.</Empty>
          )}
          {analytics && (
            <div className="chart-totals">
              <span><i className="chart-key chart-key-conversations" />{analytics.total_conversations} conversations</span>
              <span><i className="chart-key chart-key-leads" />{analytics.total_leads} leads</span>
              {analytics.totals && (
                <>
                  <span>{(analytics.totals.tokens || 0).toLocaleString()} tokens</span>
                  <span>${Number(analytics.totals.cost_usd || 0).toFixed(4)} est. cost</span>
                </>
              )}
            </div>
          )}
        </section>
        <aside className="card period-summary">
          <div>
            <strong>Selected period</strong>
            <div className="muted small">Exact totals for {period} UTC calendar days</div>
          </div>
          <div className="period-summary-value">
            <span className="stat-icon"><MessageSquare size={17} /></span>
            <div><strong>{analytics?.total_conversations ?? '—'}</strong><span>Conversations</span></div>
          </div>
          <div className="period-summary-value">
            <span className="stat-icon period-lead-icon"><Users size={17} /></span>
            <div><strong>{analytics?.total_leads ?? '—'}</strong><span>Leads ({analytics?.totals?.lead_conversion_rate ?? 0}% conv.)</span></div>
          </div>
          {analytics?.totals && (
            <div className="activity-summary">
              <div className="activity-summary-row">
                <span className="muted small">Feedback score</span>
                <strong>{analytics.totals.feedback_score != null ? `${analytics.totals.feedback_score}%` : '—'}</strong>
              </div>
              <div className="activity-summary-row">
                <span className="muted small">Unanswered rate</span>
                <strong>{analytics.totals.unanswered_rate ?? 0}%</strong>
              </div>
              <div className="activity-summary-row">
                <span className="muted small">Integration success</span>
                <strong>{analytics.totals.integration_success_rate != null ? `${analytics.totals.integration_success_rate}%` : '—'}</strong>
              </div>
            </div>
          )}
          <div className="muted small">{updatedAt ? `Updated ${formatDate(updatedAt.toISOString())}` : 'Loading analytics…'}</div>
        </aside>
      </div>

      <div className="dashboard-grid" style={{ marginTop: 14 }}>
        <section className="card">
          <strong>Integration activity</strong>
          <div className="muted small" style={{ margin: '5px 0 14px' }}>CRM and API calls across all conversations.</div>
          {!stats?.integration_types?.length ? <Empty title="No integration calls yet" illustration={false}>Calls will appear here as conversations use integrations.</Empty> : (
            <div className="activity-summary">{stats.integration_types.map((item) => <div className="activity-summary-row" key={item.name}><span>{item.name}</span><strong>{item.count}</strong></div>)}</div>
          )}
          {stats?.crm_types?.length > 0 && <div className="muted small" style={{ marginTop: 14 }}>CRM types: {stats.crm_types.map((item) => `${item.name} (${item.count})`).join(' · ')}</div>}
        </section>
        <section className="card">
          <div style={{ display: 'flex', justifyContent: 'space-between' }}>
            <strong>Recent conversations</strong>
            <Link className="muted small" to="/conversations">View all</Link>
          </div>
          {!conversations?.length ? (
            <Empty title="No conversations yet" illustration={false}>Install a chatbot to start receiving chats.</Empty>
          ) : (
            conversations.slice(0, 6).map((conversation) => (
              <Link className="recent-row" key={conversation.id} to={`/conversations/${conversation.id}`}>
                <div className="avatar" style={{ width: 32, height: 32 }}>
                  {(conversation.last_message || '?').slice(0, 1).toUpperCase()}
                </div>
                <div className="grow truncate">
                  <strong style={{ color: 'var(--text)' }}>{conversation.last_message || '(no message)'}</strong>
                  <div className="muted small">{conversation.message_count || 0} messages</div>
                </div>
              </Link>
            ))
          )}
        </section>
        <section className="card">
          <strong>Chatbots</strong>
          {!bots?.length ? (
            <Empty title="No chatbots" illustration={false}>Create your first AI assistant.</Empty>
          ) : (
            bots.slice(0, 5).map((bot) => (
              <Link className="recent-row bot-card" key={bot.id} to={`/chatbots/${bot.id}`}>
                <div className="bot-icon" style={{ background: bot.theme?.primary_color || 'var(--primary)', width: 36, height: 36 }}>
                  <Bot size={16} color="white" />
                </div>
                <div className="grow">
                  <strong style={{ color: 'var(--text)' }}>{bot.name}</strong>
                  <div className="muted small">{bot.is_active ? 'Active' : 'Paused'}</div>
                </div>
              </Link>
            ))
          )}
        </section>
      </div>
    </>
  )
}
