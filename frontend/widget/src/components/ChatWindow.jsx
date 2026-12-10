import { useEffect, useRef } from 'react'
import { getWidgetStrings } from '../i18n/strings'
import MessageInput from './MessageInput'
import MessageList from './MessageList'

export default function ChatWindow({ chat, strings: providedStrings, onClose }) {
  const strings = providedStrings || getWidgetStrings()
  const windowRef=useRef(null)
  useEffect(()=>{const el=windowRef.current;const first=el?.querySelector('button,textarea');first?.focus();const onKey=e=>{if(e.key==='Escape')onClose()};window.addEventListener('keydown',onKey);return()=>window.removeEventListener('keydown',onKey)},[onClose])
  const { config, error, messages, isSending, botPaused, activity, sendMessage, sendFeedback, resetConversation } = chat
  const avatar = config?.theme?.avatar_url
  const avatarEmoji = config?.theme?.avatar_emoji

  return (
    <div ref={windowRef} className="gcb-window" role="dialog" aria-modal="true" aria-label={config?.name || strings.chatTitleFallback}>
      <header className="gcb-header">
        {avatar ? (
          <img className="gcb-avatar" src={avatar} alt="" />
        ) : avatarEmoji ? (
          <div className="gcb-avatar gcb-avatar--emoji" aria-hidden="true">{avatarEmoji}</div>
        ) : (
          <div className="gcb-avatar gcb-avatar--dot" />
        )}
        <div className="gcb-title">
          <strong>{config?.name || strings.chatTitleFallback}</strong>
          <span>{error ? strings.statusOffline : botPaused ? strings.statusHumanConnected : strings.statusInstant}</span>
        </div>
        <button type="button" className="gcb-icon-btn" onClick={resetConversation} title={strings.newConversationTitle} aria-label={strings.newConversationLabel}>
          <svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true">
            <path fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" d="M4 12a8 8 0 1 0 2.3-5.7M4 4v4h4" />
          </svg>
        </button>
        <button type="button" className="gcb-icon-btn" onClick={onClose} aria-label={strings.closeChatLabel}>
          <svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true">
            <path d="M6 6l12 12M18 6L6 18" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" />
          </svg>
        </button>
      </header>

      {error ? (
        <div className="gcb-messages">
          <div className="gcb-msg gcb-msg--assistant gcb-msg--error">{error}</div>
        </div>
      ) : (
        <MessageList
          messages={messages}
          welcome={config?.welcome_message}
          activity={activity}
          textAnimation={config?.theme?.text_animation || 'stream'}
          suggestions={config?.suggested_questions}
          onSuggestion={sendMessage}
          onFeedback={sendFeedback}
          strings={strings}
        />
      )}

      <MessageInput onSend={sendMessage} disabled={isSending || !!error || !config} strings={strings} autoFocus />
      <div className="gcb-footer">{strings.poweredBy}</div>
    </div>
  )
}
