import { Plug, Plus, RefreshCw, Send, Trash2 } from 'lucide-react'
import { useCallback, useEffect, useState } from 'react'
import { Alert, Field, PageHeader } from '../../components/ui/index.jsx'
import { conversationApi, errorMessage, integrationApi, jobsApi } from '../../services/api'
import { formatDate } from '../../utils/format'

export default function Integrations({ chatbotId }) {
  const [types, setTypes] = useState({})
  const [items, setItems] = useState([])
  const [calls, setCalls] = useState([])
  const [deadJobs, setDeadJobs] = useState([])
  const [editing, setEditing] = useState(null)
  const [testResults, setTestResults] = useState({})
  const [testingId, setTestingId] = useState(null)

  const load = useCallback(() => {
    integrationApi.list(chatbotId).then(setItems).catch(() => setItems([]))
    conversationApi.integrationCalls({ chatbot_id: chatbotId, limit: 25 }).then(setCalls).catch(() => setCalls([]))
    jobsApi.list(chatbotId, { status: 'dead_letter', limit: 10 }).then(setDeadJobs).catch(() => setDeadJobs([]))
  }, [chatbotId])

  useEffect(() => {
    integrationApi.types().then(setTypes).catch(() => setTypes({}))
    load()
  }, [load])

  async function toggle(item) {
    await integrationApi.update(chatbotId, item.id, { is_enabled: !item.is_enabled })
    load()
  }

  async function remove(item) {
    if (!window.confirm(`Remove "${item.name}"?`)) return
    await integrationApi.remove(chatbotId, item.id)
    load()
  }

  async function sendTest(item) {
    setTestingId(item.id)
    try {
      const res = await integrationApi.test(chatbotId, item.id)
      setTestResults((prev) => ({ ...prev, [item.id]: res }))
      load()
    } catch (err) {
      setTestResults((prev) => ({
        ...prev,
        [item.id]: { ok: false, error_message: errorMessage(err) },
      }))
    } finally {
      setTestingId(null)
    }
  }

  async function retryJob(job) {
    await jobsApi.retry(job.id)
    load()
  }

  const lastCallByIntegration = {}
  for (const c of calls) {
    if (c.integration_id && !lastCallByIntegration[c.integration_id]) {
      lastCallByIntegration[c.integration_id] = c
    }
  }

  return (
    <div className="stack">
      {chatbotId && <PageHeader title="Integrations" subtitle="Connect actions and external services." />}
      {items.length > 0 && (
        <div className="card">
          <div style={{ display: 'flex', justifyContent: 'space-between' }}>
            <strong>Connected services</strong>
            <span className="badge">{items.length}</span>
          </div>
          <div className="list">
            {items.map((item) => {
              const lastCall = lastCallByIntegration[item.id]
              const testRes = testResults[item.id]
              return (
                <div key={item.id} className="list-item" style={{ flexWrap: 'wrap' }}>
                  <span className="stat-icon">
                    <Plug size={16} />
                  </span>
                  <div className="grow" style={{ minWidth: 200 }}>
                    <strong>{item.name}</strong>
                    <div className="muted small">
                      {types[item.type]?.label || item.type}
                      {item.config?.crm_type ? ` · ${item.config.crm_type}` : ''}
                    </div>
                    {lastCall && lastCall.status === 'failed' && lastCall.error_message && (
                      <div className="small warn" style={{ marginTop: 4 }}>
                        Last delivery failed: {lastCall.error_message}
                      </div>
                    )}
                    {testRes && (
                      <div
                        className={`small ${testRes.ok ? 'ok' : 'warn'}`}
                        style={{ marginTop: 4 }}
                        role="status"
                      >
                        {testRes.ok
                          ? `Test succeeded${testRes.status_code ? ` (HTTP ${testRes.status_code})` : ''} · ${testRes.latency_ms} ms`
                          : `Test failed${testRes.status_code ? ` (HTTP ${testRes.status_code})` : ''}: ${testRes.error_message || 'Unknown error'}${testRes.latency_ms ? ` · ${testRes.latency_ms} ms` : ''}`}
                      </div>
                    )}
                  </div>
                  <label className="checkbox">
                    <input type="checkbox" checked={item.is_enabled} onChange={() => toggle(item)} />
                    Enabled
                  </label>
                  <button
                    type="button"
                    className="btn"
                    disabled={testingId === item.id}
                    onClick={() => sendTest(item)}
                  >
                    <Send size={14} /> {testingId === item.id ? 'Testing…' : 'Send test'}
                  </button>
                  <button
                    type="button"
                    className="btn"
                    onClick={() => setEditing({ type: item.type, integration: item })}
                  >
                    Edit
                  </button>
                  <button type="button" className="icon-button" onClick={() => remove(item)} title="Remove">
                    <Trash2 size={15} />
                  </button>
                </div>
              )
            })}
          </div>
        </div>
      )}

      {editing ? (
        <IntegrationForm
          key={editing.integration?.id || editing.type}
          chatbotId={chatbotId}
          type={editing.type}
          spec={types[editing.type]}
          integration={editing.integration}
          onDone={() => {
            setEditing(null)
            load()
          }}
        />
      ) : (
        <>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
            <strong>Integration catalog</strong>
            <span className="muted small">Available services</span>
          </div>
          {Object.keys(types).length === 0 ? (
            <div className="card">
              <p className="muted">No integration types available.</p>
            </div>
          ) : (
            <div className="grid">
              {Object.entries(types).map(([type, spec]) => (
                <div key={type} className="card integration-card">
                  <span className="stat-icon">
                    <Plug size={17} />
                  </span>
                  <strong>{spec.label}</strong>
                  <p className="muted small">{spec.description}</p>
                  <button type="button" className="btn" onClick={() => setEditing({ type })}>
                    <Plus size={15} />
                    Add integration
                  </button>
                </div>
              ))}
            </div>
          )}
        </>
      )}

      {deadJobs.length > 0 && (
        <div className="card">
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 8 }}>
            <strong>Dead-letter background jobs</strong>
            <span className="badge badge-amber">{deadJobs.length} failed</span>
          </div>
          <div className="list">
            {deadJobs.map((job) => (
              <div key={job.id} className="list-item">
                <div className="grow">
                  <strong>{job.job_type}</strong>
                  <div className="muted small">
                    Retries: {job.retries}/{job.max_retries} · {formatDate(job.updated_at)}
                  </div>
                  {job.error_message && <div className="small warn">{job.error_message}</div>}
                </div>
                <button type="button" className="btn" onClick={() => retryJob(job)}>
                  <RefreshCw size={14} /> Retry
                </button>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  )
}

function initialValues(spec, integration) {
  const values = {}
  for (const f of spec.fields) {
    let v =
      integration?.config?.[f.key] ??
      f.default ??
      (f.type === 'boolean' ? false : f.type === 'multiselect' ? [] : '')
    if (f.type === 'json' && typeof v !== 'string') v = v ? JSON.stringify(v, null, 2) : ''
    values[f.key] = v
  }
  return values
}

function IntegrationForm({ chatbotId, type, spec, integration, onDone }) {
  const [name, setName] = useState(integration?.name || spec?.label || '')
  const [values, setValues] = useState(() => (spec ? initialValues(spec, integration) : {}))
  const [error, setError] = useState('')
  const [testResult, setTestResult] = useState(null)
  const [testing, setTesting] = useState(false)

  if (!spec) return null

  async function submit(e) {
    e.preventDefault()
    const config = {}
    try {
      for (const f of spec.fields) {
        const v = values[f.key]
        if (f.type === 'json') config[f.key] = v && v !== '••••••••' ? JSON.parse(v) : v
        else if (f.type === 'number') config[f.key] = v === '' ? '' : Number(v)
        else config[f.key] = v
      }
    } catch {
      setError('One of the JSON fields is not valid JSON.')
      return
    }
    try {
      if (integration) await integrationApi.update(chatbotId, integration.id, { name, config })
      else await integrationApi.create(chatbotId, { type, name, config })
      onDone()
    } catch (err) {
      setError(errorMessage(err))
    }
  }

  async function runTest() {
    if (!integration) return
    setTesting(true)
    setTestResult(null)
    try {
      setTestResult(await integrationApi.test(chatbotId, integration.id))
    } catch (err) {
      setTestResult({ ok: false, error_message: errorMessage(err) })
    } finally {
      setTesting(false)
    }
  }

  return (
    <form className="card form" onSubmit={submit}>
      <div style={{ display: 'flex', justifyContent: 'space-between' }}>
        <div>
          <h3 style={{ margin: 0 }}>
            {integration ? 'Edit' : 'Add'} {spec.label}
          </h3>
          <p className="muted small">{spec.description}</p>
        </div>
        <span className="badge">{integration ? 'Configured' : 'New'}</span>
      </div>
      <Alert>{error}</Alert>
      {testResult && (
        <div className={`alert ${testResult.ok ? 'alert-info' : ''}`} role="status">
          {testResult.ok
            ? `Test passed${testResult.status_code ? ` (HTTP ${testResult.status_code})` : ''} in ${testResult.latency_ms} ms.${testResult.response_preview ? ` Response: ${testResult.response_preview}` : ''}`
            : `Test failed${testResult.status_code ? ` (HTTP ${testResult.status_code})` : ''}: ${testResult.error_message}`}
        </div>
      )}
      <Field label="Display name">
        <input value={name} onChange={(e) => setName(e.target.value)} />
      </Field>
      {spec.fields.map((f) => (
        <FieldInput
          key={f.key}
          field={f}
          value={values[f.key]}
          onChange={(v) => setValues({ ...values, [f.key]: v })}
        />
      ))}
      <div className="save-bar">
        <button className="btn btn-primary">Save</button>
        {integration && (
          <button type="button" className="btn" disabled={testing} onClick={runTest}>
            <Send size={14} /> {testing ? 'Sending test…' : 'Send test'}
          </button>
        )}
        <button type="button" className="btn" onClick={onDone}>
          Cancel
        </button>
      </div>
    </form>
  )
}

function FieldInput({ field, value, onChange }) {
  if (field.type === 'boolean') {
    return (
      <label className="checkbox">
        <input type="checkbox" checked={!!value} onChange={(e) => onChange(e.target.checked)} />
        {field.label}
      </label>
    )
  }
  if (field.type === 'multiselect') {
    const selected = Array.isArray(value) ? value : []
    const toggleOpt = (opt) => {
      if (selected.includes(opt)) onChange(selected.filter((item) => item !== opt))
      else onChange([...selected, opt])
    }
    return (
      <Field label={field.label}>
        <div style={{ display: 'flex', flexWrap: 'wrap', gap: 10, paddingTop: 4 }}>
          {field.options.map((opt) => (
            <label key={opt} className="checkbox" style={{ minWidth: 210 }}>
              <input type="checkbox" checked={selected.includes(opt)} onChange={() => toggleOpt(opt)} />
              <span>{field.option_labels?.[opt] || opt}</span>
            </label>
          ))}
        </div>
      </Field>
    )
  }
  let input
  if (field.type === 'select') {
    input = (
      <select value={value} onChange={(e) => onChange(e.target.value)}>
        {field.options.map((o) => (
          <option key={o}>{o}</option>
        ))}
      </select>
    )
  } else if (field.type === 'textarea' || field.type === 'json') {
    input = (
      <textarea
        rows={field.type === 'json' ? 5 : 3}
        className={field.type === 'json' ? 'mono' : ''}
        required={field.required}
        value={value}
        onChange={(e) => onChange(e.target.value)}
      />
    )
  } else {
    input = (
      <input
        type={field.type === 'password' ? 'password' : field.type === 'number' ? 'number' : 'text'}
        required={field.required}
        value={value}
        onChange={(e) => onChange(e.target.value)}
      />
    )
  }
  return <Field label={field.label + (field.required ? ' *' : '')}>{input}</Field>
}
