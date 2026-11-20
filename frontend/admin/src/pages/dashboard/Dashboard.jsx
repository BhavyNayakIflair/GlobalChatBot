import { Area, AreaChart, ResponsiveContainer, Tooltip, XAxis } from 'recharts'
import { ArrowUpRight, Bot, CheckCircle2, MessageSquare, Plus, Users } from 'lucide-react'
import { useEffect, useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import { motion } from 'framer-motion'
import { Empty, PageHeader, Skeleton } from '../../components/ui/index.jsx'
import { chatbotApi, conversationApi } from '../../services/api'

export default function Dashboard(){
 const [stats,setStats]=useState(null); const [conversations,setConversations]=useState(null); const [bots,setBots]=useState(null); const [leads,setLeads]=useState(null); const [period,setPeriod]=useState('30'); const [error,setError]=useState('')
 async function load(){setError('');try{const [s,c,b,l]=await Promise.all([conversationApi.stats(),conversationApi.list({limit:8}),chatbotApi.list(),conversationApi.leads({limit:8})]);setStats(s);setConversations(c);setBots(b);setLeads(l)}catch(e){setError(e?.message||'Could not load dashboard')}}
 useEffect(()=>{load()},[])
 const chartData=useMemo(()=>{const days=Number(period);const now=new Date();const rows=[];for(let i=days-1;i>=0;i--){const d=new Date(now);d.setDate(now.getDate()-i);const key=d.toISOString().slice(0,10);rows.push({name:days===7?d.toLocaleDateString(undefined,{weekday:'short'}):d.toLocaleDateString(undefined,{month:'short',day:'numeric'}),conversations:0,leads:0,key})}const map=Object.fromEntries(rows.map(r=>[r.key,r]));for(const c of conversations||[])if(c.created_at){const k=c.created_at.slice(0,10);if(map[k])map[k].conversations++}for(const l of leads||[])if(l.created_at){const k=l.created_at.slice(0,10);if(map[k])map[k].leads++}return rows},[period,conversations,leads])
 const loading=!stats||conversations===null
 const tiles=[['Chatbots',stats?.chatbots,Bot],['Conversations',stats?.conversations,MessageSquare],['Messages',stats?.messages,MessageSquare],['Leads',stats?.leads,Users]]
 if(error)return <><PageHeader title="Dashboard"/><div className="empty"><div><strong>Dashboard unavailable</strong><p className="muted">{error}</p><button className="btn" onClick={load}>Retry</button></div></div></>
 return <>
  <div className="hero card"><span className="badge badge-green">Workspace is live</span><h2 style={{marginTop:14}}>Good morning. Let’s grow.</h2><p>Your AI customer experience at a glance.</p><div className="hero-actions"><Link className="btn btn-primary" to="/chatbots/new"><Plus size={16}/>Create chatbot</Link></div></div>
  <PageHeader title="Command center" subtitle="Activity across your workspace"/> 
  {loading?<div className="stats">{[1,2,3,4].map(i=><div className="card stat-card" key={i}><Skeleton style={{height:38}}/><Skeleton style={{height:28,width:70,marginTop:14}}/></div>)}</div>:<div className="stats">{tiles.map(([label,value,Icon],i)=><motion.div className="card stat-card" key={label} initial={{opacity:0,y:8}} animate={{opacity:1,y:0}} transition={{delay:i*.05}}><div className="stat-top"><span className="stat-label">{label}</span><span className="stat-icon"><Icon size={17}/></span></div><div className="stat-value">{value??0}</div></motion.div>)}</div>}
  <div className="dashboard-grid" style={{marginTop:14}}>
   <div className="card chart-card"><div style={{display:'flex',justifyContent:'space-between',alignItems:'center',marginBottom:12}}><div><strong>Conversations over time</strong><div className="muted small">Created conversations</div></div><div className="segmented">{[['7','7D'],['30','30D'],['90','90D']].map(([v,label])=><button key={v} className={period===v?'active':''} onClick={()=>setPeriod(v)}>{label}</button>)}</div></div><ResponsiveContainer width="100%" height={245}><AreaChart data={chartData}><defs><linearGradient id="conv" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor="#6366f1" stopOpacity=".38"/><stop offset="1" stopColor="#6366f1" stopOpacity="0"/></linearGradient></defs><XAxis dataKey="name" tick={{fill:'var(--muted)',fontSize:11}} axisLine={false} tickLine={false}/><Tooltip contentStyle={{background:'var(--surface-2)',border:'1px solid var(--border)',borderRadius:10}}/><Area type="monotone" dataKey="conversations" stroke="#818cf8" strokeWidth={2} fill="url(#conv)"/></AreaChart></ResponsiveContainer></div>
   <div className="card"><strong>Getting started</strong><div style={{marginTop:14}}>{[
     {done:(stats?.chatbots||0)>0,label:'Create a chatbot'},
     {done:(bots||[]).some(b=>(b.knowledge_count||0)>0),label:'Add knowledge'},
     {done:true,label:'Install widget'},
     {done:false,label:'Test your bot'}
   ].map((item)=><div className="recent-row" key={item.label}>{item.done?<CheckCircle2 size={17} color="var(--success)"/>:<ArrowUpRight size={17} color="var(--muted)"/>}<span className={item.done?'':'muted'}>{item.label}</span></div>)}</div></div>
  </div>
  <div className="dashboard-grid" style={{marginTop:14}}>
   <div className="card"><div style={{display:'flex',justifyContent:'space-between'}}><strong>Recent conversations</strong><Link className="muted small" to="/conversations">View all</Link></div>{!conversations?.length?<Empty title="No conversations yet" illustration={false}>Install a chatbot to start receiving chats.</Empty>:conversations.slice(0,6).map(c=><Link className="recent-row" key={c.id} to={`/conversations/${c.id}`}><div className="avatar" style={{width:32,height:32}}>{(c.last_message||'?').slice(0,1).toUpperCase()}</div><div className="grow truncate"><strong style={{color:'var(--text)'}}>{c.last_message||'(no message)'}</strong><div className="muted small">{c.message_count||0} messages</div></div></Link>)}</div>
   <div className="card"><strong>Top chatbots</strong>{!bots?.length?<Empty title="No chatbots" illustration={false}>Create your first AI assistant.</Empty>:bots.slice(0,5).map(b=><Link className="recent-row bot-card" key={b.id} to={`/chatbots/${b.id}`}><div className="bot-icon" style={{background:b.theme?.primary_color||'var(--primary)',width:36,height:36}}><Bot size={16} color="white"/></div><div className="grow"><strong style={{color:'var(--text)'}}>{b.name}</strong><div className="muted small">{b.is_active?'Active':'Paused'}</div></div></Link>)}</div>
  </div>
 </>
}
