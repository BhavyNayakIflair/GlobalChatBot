import axios from 'axios'

export const API_URL = (
  import.meta.env.VITE_API_URL || (import.meta.env.DEV ? 'http://localhost:8000' : '')
).replace(/\/$/, '')
const TOKEN_KEY = 'gcb_admin_token'

export const tokenStore = {
  get: () => localStorage.getItem(TOKEN_KEY),
  set: (token) => localStorage.setItem(TOKEN_KEY, token),
  clear: () => localStorage.removeItem(TOKEN_KEY),
}

const api = axios.create({ baseURL: `${API_URL}/api` })

api.interceptors.request.use((config) => {
  const token = tokenStore.get()
  if (token) config.headers.Authorization = `Bearer ${token}`
  return config
})

api.interceptors.response.use(
  (res) => res,
  (error) => {
    if (error.response?.status === 401 && tokenStore.get()) {
      tokenStore.clear()
      window.location.assign('/login')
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
  login: (body) => data(api.post('/auth/login', body)),
  register: (body) => data(api.post('/auth/register', body)),
  me: () => data(api.get('/auth/me')),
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
  leads: (params) => data(api.get('/leads', { params })),
  exportLeads: (params) => data(api.get('/leads/export', { params, responseType: 'blob' })),
  stats: () => data(api.get('/dashboard/stats')),
  analytics: (days) => data(api.get('/dashboard/analytics', { params: { days } })),
  integrationCalls: (params) => data(api.get('/integration-calls', { params })),
}

export default api
