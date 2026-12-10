import { Building2, CreditCard, Download, ExternalLink, ScrollText, ShieldCheck, Trash2, User, UserPlus, Users } from 'lucide-react'
import { useCallback, useEffect, useState } from 'react'
import { Alert, CopyButton, Field, PageHeader } from '../../components/ui/index.jsx'
import { useAuth } from '../../context/AuthContext'
import { getAdminStrings } from '../../i18n/strings'
import { API_URL, auditApi, authApi, billingApi, errorMessage, gdprApi, teamApi } from '../../services/api'
import { formatDate } from '../../utils/format'

export default function Settings() {
  const { user } = useAuth()
  const strings = getAdminStrings()
  const [tab, setTab] = useState(strings.settings.tabs.profile)
  const [billingEnabled, setBillingEnabled] = useState(false)
  const canViewAudit = user?.role === 'owner' || user?.role === 'admin'

  useEffect(() => {
    let active = true
    billingApi
      .status()
      .then((res) => {
        if (active) setBillingEnabled(!!res?.billing_enabled)
      })
      .catch(() => {})
    return () => {
      active = false
    }
  }, [])

  const tabs = [
    [strings.settings.tabs.profile, User],
    [strings.settings.tabs.workspace, Building2],
    [strings.settings.tabs.team, Users],
    [strings.settings.tabs.security, ShieldCheck],
    ...(billingEnabled ? [[strings.settings.tabs.billing, CreditCard]] : []),
    ...(canViewAudit ? [[strings.settings.tabs.audit, ScrollText]] : []),
  ]

  return (
    <>
      <PageHeader title={strings.settings.title} subtitle={strings.settings.subtitle} />
      <div style={{ display: 'grid', gridTemplateColumns: '220px minmax(0,1fr)', gap: 14 }}>
        <div className="card" style={{ padding: 8, height: 'fit-content' }}>
          {tabs.map(([label, Icon]) => (
            <button
              key={label}
              type="button"
              className={`nav-link ${tab === label ? 'active' : ''}`}
              style={{ width: '100%', border: 0, background: 'transparent', cursor: 'pointer' }}
              onClick={() => setTab(label)}
            >
              <Icon size={16} />
              {label}
            </button>
          ))}
        </div>
        <div className="stack">
          {tab === 'Profile' && (
            <div className="card form narrow" style={{ maxWidth: 760 }}>
              <h3>Profile</h3>
              <dl className="details">
                <dt>Name</dt>
                <dd>{user.full_name || '–'}</dd>
                <dt>Email</dt>
                <dd>{user.email}</dd>
              </dl>
            </div>
          )}
          {tab === 'Workspace' && <WorkspaceTab user={user} />}
          {tab === 'Team' && <TeamTab user={user} />}
          {tab === 'Security' && <SecurityTab />}
          {tab === 'Billing' && billingEnabled && <BillingTab user={user} />}
          {tab === 'Audit log' && canViewAudit && <AuditLogTab />}
        </div>
      </div>
    </>
  )
}

