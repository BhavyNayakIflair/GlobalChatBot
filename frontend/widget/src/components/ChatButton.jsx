import { getWidgetStrings } from '../i18n/strings'

export default function ChatButton({ isOpen, onClick, label, strings: providedStrings }) {
  const strings = providedStrings || getWidgetStrings()
  return (
    <button
      type="button"
      className={`gcb-launcher${label && !isOpen ? ' gcb-launcher--label' : ''}`}
      onClick={onClick}
      aria-label={isOpen ? strings.closeChatLabel : strings.openChatLabel}
    >
      {isOpen ? (
        <svg viewBox="0 0 24 24" width="24" height="24" aria-hidden="true">
          <path d="M6 6l12 12M18 6L6 18" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" />
        </svg>
      ) : (
        <>
          <svg viewBox="0 0 24 24" width="26" height="26" aria-hidden="true">
            <path
              fill="currentColor"
              d="M12 3C6.5 3 2 6.9 2 11.7c0 2.6 1.3 4.9 3.4 6.5L4.6 22l4.3-2.3c1 .3 2 .4 3.1.4 5.5 0 10-3.9 10-8.7S17.5 3 12 3z"
            />
          </svg>
          {label && <span>{label}</span>}
        </>
      )}
    </button>
  )
}
