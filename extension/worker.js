const sites={'ChatGPT Web':'https://chatgpt.com/',Gemini:'https://gemini.google.com/app',Qwen:'https://chat.qwen.ai/'}
const store=chrome.storage.session
const hub='http://127.0.0.1:8765/'
importScripts('controls.js')
function valid(name,url){
 const u=new URL(url)
 if(u.origin!==new URL(sites[name]).origin||u.origin+u.pathname!==url)return false
 const prefix={'ChatGPT Web':'c',Gemini:'app',Qwen:'c|chat'}[name]
 return new RegExp('^/(?:'+prefix+')/[A-Za-z0-9_-]+/?$').test(u.pathname)
}
chrome.tabs.onRemoved.addListener(id=>store.remove(String(id)))
async function handle(m,s){
 if(s.frameId!==0||!s.tab)return {}
 if(m.action==='browser'&&s.url.split('#')[0]===hub)return controlTab(m.data)
 if(m.action==='open'&&s.url===hub){
  const {name,id,prompt,sync,url,anchor,direct,project,echo,recover}=m.job
  if(!Object.hasOwn(sites,name)||(!prompt&&!url)||!id||url&&(!sync||!valid(name,url)))return {error:'交接无效'}
  if(recover&&(!url||name!=='Qwen'||prompt||direct||!echo&&!anchor))return {error:"补收请求无效"}
  const tab=await chrome.tabs.create({url:'about:blank',active:false})
  const key=String(tab.id)
  try{
   await store.set({[key]:{name,id,prompt,sync,url,anchor,project,echo,recover,direct:direct===true&&!!sync,from:s.tab.id,expires:Date.now()+1800000}})
   await chrome.tabs.update(tab.id,{url:url||sites[name],active:!direct})
   return {ok:true}
  }catch(e){await chrome.tabs.remove(tab.id);throw e}
 }
 const key=String(s.tab.id)
 const job=(await store.get(key))[key]
 if(!job||new URL(s.url).origin!==new URL(sites[job.name]).origin)return {}
 if(m.action==='issue'&&job.sync){
  return chrome.tabs.sendMessage(job.from,{action:'deliveryIssue',name:job.name,id:job.id,problem:m.problem,request:crypto.randomUUID()})
 }
 if(m.action==='verifyUpload'&&job.name==='Gemini'&&job.sync&&job.prompt&&Date.now()<job.expires){
  return chrome.tabs.sendMessage(job.from,{action:'verifyDelivery',name:job.name,id:job.id,request:crypto.randomUUID()})
 }
 if(m.action==='get'){
  const current=new URL(s.url)
  const returning=['Gemini','Qwen'].includes(job.name)&&!job.url&&job.echo&&!job.prompt&&valid(job.name,current.origin+current.pathname)
  if(!returning&&current.pathname!==new URL(job.url||sites[job.name]).pathname)return {}
  if(Date.now()>job.expires)delete job.prompt
  const direct=job.direct&&!!job.prompt&&job.expires-Date.now()>1740000
  if(job.direct){
   job.direct=false
   await store.set({[key]:job})
  }
  return {project:job.project,recover:job.recover,prompt:job.prompt,name:job.name,sync:job.sync,url:job.url,anchor:job.anchor,echo:job.echo,direct}
 }
 if(m.action==='filled'){
  const verify=m.direct&&!!job.prompt&&job.sync
  delete job.prompt
  job.echo=m.echo
  await store.set({[key]:job})
  if(m.direct){
   if(!verify)return {ok:false}
   return chrome.tabs.sendMessage(job.from,{action:'verifyDelivery',claim:true,name:job.name,id:job.id,request:crypto.randomUUID()})
  }
  return {ok:true}
 }
 if(m.action==='archive'&&job.sync){
  const url=m.url
  if(!valid(job.name,url)||job.url&&job.url!==url)return {error:'未识别或已离开关联会话',stop:true}
  const data={action:'archive',name:job.name,id:job.id,url,events:m.events,anchor:m.anchor,prior:m.prior,request:crypto.randomUUID()}
  const result=await chrome.tabs.sendMessage(job.from,data)
  if(result?.ok){
   job.url=url;job.anchor=m.anchor
   if(m.events.some(item=>item.echo))delete job.echo
   await store.set({[key]:job})
  }
  return result
 }
 if(m.action==='return'&&m.text?.trim()){
  const msg={action:'return',id:job.id,name:job.name,text:m.text}
  const result=await chrome.tabs.sendMessage(job.from,msg)
  if(result?.ok)await store.remove(key)
  return result
 }
 return {}
}
chrome.runtime.onMessage.addListener((m,s,reply)=>{
 handle(m,s).then(reply).catch(()=>reply({error:'连接失败，请保持原 ContextHub 标签页打开并重试'}))
 return true
})
