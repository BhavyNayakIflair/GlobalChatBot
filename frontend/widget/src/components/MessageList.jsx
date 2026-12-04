import { Fragment, useEffect, useRef, useState } from 'react'
import TypingIndicator from './TypingIndicator'

const URL_RE = /(https?:\/\/[^\s)]+[^\s).,!?])/g
const SCRAMBLE_CHARACTERS = 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789!@#$%&*'
const DELAYED_ANIMATIONS = new Set(['typewriter', 'scramble', 'fade'])

function RichText({ text = '' }) {
  const blocks = String(text).split('\n')
  return blocks.map((line, index) => {
    const trimmed = line.trim()
    if (trimmed.startsWith('- ')) {
      return <Fragment key={index}><div>• {renderInline(trimmed.slice(2))}</div></Fragment>
    }
    return <Fragment key={index}>{index > 0 && <br />}{renderInline(line)}</Fragment>
  })
}

function renderInline(line) {
  return line.split(URL_RE).map((part, index) =>
    index % 2 === 1
      ? <a key={index} href={part} target="_blank" rel="noopener noreferrer">{part}</a>
      : part.split(/(\*\*[^*]+\*\*|`[^`]+`|\*[^*]+\*)/g).map((segment, segmentIndex) => {
        if (segment.startsWith('**') && segment.endsWith('**')) return <strong key={segmentIndex}>{segment.slice(2, -2)}</strong>
        if (segment.startsWith('`') && segment.endsWith('`')) return <code key={segmentIndex}>{segment.slice(1, -1)}</code>
        if (segment.startsWith('*') && segment.endsWith('*')) return <em key={segmentIndex}>{segment.slice(1, -1)}</em>
        return segment
      }),
  )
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

export default function MessageList({ messages, welcome, activity, textAnimation = 'stream', suggestions, onSuggestion, onFeedback }) {
  const endRef = useRef(null)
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
            {message.role === 'assistant' && message.content && !message.pending && (
              <div className="gcb-msg-actions">
                <button
                  type="button"
                  className="gcb-msg-copy"
                  onClick={() => navigator.clipboard?.writeText(message.content)}
                  aria-label="Copy message"
                  title="Copy"
                >
                  ⧉
                </button>
                {onFeedback && !String(message.id).startsWith('local-') && !message.error && (
                  <>
                    <button
                      type="button"
                      className={`gcb-msg-fb ${message.feedback_rating === 'up' ? 'active' : ''}`}
                      onClick={() => onFeedback(message.id, 'up')}
                      aria-label="Helpful"
                      aria-pressed={message.feedback_rating === 'up'}
                      title="Helpful"
                    >
                      👍
                    </button>
                    <button
                      type="button"
                      className={`gcb-msg-fb ${message.feedback_rating === 'down' ? 'active' : ''}`}
                      onClick={() => onFeedback(message.id, 'down')}
                      aria-label="Not helpful"
                      aria-pressed={message.feedback_rating === 'down'}
                      title="Not helpful"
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