function WorkspaceTab({ user }) {
  const isOwner = user?.role === 'owner'
  const [retentionDays, setRetentionDays] = useState('')
  const [visitorId, setVisitorId] = useState('')
  const [msg, setMsg] = useState('')
  const [error, setError] = useState('')

  useEffect(() => {
    gdprApi
      .getRetention()
      .then((res) => setRetentionDays(res.retention_days ? String(res.retention_days) : ''))
      .catch(() => {})
  }, [])

  async function saveRetention(e) {
    e.preventDefault()
    setError('')
    setMsg('')
    try {
      const days = retentionDays.trim() ? Number(retentionDays) : null
      await gdprApi.updateRetention(days)
      setMsg(days ? `Retention set to ${days} days.` : 'Retention policy cleared.')
    } catch (err) {
      setError(errorMessage(err))
    }
  }

  async function exportWorkspace() {
    setError('')
    try {
      const data = await gdprApi.exportData()
      const blob = new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' })
      const url = URL.createObjectURL(blob)
      const a = document.createElement('a')
      a.href = url
      a.download = 'workspace-gdpr-export.json'
      a.click()
      URL.revokeObjectURL(url)
    } catch (err) {
      setError(errorMessage(err))
    }
  }

  async function deleteVisitor(e) {
    e.preventDefault()
    if (!visitorId.trim()) return
    setError('')
    setMsg('')
    try {
      const res = await gdprApi.deleteVisitor(visitorId.trim())
      setVisitorId('')
      setMsg(`Deleted ${res.deleted_conversations} conversation(s) and ${res.deleted_leads} lead(s).`)
    } catch (err) {
      setError(errorMessage(err))
    }
  }

  return (
    <div className="stack">
      <div className="card form narrow" style={{ maxWidth: 760 }}>
        <h3>Workspace</h3>
        <dl className="details">
          <dt>Company</dt>
          <dd>{user.tenant_name}</dd>
          <dt>Role</dt>
          <dd>{user.role}</dd>
          <dt>API</dt>
          <dd>
            <a href={`${API_URL}/docs`} target="_blank" rel="noreferrer">
              Open API documentation <ExternalLink size={13} />
            </a>
          </dd>
        </dl>
      </div>

      {isOwner && (
        <div className="card form narrow" style={{ maxWidth: 760 }}>
          <h3 style={{ margin: 0 }}>Data privacy &amp; GDPR</h3>
          <Alert>{error}</Alert>
          <Alert kind="info">{msg}</Alert>
          <form className="form" onSubmit={saveRetention}>
            <Field label="Conversation retention (days)" hint="Leave empty to keep indefinitely. Older conversations are purged automatically.">
              <input
                type="number"
                min="1"
                max="3650"
                placeholder="e.g. 90"
                value={retentionDays}
                onChange={(e) => setRetentionDays(e.target.value)}
              />
            </Field>
            <div className="save-bar">
              <button className="btn btn-primary">Save retention</button>
              <button type="button" className="btn" onClick={exportWorkspace}>
                <Download size={14} /> Export workspace JSON
              </button>
            </div>
          </form>

          <form className="form" onSubmit={deleteVisitor} style={{ borderTop: '1px solid var(--border)', paddingTop: 14 }}>
            <Field label="Erase visitor data (GDPR right to erasure)">
              <input
                placeholder="Visitor ID (e.g. vis_...)"
                value={visitorId}
                onChange={(e) => setVisitorId(e.target.value)}
              />
            </Field>
            <div className="save-bar">
              <button className="btn btn-danger" disabled={!visitorId.trim()}>
                <Trash2 size={14} /> Delete visitor data
              </button>
            </div>
          </form>
        </div>
      )}
    </div>
  )
}

