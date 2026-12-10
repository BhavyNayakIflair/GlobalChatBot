import axios from 'axios'

export const API_URL = (
  import.meta.env.VITE_API_URL || (import.meta.env.DEV ? 'http://localhost:8000' : '')
).replace(/\/$/, '')
const LEGACY_TOKEN_KEY = 'gcb_admin_token'

export const tokenStore = {
  get: () => null,
  set: () => localStorage.removeItem(LEGACY_TOKEN_KEY),
  clear: () => localStorage.removeItem(LEGACY_TOKEN_KEY),
}

function getCookie(name) {
  const prefix = `${name}=`
  const parts = document.cookie ? document.cookie.split('; ') : []
  for (const part of parts) {
    if (part.startsWith(prefix)) return decodeURIComponent(part.slice(prefix.length))
  }
  return ''
}

const api = axios.create({
  baseURL: `${API_URL}/api`,
  withCredentials: true,
})

api.interceptors.request.use((config) => {
  const method = (config.method || 'get').toLowerCase()
  if (['post', 'put', 'patch', 'delete'].includes(method)) {
    const csrf = getCookie('gcb_csrf_token')
    if (csrf) config.headers['X-CSRF-Token'] = csrf
  }
  return config
})

let refreshPromise = null

api.interceptors.response.use(
  (res) => res,
  async (error) => {
    const original = error.config
    const status = error.response?.status
    const url = original?.url || ''
    const isAuthEndpoint =
      url.includes('/auth/login') ||
      url.includes('/auth/refresh') ||
      url.includes('/auth/register') ||
      url.includes('/auth/accept-invite')

    if (status === 401 && original && !original._retry && !isAuthEndpoint) {
      original._retry = true
      try {
        if (!refreshPromise) {
          refreshPromise = api.post('/auth/refresh').finally(() => {
            refreshPromise = null
          })
        }
        await refreshPromise
        return api(original)
      } catch {
        tokenStore.clear()
        if (!url.includes('/auth/me') && window.location.pathname !== '/login') {
          window.location.assign('/login')
        }
      }
    }
    return Promise.reject(error)
  },
)

export function errorMessage(error) {
  const detail = error?.response?.data?.detail
  if (Array.isArray(detail)) return detail.map((d) => d.msg).join(', ')
  return detail || error?.message || 'Something went wrong'
}

const data = (promise) => promise.then((res) => res.data)

export const authApi = {
  config: () => data(api.get('/auth/config')),
  login: (body) => data(api.post('/auth/login', body)),
  register: (body) => data(api.post('/auth/register', body)),
  refresh: () => data(api.post('/auth/refresh')),
  logout: () => data(api.post('/auth/logout')),
  me: () => data(api.get('/auth/me')),
  forgotPassword: (body) => data(api.post('/auth/forgot-password', body)),
  resetPassword: (body) => data(api.post('/auth/reset-password', body)),
  changePassword: (body) => data(api.post('/auth/change-password', body)),
  verifyEmail: (body) => data(api.post('/auth/verify-email', body)),
  acceptInvite: (body) => data(api.post('/auth/accept-invite', body)),
}

export const teamApi = {
  users: (params) => data(api.get('/team/users', { params })),
  updateUser: (id, body) => data(api.patch(`/team/users/${id}`, body)),
  invites: () => data(api.get('/team/invites')),
  createInvite: (body) => data(api.post('/team/invites', body)),
  revokeInvite: (id) => data(api.delete(`/team/invites/${id}`)),
}

export const auditApi = {
  list: (params) => data(api.get('/audit-logs', { params })),
}

export const chatbotApi = {
  list: () => data(api.get('/chatbots')),
  options: () => data(api.get('/chatbots/options')),
  get: (id) => data(api.get(`/chatbots/${id}`)),
  create: (body) => data(api.post('/chatbots', body)),
  update: (id, body) => data(api.patch(`/chatbots/${id}`, body)),
  remove: (id) => data(api.delete(`/chatbots/${id}`)),
  rotateKey: (id) => data(api.post(`/chatbots/${id}/rotate-key`)),
  embed: (id) => data(api.get(`/chatbots/${id}/embed`)),
}

