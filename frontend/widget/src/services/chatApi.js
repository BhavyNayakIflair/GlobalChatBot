let turnstileScriptPromise

function loadTurnstile() {
  if (window.turnstile) return Promise.resolve(window.turnstile)
  if (!turnstileScriptPromise) {
    turnstileScriptPromise = new Promise((resolve, reject) => {
      const script = document.createElement('script')
      script.src = 'https://challenges.cloudflare.com/turnstile/v0/api.js?render=explicit'
      script.async = true
      script.defer = true
      script.onload = () => resolve(window.turnstile)
      script.onerror = () => {
        turnstileScriptPromise = null
        reject(new Error('Could not load the security check.'))
      }
      document.head.appendChild(script)
    })
  }
  return turnstileScriptPromise
}

async function getTurnstileToken(siteKey) {
  if (!siteKey) return null
  const turnstile = await loadTurnstile()
  const container = document.createElement('div')
  container.style.position = 'fixed'
  container.style.zIndex = '2147483647'
  document.body.appendChild(container)
  return new Promise((resolve, reject) => {
    let widgetId
    const cleanup = () => {
      if (widgetId !== undefined) turnstile.remove(widgetId)
      container.remove()
    }
    widgetId = turnstile.render(container, {
      sitekey: siteKey,
      size: 'invisible',
      callback: (token) => {
        cleanup()
        resolve(token)
      },
      'error-callback': () => {
        cleanup()
        reject(new Error('The security check failed. Please try again.'))
      },
      'expired-callback': () => {
        cleanup()
        reject(new Error('The security check expired. Please try again.'))
      },
    })
    turnstile.execute(widgetId)
  })
}

export function createChatApi({ apiUrl, botKey }) {
  const base = `${apiUrl}/api/public/chatbots/${encodeURIComponent(botKey)}`
  let widgetToken = null
  let turnstileSiteKey = null

  async function checkedRequest(path, options) {
    const res = await fetch(base + path, options)
    if (!res.ok) {
      const body = await res.json().catch(() => ({}))
      const error = new Error(body.detail || `Request failed (${res.status})`)
      error.status = res.status
      error.code = body.code || ''
      throw error
    }
    return res
  }

  async function getConfig() {
    const config = await (await checkedRequest('/config')).json()
    widgetToken = config.widget_token
    turnstileSiteKey = config.turnstile_site_key
    return config
  }

  async function requestWidget(path, options = {}) {
    if (!widgetToken) await getConfig()
    const send = () =>
      checkedRequest(path, {
        ...options,
        headers: {
          ...options.headers,
          Authorization: `Bearer ${widgetToken}`,
          'X-Widget-Token': widgetToken,
        },
      })
    try {
      return await send()
    } catch (error) {
      if (error.status !== 401) throw error
      widgetToken = null
      await getConfig()
      return send()
    }
  }

  return {
    getConfig,

    async getHistory(conversationId, visitorId) {
      const qs = new URLSearchParams({ visitor_id: visitorId })
      return (await requestWidget(`/conversations/${conversationId}?${qs}`)).json()
    },

    async pollEvents(conversationId, visitorId, afterId = null, waitSeconds = 0) {
      const qs = new URLSearchParams({ visitor_id: visitorId, wait_seconds: String(waitSeconds) })
      if (afterId) qs.set('after_id', afterId)
      return (await requestWidget(`/conversations/${conversationId}/events?${qs}`)).json()
    },

    async submitFeedback(messageId, visitorId, rating, comment = '') {
      return (
        await requestWidget(`/messages/${encodeURIComponent(messageId)}/feedback`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ visitor_id: visitorId, rating, comment }),
        })
      ).json()
    },

    /** POST a message and call onEvent for each Server-Sent Event ({type: start|delta|tool|done}). */
    async streamChat(payload, onEvent, signal) {
      const captchaToken = await getTurnstileToken(turnstileSiteKey)
      const res = await requestWidget('/chat/stream', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ ...payload, captcha_token: captchaToken }),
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
