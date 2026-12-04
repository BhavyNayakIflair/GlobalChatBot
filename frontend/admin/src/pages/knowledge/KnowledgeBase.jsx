import { FileText, Link as LinkIcon, RefreshCw, Trash2, Upload } from 'lucide-react'
import { useCallback, useEffect, useState } from 'react'
import { Alert, Empty, Field } from '../../components/ui/index.jsx'
import { errorMessage, jobsApi, knowledgeApi } from '../../services/api'
import { formatDate } from '../../utils/format'

const MODES = [
  { id: 'text', label: 'Text', icon: FileText },
  { id: 'file', label: 'File', icon: Upload },
  { id: 'url', label: 'Web page', icon: LinkIcon },
]

export default function KnowledgeBase({ chatbotId }) {
  const [docs, setDocs] = useState([])
  const [jobs, setJobs] = useState([])
  const [mode, setMode] = useState('text')
  const [form, setForm] = useState({
    title: '',
    content: '',
    url: '',
    file: null,
    crawl_site: false,
    max_pages: 10,
    sync_interval_hours: '',
  })
  const [status, setStatus] = useState({})

  const load = useCallback(() => {
    knowledgeApi.list(chatbotId).then(setDocs).catch(() => setDocs([]))
    jobsApi.list(chatbotId, { limit: 10 }).then(setJobs).catch(() => setJobs([]))
  }, [chatbotId])

  useEffect(() => {
    load()
  }, [load])

  const activeJobs = jobs.filter(
    (j) =>
      ['queued', 'running'].includes(j.status) &&
      ['url_crawl', 'file_ingestion', 'reindex_embeddings'].includes(j.job_type),
  )

  useEffect(() => {
    if (activeJobs.length === 0) return undefined
    const id = window.setInterval(load, 1500)
    return () => window.clearInterval(id)
  }, [activeJobs.length, load])

  async function submit(e) {
    e.preventDefault()
    setStatus({ busy: true })
    try {
      if (mode === 'url') {
        await knowledgeApi.enqueueUrl(chatbotId, {
          url: form.url,
          title: form.title || undefined,
          crawl_site: form.crawl_site,
          max_pages: Number(form.max_pages) || 10,
          sync_interval_hours: form.sync_interval_hours ? Number(form.sync_interval_hours) : null,
        })
      } else if (mode === 'text') {
        await knowledgeApi.enqueueText(chatbotId, { title: form.title, content: form.content })
      } else if (mode === 'file') {
        await knowledgeApi.enqueueUpload(chatbotId, form.file, form.title)
      }
      setForm({
        title: '',
        content: '',
        url: '',
        file: null,
        crawl_site: false,
        max_pages: 10,
        sync_interval_hours: '',
      })
      setStatus({ ok: 'Queued for background ingestion' })
      load()
    } catch (err) {
      setStatus({ error: errorMessage(err) })
    }
  }

  async function resync(doc) {
    await knowledgeApi.resync(chatbotId, doc.id)
    setStatus({ ok: `Re-sync queued for "${doc.title}"` })
    load()
  }

  async function remove(doc) {
    if (!window.confirm(`Remove "${doc.title}"?`)) return
    await knowledgeApi.remove(chatbotId, doc.id)
    load()
  }

  const recentIngestionJobs = jobs
    .filter((j) => ['url_crawl', 'file_ingestion', 'reindex_embeddings'].includes(j.job_type))
    .slice(0, 5)

  return (
    <div className="stack">
      <form className="card form" onSubmit={submit}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', gap: 12 }}>
          <div>
            <h3 style={{ margin: 0 }}>Knowledge library</h3>
            <p className="muted small" style={{ margin: '5px 0 0' }}>
              Give your chatbot trusted source material (PDF, DOCX, text, or crawled websites).
            </p>
          </div>
          <div className="segmented">
            {MODES.map(({ id, label, icon: Icon }) => (
              <button type="button" key={id} className={mode === id ? 'active' : ''} onClick={() => setMode(id)}>
                <Icon size={15} />
                {label}
              </button>
            ))}
          </div>
        </div>
        <Alert>{status.error}</Alert>
        {mode === 'text' && (
          <>
            <Field label="Title">
              <input required value={form.title} onChange={(e) => setForm({ ...form, title: e.target.value })} />
            </Field>
            <Field label="Content">
              <textarea
                required
                rows={7}
                value={form.content}
                onChange={(e) => setForm({ ...form, content: e.target.value })}
              />
            </Field>
          </>
        )}
        {mode === 'url' && (
          <>
            <Field label="Page or website URL">
              <input
                type="url"
                required
                placeholder="https://example.com/docs"
                value={form.url}
                onChange={(e) => setForm({ ...form, url: e.target.value })}
              />
            </Field>
            <div className="row">
              <Field label="Title (optional)">
                <input value={form.title} onChange={(e) => setForm({ ...form, title: e.target.value })} />
              </Field>
              <Field label="Auto re-sync">
                <select
                  value={form.sync_interval_hours}
                  onChange={(e) => setForm({ ...form, sync_interval_hours: e.target.value })}
                >
                  <option value="">Manual only</option>
                  <option value="24">Every 24 hours</option>
                  <option value="168">Weekly</option>
                </select>
              </Field>
            </div>
            <div className="row" style={{ alignItems: 'center' }}>
              <label className="checkbox">
                <input
                  type="checkbox"
                  checked={form.crawl_site}
                  onChange={(e) => setForm({ ...form, crawl_site: e.target.checked })}
                />
                Crawl linked pages &amp; sitemap (same domain, respects robots.txt)
              </label>
              {form.crawl_site && (
                <Field label="Max pages">
                  <input
                    type="number"
                    min="1"
                    max="50"
                    value={form.max_pages}
                    onChange={(e) => setForm({ ...form, max_pages: e.target.value })}
                  />
                </Field>
              )}
            </div>
          </>
        )}
        {mode === 'file' && (
          <div
            style={{
              minHeight: 150,
              border: '1px dashed var(--border-strong)',
              borderRadius: 14,
              display: 'grid',
              placeItems: 'center',
              textAlign: 'center',
              padding: 18,
              background: 'var(--surface)',
            }}
          >
            <div>
              <Upload size={24} className="muted" />
              <div style={{ margin: '8px 0 12px' }}>
                <strong>{form.file?.name || 'Drop a file or choose from your device'}</strong>
                <div className="muted small">PDF, DOCX, TXT, MD, CSV, JSON or HTML · up to 10 MB</div>
              </div>
              <input
                type="file"
                required
                accept=".pdf,.docx,.txt,.md,.markdown,.csv,.json,.html,.htm"
                onChange={(e) => setForm({ ...form, file: e.target.files[0] })}
              />
            </div>
          </div>
        )}
        <div className="save-bar">
          <button className="btn btn-primary" disabled={status.busy || (mode === 'file' && !form.file)}>
            {status.busy ? 'Queueing…' : 'Add to knowledge'}
          </button>
          {status.ok && <span className="ok">{status.ok}</span>}
        </div>
      </form>

      {recentIngestionJobs.length > 0 && (
        <div className="card">
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 8 }}>
            <strong>Ingestion jobs</strong>
            <button type="button" className="btn" onClick={load}>
              <RefreshCw size={14} /> Refresh
            </button>
          </div>
          <div className="list">
            {recentIngestionJobs.map((job) => (
              <div key={job.id} className="list-item" style={{ gap: 12 }}>
                <div className="grow">
                  <strong>{job.payload?.title || job.payload?.url || job.payload?.filename || job.job_type}</strong>
                  <div className="muted small">
                    {job.job_type} · {job.progress}%{job.result?.pages_crawled ? ` · ${job.result.pages_crawled} pages` : ''}
                  </div>
                  {job.error_message && <div className="small warn">{job.error_message}</div>}
                  <div
                    style={{
                      marginTop: 6,
                      height: 5,
                      borderRadius: 99,
                      background: 'var(--surface-3)',
                      overflow: 'hidden',
                    }}
                  >
                    <div
                      style={{
                        width: `${job.progress || 0}%`,
                        height: '100%',
                        background: job.status === 'failed' || job.status === 'dead_letter' ? 'var(--warning)' : 'var(--primary)',
                        transition: 'width 200ms ease',
                      }}
                    />
                  </div>
                </div>
                <span
                  className={`badge ${job.status === 'completed' ? 'badge-green' : job.status === 'failed' || job.status === 'dead_letter' ? 'badge-amber' : ''}`}
                >
                  {job.status}
                </span>
              </div>
            ))}
          </div>
        </div>
      )}

      {docs.length === 0 ? (
        <Empty title="No knowledge yet">Add text, a file, or a webpage to ground answers.</Empty>
      ) : (
        <div className="card table-wrap">
          <table>
            <thead>
              <tr>
                <th>Document</th>
                <th>Source</th>
                <th>Size</th>
                <th>Added</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {docs.map((doc) => (
                <tr key={doc.id}>
                  <td>
                    <div style={{ display: 'flex', alignItems: 'center', gap: 9 }}>
                      <span className="stat-icon" style={{ width: 34, height: 34 }}>
                        <FileText size={15} />
                      </span>
                      <div>
                        <strong>{doc.title}</strong>
                        {doc.sync_interval_hours && (
                          <div className="muted small">Auto-sync every {doc.sync_interval_hours}h</div>
                        )}
                      </div>
                    </div>
                  </td>
                  <td>
                    <span className="badge">{doc.source_type}</span>
                    {doc.source_type === 'url' && doc.source && (
                      <div className="muted small truncate" style={{ maxWidth: 220 }}>
                        {doc.source}
                      </div>
                    )}
                  </td>
                  <td className="muted small">
                    {doc.characters?.toLocaleString()} chars · {doc.chunk_count} chunks
                  </td>
                  <td className="muted small">{formatDate(doc.created_at)}</td>
                  <td style={{ textAlign: 'right', whiteSpace: 'nowrap' }}>
                    {doc.source_type === 'url' && (
                      <button
                        type="button"
                        className="icon-button"
                        style={{ marginRight: 6 }}
                        onClick={() => resync(doc)}
                        title="Re-sync now"
                      >
                        <RefreshCw size={14} />
                      </button>
                    )}
                    <button type="button" className="icon-button" onClick={() => remove(doc)} title="Remove">
                      <Trash2 size={15} />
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