export const knowledgeApi = {
  list: (botId) => data(api.get(`/chatbots/${botId}/knowledge`)),
  get: (botId, docId) => data(api.get(`/chatbots/${botId}/knowledge/${docId}`)),
  addText: (botId, body) => data(api.post(`/chatbots/${botId}/knowledge/text`, body)),
  addUrl: (botId, body) => data(api.post(`/chatbots/${botId}/knowledge/url`, body)),
  addFile: (botId, file) => {
    const form = new FormData()
    form.append('file', file)
    return data(api.post(`/chatbots/${botId}/knowledge/file`, form))
  },
  enqueueText: (botId, body) => data(api.post(`/chatbots/${botId}/jobs/text`, body)),
  enqueueUrl: (botId, body) => data(api.post(`/chatbots/${botId}/jobs/crawl`, body)),
  enqueueUpload: (botId, file, title = '') => {
    const form = new FormData()
    form.append('file', file)
    if (title) form.append('title', title)
    return data(api.post(`/chatbots/${botId}/jobs/upload`, form))
  },
  resync: (botId, docId) => data(api.post(`/chatbots/${botId}/knowledge/${docId}/resync`)),
  updateSchedule: (botId, docId, sync_interval_hours) =>
    data(api.patch(`/chatbots/${botId}/knowledge/${docId}/schedule`, { sync_interval_hours })),
  remove: (botId, docId) => data(api.delete(`/chatbots/${botId}/knowledge/${docId}`)),
}

export const integrationApi = {
  types: () => data(api.get('/integrations/types')),
  list: (botId) => data(api.get(`/chatbots/${botId}/integrations`)),
  create: (botId, body) => data(api.post(`/chatbots/${botId}/integrations`, body)),
  update: (botId, id, body) => data(api.patch(`/chatbots/${botId}/integrations/${id}`, body)),
  remove: (botId, id) => data(api.delete(`/chatbots/${botId}/integrations/${id}`)),
  test: (botId, id) => data(api.post(`/chatbots/${botId}/integrations/${id}/test`)),
}

export const jobsApi = {
  list: (botId, params) => data(api.get(`/chatbots/${botId}/jobs`, { params })),
  get: (jobId) => data(api.get(`/jobs/${jobId}`)),
  retry: (jobId) => data(api.post(`/jobs/${jobId}/retry`)),
  workerHealth: () => data(api.get('/jobs/worker/health')),
}

export const conversationApi = {
  list: (params) => data(api.get('/conversations', { params })),
  get: (id) => data(api.get(`/conversations/${id}`)),
  update: (id, body) => data(api.patch(`/conversations/${id}`, body)),
  reply: (id, body) => data(api.post(`/conversations/${id}/reply`, body)),
  exportConversations: (params) => data(api.get('/conversations/export', { params, responseType: 'blob' })),
  leads: (params) => data(api.get('/leads', { params })),
  exportLeads: (params) => data(api.get('/leads/export', { params, responseType: 'blob' })),
  stats: () => data(api.get('/dashboard/stats')),
  analytics: (days, chatbotId) =>
    data(api.get('/dashboard/analytics', { params: { days, chatbot_id: chatbotId || undefined } })),
  integrationCalls: (params) => data(api.get('/integration-calls', { params })),
  feedback: (botId, params) => data(api.get(`/chatbots/${botId}/feedback`, { params })),
  unanswered: (botId, params) => data(api.get(`/chatbots/${botId}/unanswered`, { params })),
  resolveUnanswered: (id, resolved = true) => data(api.patch(`/unanswered/${id}`, { resolved })),
}

export const gdprApi = {
  exportData: () => data(api.get('/gdpr/export')),
  deleteVisitor: (visitorId) => data(api.delete(`/gdpr/visitors/${encodeURIComponent(visitorId)}`)),
  getRetention: () => data(api.get('/gdpr/retention')),
  updateRetention: (retention_days) => data(api.patch('/gdpr/retention', { retention_days })),
  purge: () => data(api.post('/gdpr/purge')),
  deleteTenant: () => data(api.delete('/gdpr/tenant', { params: { confirm: 'DELETE' } })),
}

export const billingApi = {
  status: () => data(api.get('/billing/status')),
  checkout: (plan) => data(api.post('/billing/checkout', { plan })),
  portal: () => data(api.post('/billing/portal')),
}

export default api
