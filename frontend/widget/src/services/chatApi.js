export function createChatApi({ apiUrl, botKey }) {
  const base = `${apiUrl}/api/public/chatbots/${encodeURIComponent(botKey)}`

  async function request(path, options) {
    const res = await fetch(base + path, options)
    if (!res.ok) {
      const body = await res.json().catch(() => ({}))
      const error = new Error(body.detail || `Request failed (${res.status})`)
      error.status = res.status
      throw error
    }
    return res
  }

  return {
    async getConfig() {
      return (await request('/config')).json()
    },

    async getHistory(conversationId, visitorId) {
      const qs = new URLSearchParams({ visitor_id: visitorId })
      return (await request(`/conversations/${conversationId}?${qs}`)).json()
    },

    /** POST a message and call onEvent for each Server-Sent Event ({type: start|delta|tool|done}). */
    async streamChat(payload, onEvent, signal) {
      const res = await request('/chat/stream', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
        signal,
      })
      const reader = res.body.getReader()
      const decoder = new TextDecoder()
      let buffer = ''
      for (;;) {
        const { value, done } = await reader.read()
        if (done) break
        buffer += decoder.decode(value, { stream: true })
        let index
        while ((index = buffer.indexOf('\n\n')) >= 0) {
          const raw = buffer.slice(0, index)
          buffer = buffer.slice(index + 2)
          const line = raw.split('\n').find((l) => l.startsWith('data: '))
          if (line) onEvent(JSON.parse(line.slice(6)))
        }
      }
    },
  }
}
