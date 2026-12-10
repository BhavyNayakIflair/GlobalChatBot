import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import Widget from './Widget'
import { RichText } from './components/MessageList'
import { createChatApi } from './services/chatApi'

function makeStreamResponse(events) {
  const encoder = new TextEncoder()
  const payload = events.map((e) => `data: ${JSON.stringify(e)}\n\n`).join('')
  const stream = new ReadableStream({
    start(controller) {
      controller.enqueue(encoder.encode(payload))
      controller.close()
    },
  })
  return new Response(stream, { status: 200, headers: { 'Content-Type': 'text/event-stream' } })
}

describe('Widget & chatApi', () => {
  beforeEach(() => {
    localStorage.clear()
    vi.restoreAllMocks()
    Element.prototype.scrollIntoView = vi.fn()
  })

  it('refreshes widget token on 401 and streams SSE events', async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ name: 'Bot', welcome_message: 'Hi', suggested_questions: [], widget_token: 'tok-1' }), {
          status: 200,
        }),
      )
      .mockResolvedValueOnce(new Response(JSON.stringify({ detail: 'Expired' }), { status: 401 }))
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ name: 'Bot', welcome_message: 'Hi', suggested_questions: [], widget_token: 'tok-2' }), {
          status: 200,
        }),
      )
      .mockResolvedValueOnce(
        makeStreamResponse([
          { type: 'start', conversation_id: 'conv-1' },
          { type: 'delta', text: 'Hello ' },
          { type: 'delta', text: 'world!' },
          { type: 'done', message_id: 'msg-1', sources: [] },
        ]),
      )

    vi.stubGlobal('fetch', fetchMock)
    const api = createChatApi({ apiUrl: 'http://localhost:8000', botKey: 'cb_test' })
    const events = []
    await api.streamChat({ message: 'hi', visitor_id: 'v1' }, (e) => events.push(e))

    expect(events.map((e) => e.type)).toEqual(['start', 'delta', 'delta', 'done'])
    expect(fetchMock.mock.calls[3][1].headers['X-Widget-Token']).toBe('tok-2')
  })

  it('renders widget, streams reply, submits feedback, and handles polite 429', async () => {
    const fetchMock = vi.fn((url) => {
      if (url.endsWith('/config')) {
        return Promise.resolve(
          new Response(
            JSON.stringify({
              name: 'Acme Bot',
              welcome_message: 'Welcome!',
              suggested_questions: ['Pricing?'],
              theme: {},
              widget_token: 'tok-ok',
            }),
            { status: 200 },
          ),
        )
      }
      if (url.endsWith('/chat/stream')) {
        if (fetchMock.mock.calls.filter(([u]) => u.endsWith('/chat/stream')).length === 1) {
          return Promise.resolve(
            makeStreamResponse([
              { type: 'start', conversation_id: 'conv-42' },
              { type: 'delta', text: 'Websites start at $999.' },
              { type: 'done', message_id: 'msg-42', sources: ['Pricing'] },
            ]),
          )
        }
        return Promise.resolve(
          new Response(JSON.stringify({ detail: 'Daily limit reached', code: 'quota_exceeded' }), { status: 429 }),
        )
      }
      if (url.includes('/feedback')) {
        return Promise.resolve(new Response(JSON.stringify({ ok: true, rating: 'up' }), { status: 200 }))
      }
      return Promise.resolve(new Response(JSON.stringify({ bot_paused: false, messages: [] }), { status: 200 }))
    })
    vi.stubGlobal('fetch', fetchMock)

    const controller = { bind: vi.fn() }
    const { container } = render(<Widget apiUrl="http://localhost:8000" botKey="cb_test" openOnLoad locale="en" controller={controller} />)
    expect(container.querySelector('.gcb-root')).toHaveAttribute('lang', 'en')

    await screen.findByText('Welcome!')
    fireEvent.click(screen.getByText('Pricing?'))

    await screen.findByText(/Websites start at \$999/)
    const chip = await screen.findByRole('button', { name: 'Pricing' })
    fireEvent.click(chip)
    expect(screen.getByRole('region', { name: 'Source citation' })).toHaveTextContent('Pricing')

    const helpfulBtn = screen.getByRole('button', { name: 'Helpful' })
    fireEvent.click(helpfulBtn)
    await waitFor(() => expect(helpfulBtn).toHaveAttribute('aria-pressed', 'true'))

    const textarea = screen.getByPlaceholderText('Type your message…')
    fireEvent.change(textarea, { target: { value: 'Another question' } })
    fireEvent.keyDown(textarea, { key: 'Enter' })

    const politeMsg = await screen.findByText(/reached our chat capacity/i)
    expect(politeMsg.closest('.gcb-msg')).not.toHaveClass('gcb-msg--error')
  })

  it('renders safe markdown and blocks script or javascript: injection', () => {
    const { container } = render(
      <RichText
        text={
          '**Bold** *italic* `inline`\n- item one\n1. step one\n[Docs](https://docs.example.com)\n[XSS](javascript:alert(1))\n<script>alert(1)</script>'
        }
      />,
    )
    expect(container.querySelector('strong')).toHaveTextContent('Bold')
    expect(container.querySelector('em')).toHaveTextContent('italic')
    expect(container.querySelector('code')).toHaveTextContent('inline')
    expect(container.querySelector('ul li')).toHaveTextContent('item one')
    expect(container.querySelector('ol li')).toHaveTextContent('step one')
    const link = container.querySelector('a')
    expect(link).toHaveAttribute('href', 'https://docs.example.com/')
    expect(link).toHaveAttribute('rel', 'noopener noreferrer')
    expect(container.querySelectorAll('a')).toHaveLength(1)
    expect(container.querySelector('script')).toBeNull()
    expect(container).toHaveTextContent('<script>alert(1)</script>')
  })
})
