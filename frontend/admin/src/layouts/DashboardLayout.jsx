import { Bot, LayoutDashboard, LogOut, Menu, MessageSquare, Moon, Search, Settings, Sun, Users, X } from 'lucide-react'
import { useEffect, useState } from 'react'
import { motion } from 'framer-motion'
import { NavLink, Navigate, Outlet, useLocation, useNavigate } from 'react-router-dom'
import { Toaster } from 'sonner'
import { useAuth } from '../context/AuthContext'

const NAV = [
  { to:'/', label:'Overview', icon:LayoutDashboard, end:true },
  { to:'/chatbots', label:'Chatbots', icon:Bot },
  { to:'/conversations', label:'Conversations', icon:MessageSquare },
  { to:'/leads', label:'Leads', icon:Users },
]

function getTheme() {
  const saved = localStorage.getItem('gcb_theme')
  if (saved === 'light' || saved === 'dark') return saved
  return window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light'
}

export default function DashboardLayout() {
  const { user, loading, logout } = useAuth()
  const [open,setOpen]=useState(false)
  const [theme,setTheme]=useState(getTheme)
  const [palette,setPalette]=useState(false)
  const [query,setQuery]=useState('')
  const location=useLocation()
  const navigate=useNavigate()

  useEffect(()=>{ document.documentElement.dataset.theme=theme; localStorage.setItem('gcb_theme',theme) },[theme])
  useEffect(()=>{
    const onKey=e=>{ if((e.metaKey||e.ctrlKey)&&e.key.toLower?.()==='k'){e.preventDefault();setPalette(v=>!v)} if(e.key==='Escape')setPalette(false) }
    window.addEventListener('keydown',onKey); return()=>window.removeEventListener('keydown',onKey)
  },[])

  if(loading)return <div className="center-screen">Loading workspace…</div>
  if(!user)return <Navigate to="/login" replace />

  const labels=[['/', 'Dashboard'], ['/chatbots','Chatbots'],['/conversations','Conversations'],['/leads','Leads'],['/settings','Settings']]
  const current=labels.find(([p])=>p==='/'?location.pathname==='/' : location.pathname.startsWith(p))?.[1]||'Workspace'

  const go=(to)=>{setPalette(false);setQuery('');navigate(to)}
  const paletteItems=[{label:'Create chatbot',to:'/chatbots/new',icon:Bot},{label:'Dashboard',to:'/',icon:LayoutDashboard},{label:'Chatbots',to:'/chatbots',icon:Bot},{label:'Conversations',to:'/conversations',icon:MessageSquare},{label:'Leads',to:'/leads',icon:Users},{label:'Settings',to:'/settings',icon:Settings},{label:`Switch to ${theme==='dark'?'light':'dark'} theme`,action:()=>setTheme(theme==='dark'? 'light':'dark'),icon:theme==='dark'?Sun:Moon},{label:'Log out',action:logout,icon:LogOut}]
  const filtered=paletteItems.filter(i=>i.label.toLowerCase().includes(query.toLowerCase()))

  return <div className="layout">
    {open&&<button className="app-overlay" aria-label="Close navigation" onClick={()=>setOpen(false)} />}
    <aside className={`sidebar ${open?'open':''}`}>
      <div className="brand"><span className="brand-mark"><Bot size={19}/></span><span>Global Chatbot</span><button className="icon-button" style={{marginLeft:'auto',display:'none'}} onClick={()=>setOpen(false)}><X size={16}/></button></div>
      <div className="nav-section">Workspace</div>
      <nav>{NAV.map(({to,label,icon:Icon,end})=> <NavLink key={to} to={to} end={end} className={({isActive})=>`nav-link ${isActive?'active':''}`} onClick={()=>setOpen(false)}><Icon size={18}/><span>{label}</span></NavLink>)}</nav>
      <div className="nav-section">Manage</div>
      <NavLink to="/settings" className={({isActive})=>`nav-link ${isActive?'active':''}`} onClick={()=>setOpen(false)}><Settings size={18}/><span>Settings</span></NavLink>
      <div className="sidebar-footer"><div className="avatar">{(user.full_name||user.email||'U').slice(0,2).toUpperCase()}</div><div className="user"><strong>{user.full_name||user.email}</strong><span>{user.tenant_name||'Workspace'}</span></div><button className="icon-button" onClick={logout} title="Log out"><LogOut size={16}/></button></div>
    </aside>
    <div className="app-main">
      <header className="topbar">
        <button className="icon-button mobile-menu" onClick={()=>setOpen(v=>!v)} aria-label="Open navigation"><Menu size={18}/></button>
        <div className="breadcrumbs"><span>Workspace</span><span>/</span><strong>{current}</strong></div>
        <div className="topbar-actions">
          <button className="search-trigger" onClick={()=>setPalette(true)}><Search size={15}/><span>Search</span><kbd>⌘ K</kbd></button>
          <button className="theme-toggle" onClick={()=>setTheme(theme==='dark'? 'light':'dark')} aria-label="Toggle theme">{theme==='dark'?<Moon size={16}/>:<Sun size={16}/>}</button>
          <div className="avatar" style={{width:32,height:32}}>{(user.full_name||user.email||'U').slice(0,1).toUpperCase()}</div>
        </div>
      </header>
      <motion.main className="content" key={location.pathname} initial={{opacity:0,y:8}} animate={{opacity:1,y:0}} transition={{duration:.18,ease:'easeOut'}}><Outlet/></motion.main>
    </div>
    <Toaster theme={theme} position="bottom-right" richColors closeButton />
    {palette&&<div className="modal-overlay" onMouseDown={()=>setPalette(false)}><div className="modal" style={{width:'min(520px,100%)',padding:8}} onMouseDown={e=>e.stopPropagation()}><div className="input-wrap" style={{margin:4}}><Search className="input-prefix" size={16}/><input autoFocus placeholder="Jump to…" value={query} onChange={e=>setQuery(e.target.value)} /></div><div style={{padding:'6px 4px 4px'}}>{filtered.map(({label,to,action,icon:Icon})=> <button key={label} className="btn" style={{width:'100%',justifyContent:'flex-start',border:'0',background:'transparent',margin:'2px 0'}} onClick={()=>to?go(to):(action(),setPalette(false))}><Icon size={16}/>{label}</button>)}</div></div></div>}
  </div>
}
