import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// `npm run build` produces a single self-contained dist/chatbot-widget.js (React + CSS inlined)
// that any website can load with one <script> tag. The backend serves it at /widget/chatbot-widget.js.
export default defineConfig({
  plugins: [react()],
  define: { 'process.env.NODE_ENV': JSON.stringify('production') },
  server: { port: 5174 },
  build: {
    lib: {
      entry: 'src/widget-entry.jsx',
      name: 'GlobalChatbotWidget',
      formats: ['iife'],
      fileName: () => 'chatbot-widget.js',
    },
    cssCodeSplit: false,
  },
})
