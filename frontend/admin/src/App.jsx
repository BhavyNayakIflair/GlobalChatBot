import { BrowserRouter, Route, Routes } from 'react-router-dom'
import { AuthProvider } from './context/AuthContext'
import DashboardLayout from './layouts/DashboardLayout'
import { AcceptInvite, ForgotPassword, ResetPassword, VerifyEmail } from './pages/auth/AuthFlows'
import Login from './pages/auth/Login'
import ChatbotCreate from './pages/chatbots/ChatbotCreate'
import ChatbotList from './pages/chatbots/ChatbotList'
import ChatbotSettings from './pages/chatbots/ChatbotSettings'
import Conversations, { ConversationDetail } from './pages/conversations/Conversations'
import Dashboard from './pages/dashboard/Dashboard'
import Leads from './pages/leads/Leads'
import Settings from './pages/settings/Settings'
import Playground from './pages/chatbots/Playground'

export default function App() {
  return (
    <AuthProvider>
      <BrowserRouter>
        <Routes>
          <Route path="/login" element={<Login />} />
          <Route path="/register" element={<Login mode="register" />} />
          <Route path="/forgot-password" element={<ForgotPassword />} />
          <Route path="/reset-password" element={<ResetPassword />} />
          <Route path="/accept-invite" element={<AcceptInvite />} />
          <Route path="/verify-email" element={<VerifyEmail />} />
          <Route element={<DashboardLayout />}>
            <Route index element={<Dashboard />} />
            <Route path="chatbots" element={<ChatbotList />} />
            <Route path="chatbots/new" element={<ChatbotCreate />} />
            <Route path="chatbots/:id" element={<ChatbotSettings />} />
            <Route path="chatbots/:id/playground" element={<Playground />} />
            <Route path="conversations" element={<Conversations />} />
            <Route path="conversations/:id" element={<ConversationDetail />} />
            <Route path="leads" element={<Leads />} />
            <Route path="settings" element={<Settings />} />
          </Route>
          <Route path="*" element={<div className="center-screen"><div className="card"><h1>404</h1><p className="muted">This page drifted out of orbit.</p><a className="btn btn-primary" href="/">Back to dashboard</a></div></div>} />
        </Routes>
      </BrowserRouter>
    </AuthProvider>
  )
}
