import * as Sentry from '@sentry/browser'
import { createRoot } from 'react-dom/client'
import Widget from './Widget'
import css from './styles/widget.css?inline'
import { readScriptConfig } from './utils/config'

const sentryDsn = import.meta.env.VITE_SENTRY_DSN
if (sentryDsn) {
  Sentry.init({
    dsn: sentryDsn,
    environment: import.meta.env.MODE,
    sendDefaultPii: false,
    beforeSend(event) {
      if (event.user) {
        delete event.user.email
        delete event.user.ip_address
      }
      return event
    },
  })
}

/**
 * Mount the widget inside a Shadow DOM so the host website's CSS can't break it (and ours can't
 * leak into the host page). Returns the controller also exposed as window.GlobalChatbot.
 */
export function mountWidget(options) {
  if (!options?.botKey) {
    console.error('[GlobalChatbot] Missing data-bot-key on the widget <script> tag.')
    return null
  }
  if (window.GlobalChatbot?.mounted) return window.GlobalChatbot

  const host = document.createElement('div')
  host.id = 'global-chatbot-widget'
  host.style.cssText = 'position:fixed;z-index:2147483000;inset:auto;'
  document.body.appendChild(host)
  const shadow = host.attachShadow({ mode: 'open' })
  const style = document.createElement('style')
  style.textContent = css
  shadow.appendChild(style)
  const container = document.createElement('div')
  shadow.appendChild(container)

  let handlers = {}
  const controller = {
    mounted: true,
    bind(next) {
      handlers = next
    },
    open: () => handlers.open?.(),
    close: () => handlers.close?.(),
    toggle: () => handlers.toggle?.(),
    sendMessage: (text) => handlers.sendMessage?.(text),
    reset: () => handlers.reset?.(),
    destroy() {
      root.unmount()
      host.remove()
      delete window.GlobalChatbot
    },
  }
  const root = createRoot(container)
  root.render(<Widget {...options} controller={controller} />)
  window.GlobalChatbot = controller
  return controller
}

const config = readScriptConfig()
if (config?.botKey) {
  if (document.body) mountWidget(config)
  else document.addEventListener('DOMContentLoaded', () => mountWidget(config))
}