function TeamTab({ user }) {
  const isOwner = user?.role === 'owner'
  const [users, setUsers] = useState([])
  const [invites, setInvites] = useState([])
  const [email, setEmail] = useState('')
  const [role, setRole] = useState('member')
  const [createdLink, setCreatedLink] = useState('')
  const [error, setError] = useState('')

  const load = useCallback(() => {
    teamApi.users().then(setUsers).catch(() => setUsers([]))
    if (user?.role === 'owner' || user?.role === 'admin') {
      teamApi.invites().then(setInvites).catch(() => setInvites([]))
    }
  }, [user?.role])

  useEffect(() => {
    load()
  }, [load])

  async function sendInvite(e) {
    e.preventDefault()
    setError('')
    setCreatedLink('')
    try {
      const inv = await teamApi.createInvite({ email, role })
      setEmail('')
      if (inv.invite_url) setCreatedLink(inv.invite_url)
      load()
    } catch (err) {
      setError(errorMessage(err))
    }
  }

  async function updateUser(target, patch) {
    setError('')
    try {
      await teamApi.updateUser(target.id, patch)
      load()
    } catch (err) {
      setError(errorMessage(err))
    }
  }

  async function revokeInvite(inv) {
    await teamApi.revokeInvite(inv.id)
    load()
  }

  return (
    <div className="stack">
      <div className="card">
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 12 }}>
          <div>
            <h3 style={{ margin: 0 }}>Team members</h3>
            <p className="muted small" style={{ margin: '4px 0 0' }}>
              Owners manage users and billing; admins manage bots and integrations; members are read-only.
            </p>
          </div>
          <span className="badge">{users.length}</span>
        </div>
        <Alert>{error}</Alert>
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Member</th>
                <th>Role</th>
                <th>Status</th>
                {isOwner && <th />}
              </tr>
            </thead>
            <tbody>
              {users.map((u) => (
                <tr key={u.id}>
                  <td>
                    <strong>{u.full_name || u.email}</strong>
                    <div className="muted small">{u.email}</div>
                  </td>
                  <td>
                    {isOwner && u.id !== user.id ? (
                      <select
                        value={u.role}
                        onChange={(e) => updateUser(u, { role: e.target.value })}
                        style={{ maxWidth: 130 }}
                      >
                        <option value="member">member</option>
                        <option value="admin">admin</option>
                        <option value="owner">owner</option>
                      </select>
                    ) : (
                      <span className="badge">{u.role}</span>
                    )}
                  </td>
                  <td>
                    <span className={`badge ${u.is_active ? 'badge-green' : 'badge-amber'}`}>
                      {u.is_active ? 'Active' : 'Inactive'}
                    </span>
                  </td>
                  {isOwner && (
                    <td style={{ textAlign: 'right' }}>
                      {u.id !== user.id && (
                        <button
                          type="button"
                          className="btn"
                          onClick={() => updateUser(u, { is_active: !u.is_active })}
                        >
                          {u.is_active ? 'Deactivate' : 'Reactivate'}
                        </button>
                      )}
                    </td>
                  )}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      {isOwner && (
        <form className="card form" onSubmit={sendInvite}>
          <h3 style={{ margin: 0 }}>Invite teammate</h3>
          <div className="row">
            <Field label="Email">
              <input type="email" required value={email} onChange={(e) => setEmail(e.target.value)} />
            </Field>
            <Field label="Role">
              <select value={role} onChange={(e) => setRole(e.target.value)}>
                <option value="member">member (read-only)</option>
                <option value="admin">admin (manage bots &amp; integrations)</option>
              </select>
            </Field>
          </div>
          {createdLink && (
            <div className="alert alert-info" style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
              <span className="grow small">Invite link ready: {createdLink}</span>
              <CopyButton text={createdLink} label="Copy link" />
            </div>
          )}
          <div className="save-bar">
            <button className="btn btn-primary">
              <UserPlus size={15} /> Send invite
            </button>
          </div>
        </form>
      )}

      {invites.length > 0 && (
        <div className="card">
          <strong>Invitations</strong>
          <div className="list" style={{ marginTop: 8 }}>
            {invites.map((inv) => (
              <div key={inv.id} className="list-item">
                <div className="grow">
                  <strong>{inv.email}</strong>
                  <div className="muted small">
                    Role: {inv.role} · Expires {formatDate(inv.expires_at)}
                    {inv.accepted_at ? ' · Accepted' : ''}
                  </div>
                </div>
                {isOwner && !inv.accepted_at && (
                  <button type="button" className="icon-button" onClick={() => revokeInvite(inv)} title="Revoke">
                    <Trash2 size={15} />
                  </button>
                )}
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  )
}

function SecurityTab() {
  const [currentPassword, setCurrentPassword] = useState('')
  const [newPassword, setNewPassword] = useState('')
  const [status, setStatus] = useState({})

  async function submit(e) {
    e.preventDefault()
    setStatus({ busy: true })
    try {
      await authApi.changePassword({ current_password: currentPassword, new_password: newPassword })
      setCurrentPassword('')
      setNewPassword('')
      setStatus({ ok: 'Password updated' })
    } catch (err) {
      setStatus({ error: errorMessage(err) })
    }
  }

  return (
    <div className="card form narrow" style={{ maxWidth: 760 }}>
      <h3>Security</h3>
      <p className="muted">
        Your session uses HttpOnly cookies with short-lived rotating tokens and CSRF protection.
      </p>
      <div className="badge badge-green" style={{ width: 'fit-content' }}>
        <ShieldCheck size={13} /> Protected session
      </div>
      <form className="form" style={{ marginTop: 12 }} onSubmit={submit}>
        <h4 style={{ margin: 0 }}>Change password</h4>
        <Alert>{status.error}</Alert>
        <Field label="Current password">
          <input
            type="password"
            required
            value={currentPassword}
            onChange={(e) => setCurrentPassword(e.target.value)}
          />
        </Field>
        <Field label="New password" hint="At least 8 characters, including a letter and a number">
          <input
            type="password"
            required
            minLength={8}
            value={newPassword}
            onChange={(e) => setNewPassword(e.target.value)}
          />
        </Field>
        <div className="save-bar">
          <button className="btn btn-primary" disabled={status.busy}>
            {status.busy ? 'Updating…' : 'Update password'}
          </button>
          {status.ok && <span className="ok">{status.ok}</span>}
        </div>
      </form>
    </div>
  )
}

function AuditLogTab() {
  const [logs, setLogs] = useState([])
  const [actionFilter, setActionFilter] = useState('')

  useEffect(() => {
    auditApi
      .list({ action: actionFilter || undefined, limit: 100 })
      .then(setLogs)
      .catch(() => setLogs([]))
  }, [actionFilter])

  return (
    <div className="card">
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 12, gap: 10 }}>
        <div>
          <h3 style={{ margin: 0 }}>Audit log</h3>
          <p className="muted small" style={{ margin: '4px 0 0' }}>
            Sensitive security and workspace events.
          </p>
        </div>
        <input
          placeholder="Filter by action (e.g. auth.login)"
          value={actionFilter}
          onChange={(e) => setActionFilter(e.target.value)}
          style={{ maxWidth: 260 }}
        />
      </div>
      <div className="table-wrap">
        <table>
          <thead>
            <tr>
              <th>Time</th>
              <th>Action</th>
              <th>Actor</th>
              <th>Target</th>
              <th>IP</th>
            </tr>
          </thead>
          <tbody>
            {logs.length === 0 ? (
              <tr>
                <td colSpan={5} className="muted small">
                  No audit events recorded.
                </td>
              </tr>
            ) : (
              logs.map((row) => (
                <tr key={row.id}>
                  <td className="muted small">{formatDate(row.created_at)}</td>
                  <td>
                    <span className="badge">{row.action}</span>
                  </td>
                  <td className="small">{row.actor_email || 'system'}</td>
                  <td className="muted small">
                    {row.target_type} {row.target_id ? `(${row.target_id.slice(0, 8)})` : ''}
                  </td>
                  <td className="muted small mono">{row.ip_address || '–'}</td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>
    </div>
  )
}

function BillingTab({ user }) {
  const [data, setData] = useState(null)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState('')
  const canManage = user?.role === 'owner' || user?.role === 'admin'

  useEffect(() => {
    let active = true
    billingApi
      .status()
      .then((res) => {
        if (active) setData(res)
      })
      .catch((err) => {
        if (active) setError(errorMessage(err))
      })
    return () => {
      active = false
    }
  }, [])

  async function startCheckout(plan) {
    setBusy(plan)
    setError('')
    try {
      const { url } = await billingApi.checkout(plan)
      if (url) window.location.assign(url)
    } catch (err) {
      setError(errorMessage(err))
    } finally {
      setBusy('')
    }
  }

  async function openPortal() {
    setBusy('portal')
    setError('')
    try {
      const { url } = await billingApi.portal()
      if (url) window.location.assign(url)
    } catch (err) {
      setError(errorMessage(err))
    } finally {
      setBusy('')
    }
  }

  if (!data && !error) return <div className="card"><p className="muted">Loading billing…</p></div>
  const limits = data?.limits || {}
  const usage = data?.usage || {}
  const meters = [
    ['Messages this month', usage.messages_this_month ?? 0, limits.messages_per_month ?? 1],
    ['Chatbots', usage.bots ?? 0, limits.bots ?? 1],
    ['Knowledge (MB)', usage.knowledge_mb ?? 0, limits.knowledge_mb ?? 1],
    ['Team seats', usage.seats ?? 0, limits.seats ?? 1],
  ]

  return (
    <div className="stack">
      <div className="card form">
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 12 }}>
          <div>
            <h3 style={{ margin: 0 }}>Plan & Usage</h3>
            <p className="muted small" style={{ margin: '4px 0 0' }}>
              Current plan: <strong style={{ textTransform: 'capitalize' }}>{data?.plan}</strong> ({data?.subscription_status})
            </p>
          </div>
          {canManage && (
            <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
              {data?.plan !== 'pro' && data?.plan !== 'business' && (
                <button type="button" className="btn btn-primary" disabled={!!busy} onClick={() => startCheckout('pro')}>
                  {busy === 'pro' ? 'Redirecting…' : 'Upgrade to Pro'}
                </button>
              )}
              {data?.plan !== 'business' && (
                <button type="button" className="btn" disabled={!!busy} onClick={() => startCheckout('business')}>
                  {busy === 'business' ? 'Redirecting…' : 'Upgrade to Business'}
                </button>
              )}
              {data?.subscription_status !== 'inactive' && (
                <button type="button" className="btn" disabled={!!busy} onClick={openPortal}>
                  {busy === 'portal' ? 'Opening…' : 'Manage subscription'}
                </button>
              )}
            </div>
          )}
        </div>
        <Alert>{error}</Alert>
        <div className="stack" style={{ marginTop: 12 }}>
          {meters.map(([label, current, limit]) => {
            const pct = Math.min(100, Math.round((Number(current) / Math.max(1, Number(limit))) * 100))
            return (
              <div key={label}>
                <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: 4 }}>
                  <span className="small">{label}</span>
                  <span className="small muted">{current} / {limit}</span>
                </div>
                <div style={{ height: 8, borderRadius: 999, background: 'var(--border)', overflow: 'hidden' }}>
                  <div style={{ width: `${pct}%`, height: '100%', background: pct >= 90 ? '#ef4444' : 'var(--accent, #6366f1)' }} />
                </div>
              </div>
            )
          })}
        </div>
      </div>
    </div>
  )
}
