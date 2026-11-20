import { Bot, LayoutDashboard, LogOut, MessageSquare, Settings, Users } from 'lucide-react'
import { NavLink, Navigate, Outlet } from 'react-router-dom';
import { useAuth } from '../context/AuthContext';
import { useState } from 'react';

const NAV = [
  { to: '/', label: 'Dashboard', icon: LayoutDashboard, end: true },
  { to: '/chatbots', label: 'Chatbots', icon: Bot },
  { to: '/conversations', label: 'Conversations', icon: MessageSquare },
  { to: '/leads', label: 'Leads', icon: Users },
  { to: '/settings', label: 'Settings', icon: Settings },
]

export default function DashboardLayout() {
  const { user, loading, logout } = useAuth()

  if (loading) return <div className="center-screen">Loading…</div>
  if (!user) return <Navigate to="/login" replace />

  return (
    <div className="layout">
      {/* Mobile header */}
      <header className="mobile-header">
        <button
          type="button"
          className="btn-icon hamburger"
          onClick={() => setSidebarOpen(!sidebarOpen)}
          aria-label="Toggle navigation"
        >
          <span className="bar"></span>
          <span className="bar"></span>
          <span className="bar"></span>
        </button>
        <h1 className="app-title">Global Chatbot</h1>
      </header>
      <aside className={`sidebar ${sidebarOpen ? 'open' : ''}`}>
        <div className="brand">
          <Bot size={22} /> Global Chatbot
        </div>
        <nav>
          {NAV.map(({ to, label, icon: Icon, end }) => (
            <NavLink key={to} to={to} end={end} className={({ isActive }) => (isActive ? 'active' : '')}>
              <Icon size={18} /> {label}
            </NavLink>
          ))}
        </nav>
        <div className="sidebar-footer">
          <div className="user">
            <strong>{user.full_name || user.email}</strong>
            <span>{user.tenant_name}</span>
          </div>
          <button type="button" className="btn-icon" onClick={logout} title="Log out">
            <LogOut size={18} />
          </button>
        </div>
      </aside>
      <main className="content">
        <Outlet />
      </main>
    </div>
  )
}
