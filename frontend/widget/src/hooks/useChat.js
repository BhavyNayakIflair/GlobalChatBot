import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { createChatApi } from '../services/chatApi'
import { getVisitorId, store } from '../utils/config'

let nextId = 0
const localId = () => `local-${++nextId}`

const FRIENDLY_LIMIT_MESSAGES = {
  en: {
    quota_exceeded: "We've reached our chat capacity for now. Please try again later or leave your contact details.",
    rate_limited: "You're sending messages a bit too quickly. Please wait a moment and try again.",
  },
  es: {
    quota_exceeded: 'Hemos alcanzado el límite de mensajes por ahora. Inténtalo de nuevo más tarde.',
    rate_limited: 'Estás enviando mensajes demasiado rápido. Espera un momento e inténtalo de nuevo.',
  },
  fr: {
    quota_exceeded: 'Nous avons atteint la limite de messages pour le moment. Veuillez réessayer plus tard.',
    rate_limited: 'Vous envoyez des messages trop rapidement. Veuillez patienter un instant.',
  },
  de: {
    quota_exceeded: 'Das Nachrichtenlimit ist derzeit erreicht. Bitte versuchen Sie es später erneut.',
    rate_limited: 'Sie senden Nachrichten zu schnell. Bitte warten Sie einen Moment.',
  },
}

function politeLimitMessage(error) {
  const lang = (navigator.language || 'en').slice(0, 2).toLowerCase()
  const dict = FRIENDLY_LIMIT_MESSAGES[lang] || FRIENDLY_LIMIT_MESSAGES.en
  const code = error.code || 'rate_limited'
  return dict[code] || error.message || FRIENDLY_LIMIT_MESSAGES.en.rate_limited
}

export function useChat({ apiUrl, botKey }) {
  const api = useMemo(() => createChatApi({ apiUrl, botKey }), [apiUrl, botKey])
  const conversationKey = `gcb_conversation_${botKey}`
  const visitorId = useMemo(() => getVisitorId(), [])

  const [config, setConfig] = useState(null)
  const [error, setError] = useState(null)
  const [messages, setMessages] = useState([])
  const [isSending, setIsSending] = useState(false)
  const [activity, setActivity] = useState(null)
  const conversationId = useRef(store.get(conversationKey))
  const abortRef = useRef(null)

  useEffect(() => {
    api
      .getConfig()
      .then(setConfig)
      .catch((e) => setError(e.status === 403 ? 'This website is not allowed to use this chatbot.' : 'Chat is unavailable right now.'))

    if (conversationId.current) {
      api
        .getHistory(conversationId.current, visitorId)
        .then((rows) =>
          setMessages(
            rows.map((m) => ({
              id: m.id,
              role: m.role,
              content: m.content,
              feedback_rating: m.feedback_rating || null,
            })),
          ),
        )
        .catch(() => {
          conversationId.current = null
          store.remove(conversationKey)
        })
    }
  }, [api, conversationKey, visitorId])

  const sendMessage = useCallback(
    async (text) => {
      const message = text.trim()
      if (!message || isSending) return
      const assistantId = localId()
      setMessages((prev) => [
        ...prev,
        { id: localId(), role: 'user', content: message },
        { id: assistantId, role: 'assistant', content: '', pending: true },
      ])
      setIsSending(true)

      const update = (fn) => setMessages((prev) => prev.map((m) => (m.id === assistantId ? fn(m) : m)))
      abortRef.current = new AbortController()
      try {
        await api.streamChat(
          {
            message,
            visitor_id: visitorId,
            conversation_id: conversationId.current,
            page_url: window.location.href,
            metadata: { referrer: document.referrer, language: navigator.language },
          },
          (event) => {
            if (event.type === 'start') {
              conversationId.current = event.conversation_id
              store.set(conversationKey, event.conversation_id)
            } else if (event.type === 'delta') {
              setActivity(null)
              update((m) => ({ ...m, content: m.content + event.text }))
            } else if (event.type === 'tool') {
              setActivity(TOOL_LABELS[event.name] || 'Working on it…')
            } else if (event.type === 'done') {
              update((m) => ({ ...m, id: event.message_id, pending: false }))
            }
          },
          abortRef.current.signal,
        )
      } catch (e) {
        const isLimit = e.status === 429
        const content = isLimit ? politeLimitMessage(e) : e.message || 'Sorry, something went wrong. Please try again.'
        update((m) => ({ ...m, content, pending: false, error: !isLimit }))
      } finally {
        update((m) => ({ ...m, pending: false }))
        setIsSending(false)
        setActivity(null)
      }
    },
    [api, conversationKey, isSending, visitorId],
  )

  const sendFeedback = useCallback(
    async (messageId, rating) => {
      if (!messageId || String(messageId).startsWith('local-')) return
      setMessages((prev) =>
        prev.map((m) => (m.id === messageId ? { ...m, feedback_rating: rating } : m)),
      )
      try {
        await api.submitFeedback(messageId, visitorId, rating)
      } catch {
        // fail quietly in widget UI
      }
    },
    [api, visitorId],
  )

  const resetConversation = useCallback(() => {
    abortRef.current?.abort()
    conversationId.current = null
    store.remove(conversationKey)
    setMessages([])
  }, [conversationKey])

  return { config, error, messages, isSending, activity, sendMessage, sendFeedback, resetConversation }
}

const TOOL_LABELS = {
  capture_lead: 'Saving your details…',
  book_appointment: 'Finding a booking slot…',
  handoff_to_human: 'Contacting the team…',
}
