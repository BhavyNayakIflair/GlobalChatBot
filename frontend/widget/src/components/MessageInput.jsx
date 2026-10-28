import { useEffect, useRef, useState } from 'react'

export default function MessageInput({ onSend, disabled, autoFocus }) {
  const [value, setValue] = useState('')
  const ref = useRef(null)

  useEffect(() => {
    if (autoFocus) ref.current?.focus()
  }, [autoFocus])

  function submit(e) {
    e.preventDefault()
    if (!value.trim() || disabled) return
    onSend(value)
    setValue('')
  }

  return (
    <form className="gcb-input" onSubmit={submit}>
      <textarea
        ref={ref}
        rows={1}
        value={value}
        maxLength={2000}
        placeholder="Type your message…"
        aria-label="Message"
        onChange={(e) => setValue(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === 'Enter' && !e.shiftKey) submit(e)
        }}
      />
      <button type="submit" disabled={disabled || !value.trim()} aria-label="Send">
        <svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true">
          <path fill="currentColor" d="M3.4 20.4l17.4-7.5c.8-.4.8-1.5 0-1.8L3.4 3.6c-.7-.3-1.4.3-1.3 1L3 10.5l10 1.5-10 1.5-.9 5.9c-.1.7.6 1.3 1.3 1z" />
        </svg>
      </button>
    </form>
  )
}
