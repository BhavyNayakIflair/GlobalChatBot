# Website widget

Builds a single self-contained file, `dist/chatbot-widget.js` (React and CSS inlined, rendered in a Shadow DOM).
The backend serves it at `/widget/chatbot-widget.js`.

```bash
npm install
npm run build          # production bundle
npm run dev            # http://localhost:5174/?key=<chatbot public key> (hot reload against the API on :8000)
```

Embed:

```html
<script src="https://api.example.com/widget/chatbot-widget.js"
        data-bot-key="cb_xxx" data-api-url="https://api.example.com" defer></script>
```

Attributes: `data-open="true"`, `data-position="left|right"`.
JS API: `GlobalChatbot.open()`, `.close()`, `.toggle()`, `.sendMessage(text)`, `.reset()`, `.destroy()`.
