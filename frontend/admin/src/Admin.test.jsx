import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { beforeEach, describe, expect, it, vi } from 'vitest'

vi.mock('./context/AuthContext', () => ({
  useAuth: vi.fn(),
}))

vi.mock('./services/api', async (importOriginal) => {
  const actual = await importOriginal()
  return {
    ...actual,
    authApi: {
      ...actual.authApi,
      config: vi.fn(),
      changePassword: vi.fn(),
    },
    integrationApi: {
      types: vi.fn(),
      list: vi.fn(),
      create: vi.fn(),
      update: vi.fn(),
      remove: vi.fn(),
      test: vi.fn(),
    },
    conversationApi: {
      ...actual.conversationApi,
      integrationCalls: vi.fn(),
    },
    jobsApi: {
      list: vi.fn(),
      retry: vi.fn(),
    },
    teamApi: {
      users: vi.fn(),
      invites: vi.fn(),
      createInvite: vi.fn(),
      updateUser: vi.fn(),
      revokeInvite: vi.fn(),
    },
    auditApi: {
      list: vi.fn(),
    },
  }
})

import { useAuth } from './context/AuthContext'
import Login from './pages/auth/Login'
import Integrations from './pages/integrations/Integrations'
import Settings from './pages/settings/Settings'
import { auditApi, authApi, conversationApi, integrationApi, jobsApi, teamApi } from './services/api'

describe('Admin critical pages', () => {
  beforeEach(() => {
    vi.clearAllMocks()
  })

  it('shows invite-only notice on /register when registration_mode is invite_only', async () => {
    useAuth.mockReturnValue({ user: null, login: vi.fn(), register: vi.fn() })
    authApi.config.mockResolvedValue({ registration_mode: 'invite_only' })

    render(
      <MemoryRouter>
        <Login mode="register" />
      </MemoryRouter>,
    )

    expect(await screen.findByText(/Registration is invite-only/i)).toBeInTheDocument()
  })

  it('runs Send test on an integration and displays latency & error reason', async () => {
    integrationApi.types.mockResolvedValue({
      crm_webhook: { label: 'CRM / Webhook', description: 'Webhook', fields: [] },
    })
    integrationApi.list.mockResolvedValue([
      { id: 'int-1', type: 'crm_webhook', name: 'n8n Lead Hook', is_enabled: true, config: { crm_type: 'Other' } },
    ])
    conversationApi.integrationCalls.mockResolvedValue([])
    jobsApi.list.mockResolvedValue([])
    integrationApi.test.mockResolvedValue({
      ok: false,
      status_code: 404,
      latency_ms: 42,
      error_message: 'HTTP 404 from n8n – is the workflow active / using the Production URL?',
    })

    render(
      <MemoryRouter>
        <Integrations chatbotId="bot-1" />
      </MemoryRouter>,
    )

    const testBtn = await screen.findByRole('button', { name: /Send test/i })
    fireEvent.click(testBtn)

    await waitFor(() => expect(integrationApi.test).toHaveBeenCalledWith('bot-1', 'int-1'))
    expect(await screen.findByText(/HTTP 404 from n8n/i)).toBeInTheDocument()
  })

  it('renders Team and Audit log tabs in Settings for workspace owner', async () => {
    useAuth.mockReturnValue({
      user: { id: 'u1', email: 'owner@acme.com', full_name: 'Owner', role: 'owner', tenant_name: 'Acme' },
    })
    teamApi.users.mockResolvedValue([
      { id: 'u1', email: 'owner@acme.com', full_name: 'Owner', role: 'owner', is_active: true },
      { id: 'u2', email: 'mem@acme.com', full_name: 'Member', role: 'member', is_active: true },
    ])
    teamApi.invites.mockResolvedValue([])
    auditApi.list.mockResolvedValue([
      { id: 'a1', action: 'auth.login', actor_email: 'owner@acme.com', target_type: 'user', target_id: 'u1', ip_address: '127.0.0.1', created_at: new Date().toISOString() },
    ])

    render(
      <MemoryRouter>
        <Settings />
      </MemoryRouter>,
    )

    fireEvent.click(screen.getByRole('button', { name: 'Team' }))
    expect(await screen.findByText('mem@acme.com')).toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: 'Audit log' }))
    expect(await screen.findByText('auth.login')).toBeInTheDocument()
  })
})
