import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom'
import { AuthProvider } from './context/AuthContext'
import DashboardLayout from './layouts/DashboardLayout'
import Login from './pages/auth/Login'
import ChatbotCreate from './pages/chatbots/ChatbotCreate'
import ChatbotList from './pages/chatbots/ChatbotList'
import ChatbotSettings from './pages/chatbots/ChatbotSettings'
import Conversations, { ConversationDetail } from './pages/conversations/Conversations'
import Dashboard from './pages/dashboard/Dashboard'
import Leads from './pages/leads/Leads'
import Settings from './pages/settings/Settings'

export default function App() {
  return (
    <AuthProvider>
      <BrowserRouter>
        <Routes>
          <Route path="/login" element={<Login />} />
          <Route path="/register" element={<Login mode="register" />} />
          <Route element={<DashboardLayout />}>
            <Route index element={<Dashboard />} />
            <Route path="chatbots" element={<ChatbotList />} />
            <Route path="chatbots/new" element={<ChatbotCreate />} />
            <Route path="chatbots/:id" element={<ChatbotSettings />} />
            <Route path="conversations" element={<Conversations />} />
            <Route path="conversations/:id" element={<ConversationDetail />} />
            <Route path="leads" element={<Leads />} />
            <Route path="settings" element={<Settings />} />
          </Route>
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </BrowserRouter>
    </AuthProvider>
  )
}
