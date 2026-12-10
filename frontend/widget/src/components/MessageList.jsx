import { Fragment, useEffect, useRef, useState } from 'react'
import { getWidgetStrings } from '../i18n/strings'
import TypingIndicator from './TypingIndicator'

const LINK_OR_URL_RE = /(\[[^\]]+\]\([^)]+\)|https?:\/\/[^\s)]+[^\s).,!?])/g
const MD_LINK_RE = /^\[([^\]]+)\]\(([^)]+)\)$/
const SCRAMBLE_CHARACTERS = 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789!@#$%&*'
const DELAYED_ANIMATIONS = new Set(['typewriter', 'scramble', 'fade'])

function safeHttpUrl(raw) {
  try {
    const parsed = new URL(String(raw).trim())
    return parsed.protocol === 'http:' || parsed.protocol === 'https:' ? parsed.href : null
  } catch {
    return null
  }
}

export function RichText({ text = '' }) {
  const segments = String(text).split(/(```[\s\S]*?```)/g)
  return segments.map((seg, segIdx) => {
    if (seg.startsWith('```') && seg.endsWith('```') && seg.length >= 6) {
      const inner = seg.slice(3, -3).replace(/^[a-zA-Z0-9_-]+\n/, '')
      return <pre key={segIdx} className="gcb-pre"><code>{inner}</code></pre>
    }
    const blocks = seg.split('\n')
    const out = []
    let listItems = []
    let listType = null
    const flushList = (keyPrefix) => {
      if (!listItems.length) return
      const Tag = listType === 'ol' ? 'ol' : 'ul'
      out.push(<Tag key={`${keyPrefix}-list`} className="gcb-list">{listItems}</Tag>)
      listItems = []
      listType = null
    }
    blocks.forEach((line, index) => {
      const trimmed = line.trim()
      if (/^[-*]\s+/.test(trimmed)) {
        if (listType && listType !== 'ul') flushList(`${segIdx}-${index}`)
        listType = 'ul'
        listItems.push(<li key={`${segIdx}-${index}`}>{renderInline(trimmed.replace(/^[-*]\s+/, ''))}</li>)
      } else if (/^\d+\.\s+/.test(trimmed)) {
        if (listType && listType !== 'ol') flushList(`${segIdx}-${index}`)
        listType = 'ol'
        listItems.push(<li key={`${segIdx}-${index}`}>{renderInline(trimmed.replace(/^\d+\.\s+/, ''))}</li>)
      } else {
        flushList(`${segIdx}-${index}`)
        if (index > 0 || trimmed) {
          out.push(
            <Fragment key={`${segIdx}-${index}`}>
              {out.length > 0 && <br />}
              {renderInline(line)}
            </Fragment>,
          )
        }
      }
    })
    flushList(`${segIdx}-end`)
    return <Fragment key={segIdx}>{out}</Fragment>
  })
}

