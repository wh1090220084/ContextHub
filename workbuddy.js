// WorkBuddy desktop only. No account tokens or cloud task endpoints.
const buddyCall=(action,data={})=>api('workbuddy',{...data,action})
let buddyStatusText="本机 WorkBuddy · 直接收发"
const backgroundBuddy=()=>$('#buddyMode').value==='background'
const buddyTimers=new Map(),buddyErrors=new Map()
const buddyTicket=()=>allTasks().find(x=>x.wbRequest)
const buddySources=(task,client=task.platform)=>localSources(task).filter(s=>s.client===client)
const buddyKey=client=>client==='WorkBuddy AI'?'wbAiLocalSession':'wbLocalSession'
const buddyChoice=client=>client==='WorkBuddy AI'?'wbAiDestination':'wbDestination'
function buddyTarget(task){
 const linked=buddySources(task),active=linked.filter(s=>s.active)
 const session=task[buddyKey(task.platform)],choice=task[buddyChoice(task.platform)]
 if(!linked.length)return session?{session,name:'本地原会话'}:null
 if(choice)return active.find(s=>s.id===choice)
 return active.length===1?active[0]:undefined
}
async function chooseBuddy(source){
 if(busy||!source.active||!buddy(source.client)||!buddySources(t,source.client).includes(source))return
 t[buddyChoice(source.client)]=source.id
 t.platform=source.client
 buddyErrors.delete(t)
 render();await save();input.focus()
}
function renderBuddy(){
 const selected=buddy(t.platform)
 $('#buddyBar').hidden=!selected
 if(!selected)return
 const waiting=buddyTicket()
 const problem=buddyErrors.get(t)
 $('#buddySetup').textContent='检查本机连接'
 const destination=buddyTarget(t)
 $('#buddyOpen').hidden=!destination
 $('#buddyOpen').disabled=$('#buddyMode').disabled=$('#buddySetup').disabled=busy||!!waiting
 const fresh=destination===null
 $('#buddyMode').hidden=fresh
 const ready=destination?'续聊 · '+destination.name:destination===undefined?'请在同步管理中选择已启用的原会话':'新项目 · 首次创建需要切换到客户端'
 $('#buddyState').textContent=problem||(waiting===t?(waiting.wbRequest.message?(waiting.wbRequest.client||'WorkBuddy')+' 正在处理 · 后台收取中':'正在确认送达'):waiting?'等待「'+waiting.name+'」的回复':ready)
 $('#buddyStop').hidden=waiting!==t
 $('#buddyRetry').hidden=waiting!==t||!problem
 $('#buddyManual').disabled=busy||!!waiting
 $('#send').disabled=busy||!!waiting||destination===undefined
 $('#send').textContent=waiting?'等待回复…':busy?'发送中…':fresh?'新建并发送':'发送'
 input.placeholder='向 '+t.platform+' 提问，回答将显示在这里…'
 $('#hint').textContent=!fresh&&backgroundBuddy()?'请将目标会话留在其他窗口后面，勿最小化':'前台模式会切换窗口并临时使用剪贴板'
}
async function buddySetup(){
 const info=await buddyCall('status',{client:t.platform,background:!!buddyTarget(t)&&backgroundBuddy(),session:buddyTarget(t)?.session})
 buddyStatusText=info.detail
 renderBuddy()
 toast(info.detail)
}
async function sendBuddy(target,q,plan,transfer=null){
 if(busy||buddyTicket()||failed)return
 const prior=target.messages.length
 const client=target.platform
 busy=true;buddyErrors.delete(target);update()
 let sent=false
 try{
  const destination=buddyTarget(target)
  if(destination===undefined)throw Error('请从同步管理选择要续聊的 WorkBuddy 会话')
  const background=!!destination&&backgroundBuddy()
  if(!destination&&!confirm('将在 '+client+' 前台创建新项目并发送当前上下文，期间会临时使用剪贴板。继续吗？'))return
  const {identity}=await buddyCall('check',{client,background,session:destination?.session})
  if(t!==target||target.platform!==client||input.value.trim()!==q||prior!==target.messages.length||
     (!transfer&&planContext(p,t,q,t.policy).prompt!==plan.prompt))throw Error('任务已变化，请重新发送')
  p.localBuddyId??=crypto.randomUUID()
  target.uid??=crypto.randomUUID()
  if(buddyTarget(target)?.session!==destination?.session)throw Error('关联已变化，请重新发送')
  const req={identity,id:crypto.randomUUID(),at:Date.now(),question:q,transfer:transfer?.id,session:destination?.session,background,client}
  const project={id:p.localBuddyId,name:p.name,task:target.uid,title:target.name}
  target.wbEcho={client,hash:await nativeHash(plan.prompt),expires:req.at+86400000}
  target.wbRequest=req
  await save()
  sent=true
  const result=await buddyCall('send',{...req,prompt:plan.prompt,project})
  if(result.status==='unsent'){
   sent=false
   delete target.wbRequest;delete target.wbEcho
   await save()
   throw Error(result.reason)
  }
  req.message=result.message
  if(transfer)transfer.status='本地已发送 · 等待回答'
  delete req.question
  if(target.wbEcho){target.wbEcho.message=req.message;target.wbEcho.hash=req.message.split(':').at(-1)}
  if(q)target.messages.push({role:'user',source:client,text:q,wbId:req.message})
  if(t===target&&input.value.trim()===q)input.value=''
  if(drafts.get(target)?.trim()===q)drafts.delete(target)
  await save()
  pollBuddy(target)
 }catch(e){
  if(!sent&&target.wbRequest){delete target.wbRequest;delete target.wbEcho}
  const msg=e.message+(sent?' 未确认送达时不会自动重发。':'')
  buddyErrors.set(target,msg);toast(msg)
 }finally{busy=false;render()}
}
function endBuddy(target){
 clearTimeout(buddyTimers.get(target))
 buddyTimers.delete(target);buddyErrors.delete(target)
 delete target.wbRequest
}
async function pollBuddy(target,retry=false){
 const req=target.wbRequest
 if(!req)return
 const client=req.client||'WorkBuddy'
 try{
  const result=await buddyCall(retry?'retry':'poll',{...req,expired:Date.now()-req.at>600000})
  if(target.wbRequest!==req)return
  if(result.status==='unknown')throw Error('未能确认送达，请核对 WorkBuddy，或稍后继续收取')
  if(!req.message){
   req.message=result.message
   if(target.wbEcho){target.wbEcho.message=req.message;target.wbEcho.hash=req.message.split(':').at(-1)}
   if(req.question)target.messages.push({role:'user',source:client,text:req.question,wbId:req.message})
   delete req.question
   await save()
   if(t===target)render()
  }
  if(result.status==='paused')throw Error(result.reason)
  if(result.status==='conflict')throw Error('有其他用户消息插入，已暂停归档，请到 WorkBuddy 核对。')
  if(result.status==='permission')throw Error('请在 WorkBuddy 中处理审批后继续收取。')
  if(result.status==='reply'){
   const text=result.text
   let linked=buddySources(target,client).find(s=>s.session===result.session)
   if(result.session&&!buddySources(target,client).length){
    try{
     const row=(await api('sessions',{client})).find(s=>s.session===result.session)
     if(row){
      const {cursor}=await api('sessions',{client,id:row.id,tail:true})
      if(target.wbRequest!==req)return
      if(!buddySources(target,client).length&&!allTasks().some(a=>a.codex?.[row.id])){
       target.codex??={}
       target.codex[row.id]={...row,cursor,active:true,updated:Date.now()}
       delete target.wbEcho
      }
     }
    }catch{ /* The local session may not yet appear in the catalog. */ }
    if(target.wbRequest!==req)return
    if(!buddySources(target,client).length)target[buddyKey(client)]=result.session
   }
   const transfer=target.transfers?.find(x=>x.id===req.transfer)
   if(transfer)transfer.status='已收到回复'
   if(!target.messages.some(m=>m.wbReply===req.message||m.origin&&m.source===client&&m.text===text&&target.messages.indexOf(m)>target.messages.findIndex(a=>a.wbId===req.message))){
    target.messages.push({role:'assistant',source:client,text,wbReply:req.message})
   }
   endBuddy(target)
   await save()
   if(linked?.active)await pullCodex(target,linked)
   await buddyCall('release',req).catch(()=>{})
   if(t===target)render()
   else{renderBuddy();toast(client+' 已回复「'+target.name+'」')}
   return
  }
  if(Date.now()-req.at>600000)throw Error('已等待十分钟，可继续收取，无需重发')
  buddyTimers.set(target,setTimeout(()=>pollBuddy(target),2200))
 }catch(e){
  if(target.wbRequest===req){buddyErrors.set(target,e.message);renderBuddy()}
  else if(failed)toast(e.message)
 }
}
async function resumeBuddy(){
 $('#buddySetup').onclick=buddySetup
 $('#buddyMode').onchange=()=>{buddyErrors.delete(t);renderBuddy()}
 $('#buddyOpen').onclick=async()=>{
  const session=buddyTarget(t)?.session
  if(!session||busy||buddyTicket())return
  buddyErrors.delete(t)
  const result=await buddyCall('open',{client:t.platform,session})
  renderBuddy();toast(result.detail)
 }
 $('#buddyStop').onclick=async()=>{
  if(busy||!confirm('停止自动收取？已发送的任务仍可能在 WorkBuddy 继续执行。'))return
  const req=t.wbRequest
  endBuddy(t);renderBuddy();await save();await buddyCall('release',req)
 }
 $('#buddyRetry').onclick=async()=>{
  if(!t.wbRequest)return
  buddyErrors.delete(t);t.wbRequest.at=Date.now();renderBuddy();await pollBuddy(t,true)
 }
 const task=buddyTicket()
 if(task)pollBuddy(task)
 renderBuddy()
}
