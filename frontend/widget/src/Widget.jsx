import { useEffect, useState } from 'react'
import ChatButton from './components/ChatButton'
import ChatWindow from './components/ChatWindow'
import { useChat } from './hooks/useChat'
import { DEFAULT_LOCALE, getWidgetStrings } from './i18n/strings'
import { store } from './utils/config'

/** `controller` lets the host page drive the widget through window.GlobalChatbot. */
export default function Widget({ apiUrl, botKey, openOnLoad, position, locale: propLocale, controller }) {
  const openKey = `gcb_open_${botKey}`
  const [isOpen, setIsOpen] = useState(openOnLoad || store.get(openKey) === '1')
  const chat = useChat({ apiUrl, botKey })
  const { sendMessage, resetConversation } = chat

  useEffect(() => {
    store.set(openKey, isOpen ? '1' : '0')
  }, [isOpen, openKey])

  useEffect(() => {
    controller.bind({
      open: () => setIsOpen(true),
      close: () => setIsOpen(false),
      toggle: () => setIsOpen((v) => !v),
      sendMessage: (text) => {
        setIsOpen(true)
        sendMessage(text)
      },
      reset: resetConversation,
    })
  }, [controller, sendMessage, resetConversation])

  const theme = chat.config?.theme || {}
  const locale = propLocale || theme.locale || DEFAULT_LOCALE
  const strings = getWidgetStrings(locale)
  const side = position || theme.position || 'right'
  const dark =
    theme.color_scheme === 'dark' ||
    (theme.color_scheme === 'auto' && window.matchMedia?.('(prefers-color-scheme: dark)').matches)
  const style = {
    '--gcb-primary': theme.primary_color || '#4f46e5',
    '--gcb-on-primary': theme.text_color || '#ffffff',
  }

  return (
    <div lang={locale} className={`gcb-root gcb-root--${side === 'left' ? 'left' : 'right'}${dark ? ' gcb-root--dark' : ''}`} style={style}>
      {isOpen && <ChatWindow chat={chat} strings={strings} onClose={() => setIsOpen(false)} />}
      <ChatButton isOpen={isOpen} onClick={() => setIsOpen((v) => !v)} label={theme.launcher_text} strings={strings} />
    </div>
  )
}
