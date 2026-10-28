import { FileText, Link as LinkIcon, Trash2, Upload } from 'lucide-react'
import { useCallback, useEffect, useState } from 'react'
import { Alert, Empty, Field } from '../../components/ui'
import { formatDate } from '../../utils/format'
import { errorMessage, knowledgeApi } from '../../services/api'

const MODES = [
  { id: 'url', label: 'Web page', icon: LinkIcon },
  { id: 'text', label: 'Text', icon: FileText },
  { id: 'file', label: 'File', icon: Upload },
]

export default function KnowledgeBase({ chatbotId }) {
  const [docs, setDocs] = useState([])
  const [mode, setMode] = useState('url')
  const [form, setForm] = useState({ title: '', content: '', url: '', file: null })
  const [status, setStatus] = useState({})

  const load = useCallback(() => knowledgeApi.list(chatbotId).then(setDocs), [chatbotId])
  useEffect(() => {
    load()
  }, [load])

  async function submit(e) {
    e.preventDefault()
    setStatus({ busy: true })
    try {
      if (mode === 'url') await knowledgeApi.addUrl(chatbotId, { url: form.url, title: form.title || undefined })
      if (mode === 'text') await knowledgeApi.addText(chatbotId, { title: form.title, content: form.content })
      if (mode === 'file') await knowledgeApi.addFile(chatbotId, form.file)
      setForm({ title: '', content: '', url: '', file: null })
      e.target.reset()
      setStatus({ ok: 'Added' })
      load()
    } catch (err) {
      setStatus({ error: errorMessage(err) })
    }
  }

  async function remove(doc) {
    if (!window.confirm(`Remove "${doc.title}"?`)) return
    await knowledgeApi.remove(chatbotId, doc.id)
    load()
  }

  return (
    <div className="stack">
      <form className="card form" onSubmit={submit}>
        <h3>Teach your chatbot</h3>
        <p className="muted">The bot answers from this content. Add your FAQ, pricing, policies or key website pages.</p>
        <div className="segmented">
          {MODES.map(({ id, label, icon: Icon }) => (
            <button key={id} type="button" className={mode === id ? 'active' : ''} onClick={() => setMode(id)}>
              <Icon size={15} /> {label}
            </button>
          ))}
        </div>
        <Alert>{status.error}</Alert>
        {mode === 'url' && (
          <Field label="Page URL" hint="The page's text is downloaded once; re-add it when the page changes.">
            <input type="url" required placeholder="https://example.com/faq" value={form.url} onChange={(e) => setForm({ ...form, url: e.target.value })} />
          </Field>
        )}
        {mode !== 'file' && (
          <Field label={mode === 'url' ? 'Title (optional)' : 'Title'}>
            <input required={mode === 'text'} value={form.title} onChange={(e) => setForm({ ...form, title: e.target.value })} />
          </Field>
        )}
        {mode === 'text' && (
          <Field label="Content">
            <textarea required rows={8} value={form.content} onChange={(e) => setForm({ ...form, content: e.target.value })} />
          </Field>
        )}
        {mode === 'file' && (
          <Field label="File" hint=".txt, .md, .csv, .json or .html, up to 5 MB">
            <input type="file" required accept=".txt,.md,.markdown,.csv,.json,.html,.htm" onChange={(e) => setForm({ ...form, file: e.target.files[0] })} />
          </Field>
        )}
        <div className="save-bar">
          <button className="btn btn-primary" disabled={status.busy}>
            {status.busy ? 'Adding…' : 'Add to knowledge base'}
          </button>
          {status.ok && <span className="ok">{status.ok}</span>}
        </div>
      </form>

      {docs.length === 0 ? (
        <Empty>No knowledge yet.</Empty>
      ) : (
        <div className="card table-wrap">
          <table>
            <thead>
              <tr>
                <th>Title</th>
                <th>Source</th>
                <th>Size</th>
                <th>Added</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {docs.map((doc) => (
                <tr key={doc.id}>
                  <td>{doc.title}</td>
                  <td className="muted">
                    {doc.source_type}
                    {doc.source && doc.source_type === 'url' ? ` · ${doc.source}` : ''}
                  </td>
                  <td className="muted">
                    {doc.characters.toLocaleString()} chars · {doc.chunk_count} chunks
                  </td>
                  <td className="muted">{formatDate(doc.created_at)}</td>
                  <td>
                    <button type="button" className="btn-icon" onClick={() => remove(doc)} title="Remove">
                      <Trash2 size={16} />
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  )
}
