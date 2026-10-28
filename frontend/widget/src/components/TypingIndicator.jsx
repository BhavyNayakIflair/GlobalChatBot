export default function TypingIndicator({ label }) {
  return (
    <div className="gcb-typing" aria-live="polite">
      <span className="gcb-dot" />
      <span className="gcb-dot" />
      <span className="gcb-dot" />
      {label && <span className="gcb-typing-label">{label}</span>}
    </div>
  )
}
