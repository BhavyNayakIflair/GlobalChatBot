/** Read options from the embedding <script> tag: data-bot-key, data-api-url, data-open, data-position. */
export function readScriptConfig() {
  const script =
    document.currentScript || document.querySelector('script[data-bot-key]')
  if (!script) return null
  const ds = script.dataset
  let apiUrl = ds.apiUrl
  if (!apiUrl) {
    try {
      apiUrl = new URL(script.src).origin
    } catch {
      apiUrl = window.location.origin
    }
  }
  return {
    botKey: ds.botKey,
    apiUrl: apiUrl.replace(/\/$/, ''),
    openOnLoad: ds.open === 'true',
    position: ds.position,
    locale: ds.locale || '',
  }
}

function storage() {
  try {
    const s = window.localStorage
    s.setItem('__gcb', '1')
    s.removeItem('__gcb')
    return s
  } catch {
    return null
  }
}

const memory = {}
export const store = {
  get(key) {
    const s = storage()
    return s ? s.getItem(key) : memory[key] ?? null
  },
  set(key, value) {
    const s = storage()
    if (s) s.setItem(key, value)
    else memory[key] = value
  },
  remove(key) {
    const s = storage()
    if (s) s.removeItem(key)
    else delete memory[key]
  },
}

export function getVisitorId() {
  let id = store.get('gcb_visitor_id')
  if (!id) {
    id =
      (window.crypto?.randomUUID?.() ?? `v-${Date.now()}-${Math.random().toString(36).slice(2)}`)
    store.set('gcb_visitor_id', id)
  }
  return id
}
