// Dev harness only (`npm run dev`). Production sites load dist/chatbot-widget.js via a <script> tag.
import { mountWidget } from './widget-entry'

const params = new URLSearchParams(window.location.search)
const botKey = params.get('key') || import.meta.env.VITE_BOT_KEY
const apiUrl = import.meta.env.VITE_API_URL || (import.meta.env.DEV ? 'http://localhost:8000' : window.location.origin)

if (botKey) {
  mountWidget({ botKey, apiUrl })
} else {
  document.getElementById('hint').textContent =
    'Add ?key=<chatbot public key> to the URL, or set VITE_BOT_KEY in frontend/widget/.env.local'
}
