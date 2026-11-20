import { Check, Copy } from 'lucide-react'
import { useState } from 'react'

export { default as Button } from './Button.jsx'
export { default as Card } from './Card.jsx'
export { default as Modal } from './Modal.jsx'
export { default as Badge } from './Badge.jsx'
export { default as Input } from './Input.jsx'
export { default as Select } from './Select.jsx'
export { default as Textarea } from './Textarea.jsx'
export { default as Table } from './Table.jsx'
export { default as Tabs } from './Tabs.jsx'

export function PageHeader({ title, subtitle, actions }) {
  return <header className="page-header"><div><h1>{title}</h1>{subtitle && <p>{subtitle}</p>}</div>{actions && <div className="actions">{actions}</div>}</header>
}
export function Field({ label, hint, children }) {
  return <label className="field"><span className="field-label">{label}</span>{children}{hint && <span className="hint">{hint}</span>}</label>
}
export function Alert({ kind='error', children }) {
  if (!children) return null
  return <div className={`alert ${kind === 'info' ? 'alert-info' : ''}`}>{children}</div>
}
export function Empty({ children, title='Nothing here yet', illustration=true }) {
  return <div className="empty"><div className="empty-inner">{illustration && <div className="brand-mark" style={{margin:'0 auto 14px',width:48,height:48}}>✦</div>}<strong>{title}</strong>{children && <div className="muted small" style={{marginTop:6}}>{children}</div>}</div></div>
}
export function CopyButton({ text, label='Copy' }) {
 const [copied,setCopied]=useState(false)
 return <button type="button" className="btn" onClick={async()=>{await navigator.clipboard.writeText(text);setCopied(true);setTimeout(()=>setCopied(false),1500)}}>{copied?<Check size={15}/>:<Copy size={15}/>} {copied?'Copied':label}</button>
}
export function Skeleton({ className='' }) { return <div className={`skeleton ${className}`} /> }
