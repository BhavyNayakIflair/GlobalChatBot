import { Fragment, useEffect, useRef } from 'react'
import TypingIndicator from './TypingIndicator'

const URL_RE = /(https?:\/\/[^\s)]+[^\s).,!?])/g

/** Render plain text with clickable links and **bold**, without using innerHTML. */
function RichText({ text }) {
  return text.split('\n').map((line, i) => (
    <Fragment key={i}>
      {i > 0 && <br />}
      {line.split(URL_RE).map((part, j) =>
        j % 2 === 1 ? (
          <a key={j} href={part} target="_blank" rel="noopener noreferrer">
            {part}
          </a>
        ) : (
          part.split(/\*\*(.+?)\*\*/g).map((seg, k) => (k % 2 === 1 ? <strong key={`${j}-${k}`}>{seg}</strong> : seg))
        ),
      )}
    </Fragment>
  ))
}

export default function MessageList({ messages, welcome, activity, suggestions, onSuggestion }) {
  const endRef = useRef(null)

  useEffect(() => {
    endRef.current?.scrollIntoView({ block: 'end' })
  }, [messages, activity])

  return (
    <div className="gcb-messages" role="log" aria-live="polite">
      {welcome && (
        <div className="gcb-msg gcb-msg--assistant">
          <RichText text={welcome} />
        </div>
      )}
      {messages.length === 0 && suggestions?.length > 0 && (
        <div className="gcb-suggestions">
          {suggestions.map((s) => (
            <button key={s} type="button" onClick={() => onSuggestion(s)}>
              {s}
            </button>
          ))}
        </div>
      )}
      {messages.map((m) =>
        m.pending && !m.content ? (
          <TypingIndicator key={m.id} label={activity} />
        ) : (
          <div key={m.id} className={`gcb-msg gcb-msg--${m.role}${m.error ? ' gcb-msg--error' : ''}`}>
            <RichText text={m.content} />
          </div>
        ),
      )}
      <div ref={endRef} />
    </div>
  )
}
