import { useEffect, useRef, useState } from 'react'
import { getWidgetStrings } from '../i18n/strings'
export default function MessageInput({onSend,disabled,autoFocus,strings:providedStrings}){
 const strings=providedStrings||getWidgetStrings()
 const [value,setValue]=useState(''); const ref=useRef(null)
 useEffect(()=>{
  if(autoFocus&&!disabled)ref.current?.focus()
 },[autoFocus,disabled])
 useEffect(()=>{if(ref.current){ref.current.style.height='auto';ref.current.style.height=Math.min(ref.current.scrollHeight,120)+'px'}},[value])
 function submit(e){e?.preventDefault?.();if(!value.trim()||disabled)return;onSend(value);setValue('')}
 return <form className="gcb-input" onSubmit={submit}><textarea ref={ref} rows={1} value={value} maxLength={2000} placeholder={strings.messagePlaceholder} aria-label={strings.messageAriaLabel} onChange={e=>setValue(e.target.value)} onKeyDown={e=>{if(e.key==='Enter'&&!e.shiftKey){e.preventDefault();submit()}}}/><button type="submit" disabled={disabled||!value.trim()} aria-label={strings.sendMessageLabel}><svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true"><path fill="currentColor" d="M3.4 20.4l17.4-7.5c.8-.4.8-1.5 0-1.8L3.4 3.6c-.7-.3-1.4.3-1.3 1L3 10.5l10 1.5-10 1.5-.9 5.9c-.1.7.6 1.3 1.3 1z"/></svg></button></form>
}