function renderInline(line) {
  return String(line).split(LINK_OR_URL_RE).map((part, index) => {
    if (index % 2 === 1) {
      const mdMatch = part.match(MD_LINK_RE)
      if (mdMatch) {
        const href = safeHttpUrl(mdMatch[2])
        if (href) {
          return <a key={index} href={href} target="_blank" rel="noopener noreferrer">{mdMatch[1]}</a>
        }
        return mdMatch[1]
      }
      const href = safeHttpUrl(part)
      if (href) {
        return <a key={index} href={href} target="_blank" rel="noopener noreferrer">{part}</a>
      }
      return part
    }
    return part.split(/(\*\*[^*]+\*\*|`[^`]+`|\*[^*]+\*)/g).map((segment, segmentIndex) => {
      if (segment.startsWith('**') && segment.endsWith('**')) return <strong key={segmentIndex}>{segment.slice(2, -2)}</strong>
      if (segment.startsWith('`') && segment.endsWith('`')) return <code key={segmentIndex}>{segment.slice(1, -1)}</code>
      if (segment.startsWith('*') && segment.endsWith('*')) return <em key={segmentIndex}>{segment.slice(1, -1)}</em>
      return segment
    })
  })
}

function AnimatedReply({ text, animation }) {
  const characters = Array.from(text)
  const [frame, setFrame] = useState(() => {
    if (!['typewriter', 'scramble'].includes(animation) || window.matchMedia?.('(prefers-reduced-motion: reduce)').matches) {
      return text
    }
    return animation === 'typewriter' ? '' : characters.map((character) => /\s/.test(character) ? character : '·').join('')
  })

  useEffect(() => {
    if (!['typewriter', 'scramble'].includes(animation) || !text) return undefined
    if (window.matchMedia?.('(prefers-reduced-motion: reduce)').matches) return undefined

    const chars = Array.from(text)
    if (animation === 'typewriter') {
      let revealed = 0
      const step = Math.max(1, Math.ceil(chars.length / 90))
      const intervalId = window.setInterval(() => {
        revealed = Math.min(chars.length, revealed + step)
        setFrame(chars.slice(0, revealed).join(''))
        if (revealed === chars.length) window.clearInterval(intervalId)
      }, 18)
      return () => window.clearInterval(intervalId)
    }

    const startedAt = performance.now()
    const duration = Math.min(1200, Math.max(450, chars.length * 18))
    const intervalId = window.setInterval(() => {
      const progress = Math.min(1, (performance.now() - startedAt) / duration)
      const revealed = Math.floor(progress * chars.length)
      setFrame(chars.map((character, index) => {
        if (/\s/.test(character) || index < revealed) return character
        return SCRAMBLE_CHARACTERS[Math.floor(Math.random() * SCRAMBLE_CHARACTERS.length)]
      }).join(''))
      if (progress === 1) window.clearInterval(intervalId)
    }, 35)
    return () => window.clearInterval(intervalId)
  }, [animation, text])

  if (animation === 'fade') {
    return <span className="gcb-reply-fade"><RichText text={text} /></span>
  }
  if (!['typewriter', 'scramble'].includes(animation)) return <RichText text={text} />
  if (frame === text) return <RichText text={text} />

  return (
    <>
      <span className="gcb-sr-only"><RichText text={text} /></span>
      <span aria-hidden="true">{frame || (animation === 'typewriter' ? '' : characters.map((character) => /\s/.test(character) ? character : '·').join(''))}</span>
    </>
  )
}

export default function MessageList({ messages, welcome, activity, textAnimation = 'stream', suggestions, onSuggestion, onFeedback, strings: providedStrings }) {
  const strings = providedStrings || getWidgetStrings()
  const endRef = useRef(null)
  const [selectedSource, setSelectedSource] = useState(null)
  useEffect(() => { endRef.current?.scrollIntoView({ block: 'end' }) }, [messages, activity])

  return (
    <div className="gcb-messages" role="log" aria-live="polite">
      {welcome && <div className="gcb-msg gcb-msg--assistant"><RichText text={welcome} /></div>}
      {messages.length === 0 && suggestions?.length > 0 && (
        <div className="gcb-suggestions">
          {suggestions.map((suggestion) => (
            <button key={suggestion} type="button" onClick={() => onSuggestion(suggestion)}>{suggestion}</button>
          ))}
        </div>
      )}
      {messages.map((message) => {
        const replyAnimation = message.error ? 'none' : textAnimation
        if (message.pending && (!message.content || DELAYED_ANIMATIONS.has(replyAnimation))) {
          return <TypingIndicator key={message.id} label={activity} />
        }

        return (
          <div
            key={message.id}
            className={`gcb-msg gcb-msg--${message.role}${message.error ? ' gcb-msg--error' : ''}`}
          >
            {message.role === 'assistant'
              ? <AnimatedReply key={`${message.id}-${replyAnimation}`} text={message.content} animation={replyAnimation} />
              : <RichText text={message.content} />}
            {message.role === 'assistant' && Array.isArray(message.sources) && message.sources.length > 0 && !message.pending && (
              <div className="gcb-sources">
                <div className="gcb-sources-row">
                  {message.sources.map((src, idx) => {
                    const label = typeof src === 'string' ? src : (src.title || src.source || `Source ${idx + 1}`)
                    const key = `${message.id}-${idx}`
                    const isActive = selectedSource?.key === key
                    return (
                      <button
                        key={key}
                        type="button"
                        className={`gcb-source-chip${isActive ? ' active' : ''}`}
                        onClick={() => setSelectedSource(isActive ? null : { key, label, detail: typeof src === 'object' ? (src.url || src.source || '') : '' })}
                      >
                        {label}
                      </button>
                    )
                  })}
                </div>
                {selectedSource?.key?.startsWith(`${message.id}-`) && (
                  <div className="gcb-source-detail" role="region" aria-label={strings.sourceCitationLabel}>
                    <strong>{selectedSource.label}</strong>
                    {selectedSource.detail && selectedSource.detail !== selectedSource.label && (
                      <div className="gcb-source-meta">{selectedSource.detail}</div>
                    )}
                  </div>
                )}
              </div>
            )}
            {message.role === 'assistant' && message.content && !message.pending && (
              <div className="gcb-msg-actions">
                <button
                  type="button"
                  className="gcb-msg-copy"
                  onClick={() => navigator.clipboard?.writeText(message.content)}
                  aria-label={strings.copyMessageLabel}
                  title={strings.copyMessageTitle}
                >
                  ⧉
                </button>
                {onFeedback && !String(message.id).startsWith('local-') && !message.error && (
                  <>
                    <button
                      type="button"
                      className={`gcb-msg-fb ${message.feedback_rating === 'up' ? 'active' : ''}`}
                      onClick={() => onFeedback(message.id, 'up')}
                      aria-label={strings.helpfulLabel}
                      aria-pressed={message.feedback_rating === 'up'}
                      title={strings.helpfulLabel}
                    >
                      👍
                    </button>
                    <button
                      type="button"
                      className={`gcb-msg-fb ${message.feedback_rating === 'down' ? 'active' : ''}`}
                      onClick={() => onFeedback(message.id, 'down')}
                      aria-label={strings.notHelpfulLabel}
                      aria-pressed={message.feedback_rating === 'down'}
                      title={strings.notHelpfulLabel}
                    >
                      👎
                    </button>
                  </>
                )}
              </div>
            )}
          </div>
        )
      })}
      <div ref={endRef} />
    </div>
  )
}
