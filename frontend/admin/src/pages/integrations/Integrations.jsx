import { Plug, Plus, Trash2 } from 'lucide-react'
import { useCallback, useEffect, useState } from 'react'
import { Alert, Empty, Field } from '../../components/ui'
import { errorMessage, integrationApi } from '../../services/api'

/** Forms are generated from the field definitions the backend publishes in /integrations/types. */
export default function Integrations({ chatbotId }) {
  const [types, setTypes] = useState({})
  const [items, setItems] = useState([])
  const [editing, setEditing] = useState(null) // {type, integration?}

  const load = useCallback(() => integrationApi.list(chatbotId).then(setItems), [chatbotId])
  useEffect(() => {
    integrationApi.types().then(setTypes)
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

  return (
    <div className="stack">
      <div className="card">
        <h3>Connected</h3>
        {items.length === 0 ? (
          <Empty>No integrations yet. Add one below.</Empty>
        ) : (
          <div className="list">
            {items.map((item) => (
              <div key={item.id} className="list-item">
                <Plug size={18} className="muted" />
                <div className="grow">
                  <strong>{item.name}</strong>
                  <div className="muted small">{types[item.type]?.label || item.type}</div>
                </div>
                <label className="checkbox">
                  <input type="checkbox" checked={item.is_enabled} onChange={() => toggle(item)} /> Enabled
                </label>
                <button type="button" className="btn" onClick={() => setEditing({ type: item.type, integration: item })}>
                  Edit
                </button>
                <button type="button" className="btn-icon" onClick={() => remove(item)} title="Remove">
                  <Trash2 size={16} />
                </button>
              </div>
            ))}
          </div>
        )}
      </div>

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
        <div className="grid">
          {Object.entries(types).map(([type, spec]) => (
            <div key={type} className="card integration-card">
              <strong>{spec.label}</strong>
              <p className="muted small">{spec.description}</p>
              <button type="button" className="btn" onClick={() => setEditing({ type })}>
                <Plus size={16} /> Add
              </button>
            </div>
          ))}
        </div>
      )}
    </div>
  )
}

function initialValues(spec, integration) {
  const values = {}
  for (const f of spec.fields) {
    let v = integration?.config?.[f.key] ?? f.default ?? (f.type === 'boolean' ? false : '')
    if (f.type === 'json' && typeof v !== 'string') v = v ? JSON.stringify(v, null, 2) : ''
    values[f.key] = v
  }
  return values
}

function IntegrationForm({ chatbotId, type, spec, integration, onDone }) {
  const [name, setName] = useState(integration?.name || spec?.label || '')
  const [values, setValues] = useState(() => (spec ? initialValues(spec, integration) : {}))
  const [error, setError] = useState('')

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

  return (
    <form className="card form" onSubmit={submit}>
      <h3>
        {integration ? 'Edit' : 'Add'} {spec.label}
      </h3>
      <p className="muted">{spec.description}</p>
      <Alert>{error}</Alert>
      <Field label="Display name">
        <input value={name} onChange={(e) => setName(e.target.value)} />
      </Field>
      {spec.fields.map((f) => (
        <FieldInput key={f.key} field={f} value={values[f.key]} onChange={(v) => setValues({ ...values, [f.key]: v })} />
      ))}
      <div className="save-bar">
        <button className="btn btn-primary">Save</button>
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
        <input type="checkbox" checked={!!value} onChange={(e) => onChange(e.target.checked)} /> {field.label}
      </label>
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
