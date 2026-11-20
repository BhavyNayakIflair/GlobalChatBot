import { Fragment,useEffect,useRef } from 'react'
import TypingIndicator from './TypingIndicator'

const URL_RE=/(https?:\/\/[^\s)]+[^\s).,!?])/g
function RichText({text=''}){
 const blocks=String(text).split('\n')
 return blocks.map((line,i)=>{const trimmed=line.trim();if(trimmed.startsWith('- ')){const content=trimmed.slice(2);return <Fragment key={i}><div>• {renderInline(content)}</div></Fragment>}return <Fragment key={i}>{i>0&&<br/>}{renderInline(line)}</Fragment>})
}
function renderInline(line){return line.split(URL_RE).map((part,j)=>j%2===1?<a key={j} href={part} target="_blank" rel="noopener noreferrer">{part}</a>:part.split(/(\*\*[^*]+\*\*|`[^`]+`|\*[^*]+\*)/g).map((seg,k)=>{if(seg.startsWith('**')&&seg.endsWith('**'))return <strong key={k}>{seg.slice(2,-2)}</strong>;if(seg.startsWith('`')&&seg.endsWith('`'))return <code key={k}>{seg.slice(1,-1)}</code>;if(seg.startsWith('*')&&seg.endsWith('*'))return <em key={k}>{seg.slice(1,-1)}</em>;return seg}))}

export default function MessageList({messages,welcome,activity,suggestions,onSuggestion}){
 const endRef=useRef(null)
 useEffect(()=>{endRef.current?.scrollIntoView({block:'end'})},[messages,activity])
 return <div className="gcb-messages" role="log" aria-live="polite">{welcome&&<div className="gcb-msg gcb-msg--assistant"><RichText text={welcome}/></div>}{messages.length===0&&suggestions?.length>0&&<div className="gcb-suggestions">{suggestions.map(s=><button key={s} type="button" onClick={()=>onSuggestion(s)}>{s}</button>)}</div>}{messages.map(m=>m.pending&&!m.content?<TypingIndicator key={m.id} label={activity}/>:<div key={m.id} className={`gcb-msg gcb-msg--${m.role}${m.error?' gcb-msg--error':''}`}><RichText text={m.content}/>{m.role==='assistant'&&m.content&&!m.pending&&<button type="button" className="gcb-msg-copy" onClick={()=>navigator.clipboard?.writeText(m.content)} aria-label="Copy message" title="Copy">⧉</button>} </div>)}<div ref={endRef}/></div>
}
