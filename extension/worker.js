const sites={'ChatGPT Web':'https://chatgpt.com/',Gemini:'https://gemini.google.com/app',Qwen:'https://chat.qwen.ai/'}
const store=chrome.storage.session
const hub='http://127.0.0.1:8765/'
chrome.tabs.onRemoved.addListener(id=>store.remove(String(id)))
async function handle(m,s){
 if(s.frameId!==0||!s.tab)return {}
 if(m.action==='open'&&s.url===hub){
  const {name,id,prompt}=m.job
  if(!Object.hasOwn(sites,name)||!prompt||!id)return {error:'交接无效'}
  const tab=await chrome.tabs.create({url:'about:blank',active:false})
  const key=String(tab.id)
  try{
   await store.set({[key]:{name,id,prompt,from:s.tab.id,expires:Date.now()+1800000}})
   await chrome.tabs.update(tab.id,{url:sites[name],active:true})
   return {ok:true}
  }catch(e){await chrome.tabs.remove(tab.id);throw e}
 }
 const key=String(s.tab.id)
 const job=(await store.get(key))[key]
 if(!job||new URL(s.url).origin!==new URL(sites[job.name]).origin)return {}
 if(m.action==='get'){
  if(Date.now()>job.expires||new URL(s.url).pathname!==new URL(sites[job.name]).pathname)delete job.prompt
  return {prompt:job.prompt,name:job.name}
 }
 if(m.action==='filled'){
  delete job.prompt
  await store.set({[key]:job})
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
