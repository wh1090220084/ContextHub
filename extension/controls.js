// Only the tab granted with the toolbar action is addressable. Never accept
// arbitrary code, selectors or URLs from either the model or the host page.
async function revokeTab(){
 const grant=(await store.get('controlGrant')).controlGrant
 await store.remove('controlGrant')
 if(grant)await chrome.action.setBadgeText({text:'',tabId:grant.id}).catch(()=>{})
}
chrome.action.onClicked.addListener(async tab=>{
 const old=(await store.get('controlGrant')).controlGrant
 await revokeTab()
 if(old?.id===tab.id&&old.until>Date.now()||!/^https?:/.test(tab.url)||tab.url.startsWith(hub))return
 await store.set({controlGrant:{id:tab.id,origin:new URL(tab.url).origin,until:Date.now()+600000}})
 await chrome.action.setBadgeText({text:'ON',tabId:tab.id})
})
chrome.tabs.onRemoved.addListener(async id=>{
 if((await store.get('controlGrant')).controlGrant?.id===id)await revokeTab()
})
function pageControls(action,origin,ticket,index,text){
 if(location.origin!==origin)return {error:'网页地址已变化，请重新授权'}
 const targets=[]
 for(const item of document.querySelectorAll('a[href],button,input,textarea,[role="button"],[role="tab"]')){
  if(targets.length>=100)break
  if(item.disabled||!item.getClientRects().length||item.closest('[hidden],[inert],[aria-hidden=true]')||getComputedStyle(item).visibility!=='visible')continue
  const fill=item.matches('input,textarea')
  if(fill&&(!['text','search','textarea'].includes(item.type)||item.readOnly||/password|one-time-code|cc-/i.test(item.autocomplete)))continue
  const name=(item.getAttribute('aria-label')||item.placeholder||item.innerText||item.title||'').trim().slice(0,120)
  if(!name&&!fill)continue
  targets.push({item,name,op:fill?'fill':'click',kind:item.tagName,href:item.getAttribute('href')})
 }
 if(action==='inspect'){
  globalThis.hubObservation={ticket,targets,url:location.href}
  return {ticket,rows:targets.map(({name,op,kind},id)=>({id,name,op,kind}))}
 }
 const old=globalThis.hubObservation
 delete globalThis.hubObservation
 const now=targets[index],before=old?.targets[index]
 if(action!=='execute'||!now||!before||old.ticket!==ticket||old.url!==location.href||
  ['item','name','op','href'].some(k=>now[k]!==before[k]))return {error:'页面已变化，请重新读取'}
 if(now.op==='click')now.item.click()
 else{
  if(typeof text!=='string'||text.length>2000)return {error:'文本过长'}
  const proto=now.kind==='INPUT'?HTMLInputElement.prototype:HTMLTextAreaElement.prototype
  Object.getOwnPropertyDescriptor(proto,'value').set.call(now.item,text)
  now.item.dispatchEvent(new Event('input',{bubbles:true}))
  now.item.dispatchEvent(new Event('change',{bubbles:true}))
 }
 return {submitted:true}
}
async function controlTab(data){
 const grant=(await store.get('controlGrant')).controlGrant
 if(!grant||grant.until<=Date.now())return {error:'请点击目标网页的 ContextHub 扩展图标授权 10 分钟'}
 if(data.action==='windows')return [{title:grant.origin,pid:grant.id,browser:true}]
 if(data.action==='discard')return {}
 if(data.target?.pid!==grant.id||data.target.title!==grant.origin)return {error:'请刷新窗口列表'}
 const execute=data.action==='execute'
 if(execute&&(data.confirmed!==true||!Number.isInteger(data.id)||!grant.ticket||grant.ticket!==data.ticket||
   grant.created+180000<Date.now()))return {error:'确认已过期'}
 if(!execute&&data.action!=='inspect')return {error:'不支持的操作'}
 const ticket=execute?data.ticket:crypto.randomUUID()
 const target={tabId:grant.id}
 if(execute){
  target.documentIds=[grant.documentId]
  const current=(await store.get('controlGrant')).controlGrant
  if(current?.ticket!==grant.ticket)return {error:'授权已变化'}
 }
 const [frame]=await chrome.scripting.executeScript({target,func:pageControls,args:[data.action,grant.origin,ticket,data.id??null,data.value??'']})
 if(!execute&&frame.result?.rows){
  const current=(await store.get('controlGrant')).controlGrant
  if(current?.id!==grant.id||current.until!==grant.until)return {error:'授权已变化'}
  await store.set({controlGrant:{...grant,ticket,created:Date.now(),documentId:frame.documentId}})
 }
 return frame.result
}
