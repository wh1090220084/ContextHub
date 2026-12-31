const buddy=name=>name==='WorkBuddy'||name==='WorkBuddy AI'
const defaultClient=()=>buddy(t.platform)||t.platform===qwenDesktop?t.platform:'Codex'
const clientOf=source=>source.client||'Codex'
const localSources=task=>Object.values(task.codex||{})
const nativeHash=text=>digest(text.replace(/\r\n/g,'\n').trim())

// Compare only the exact outbound payload. A different user turn is preserved.
async function desktopMessages(target,source,rows){
 const output=[]
 for(const m of rows){
  if(clientOf(source)===(target.wbEcho?.client||'WorkBuddy')&&target.wbEcho?.expires>Date.now()){
   const echo=target.wbEcho
   if(m.role==='user'&&!echo.source&&await nativeHash(m.text)===echo.hash){
    echo.source=source.id
    continue
   }
   if(echo.source===source.id){
    delete target.wbEcho
    if(m.role==='assistant'&&target.messages.some(a=>a.wbReply===echo.message&&a.text===m.text))continue
   }
  }
  if(m.role==='user'){
   if(source.received&&target.codexEcho?.id===source.id){
    delete target.codexEcho
    source.received=false
   }
   const ticket=target.outgoing?.[clientOf(source)]
   if(ticket&&(!ticket.id||ticket.id===source.id)&&ticket.expires>Date.now()&&await nativeHash(m.text)===ticket.hash){
    delete target.outgoing[clientOf(source)]
    source.through=ticket.through
    source.context=ticket.context
    source.transferId=ticket.transferId
    source.received=true
    continue
   }
  }
  if(m.role==='assistant'&&clientOf(source)==='Codex'&&m.text.startsWith('::browser-complete{'))continue
  if(m.role==='assistant'&&source.received){
   if(target.codexEcho?.id===source.id&&target.codexEcho.expires>Date.now()){
    // The CLI already saved the final answer. Intermediate updates belong to the live status.
    if(target.codexEcho.text.trim()===m.text.trim()){
     delete target.codexEcho
     source.received=false
    }
    continue
   }
   const transfer=target.transfers?.find(x=>x.id===source.transferId)
   if(transfer)transfer.status='已收到回复'
   delete source.transferId
   if(target.pending===clientOf(source))target.pending=''
   source.received=false
  }
  if(m.role==='assistant'&&m.text.trim()===target.lastReply?.trim())delete target.lastReply
  output.push({...m,origin:source.id})
 }
 return output
}
async function rememberDelivery(target,client,content,id,context,through){
 target.outgoing??={}
 target.outgoing[client]={hash:await nativeHash(content),expires:Date.now()+86400000,id,context,through}
}

function buddyPreview(name,question,full){
 const active=localSources(t).filter(s=>s.client===name&&s.active)
 const chooser=document.createElement('select')
 chooser.id='destination'
 chooser.add(new Option('新会话 · 按当前模式交接',''))
 for(const source of active)chooser.add(new Option(source.name+' · '+source.session.slice(0,8),source.id))
 if(active.length===1)chooser.selectedIndex=1
 $('#preview').before(chooser)
 const base=digest(JSON.stringify([background(),t.policy||{},t.factEdits||{}]))
 const target=t,project=p,count=t.messages.length
 let current={plan:full}
 async function refresh(){
  const context=await base
  if(!chooser.isConnected||!dialog.open)return
  const source=active.find(s=>s.id===chooser.value)
  const delta=source?.through&&source.context===context
  const plan=delta?planContext(project,target,question,target.policy,{through:source.through,url:source.id}):full
  current={plan,id:source?.id,context,through:count+(question?1:0)}
  $('#preview').value=plan.prompt
  $('#fields p').textContent=describePlan(plan)+'。'+(source?(delta?'仅补充新增记录。':'')+'请在客户端自行选择上方指定会话并粘贴发送。':'粘贴发送后，可在「客户端会话」中关联目标记录。')
  $('#ok').disabled=plan.over
 }
 chooser.onchange=refresh
 refresh()
 return ()=>{
  if(current.plan.over||current.id!==(chooser.value||undefined)||target.messages.length!==count)throw Error('任务或目标已更新，请重新预览')
  return current
 }
}

function renderBudget(plan){
 $('#railBudget').textContent=modes[plan.mode]+' · 约 '+fmt(plan.tokens)+' / '+fmt(plan.budget)
 $('#meter').max=plan.budget
 $('#meter').value=plan.tokens
 $('#meter').classList.toggle('warn',plan.over)
 $('#railCounts').textContent=plan.count+' 条原文 · '+plan.facts+' 条摘录 · '+plan.fileCount+' 个文件'
}
function renderClients(){
 const name=t.platform
 $('#lastReply').hidden=!t.lastReply
 $('#railName').textContent=name
 $('#railMemory').textContent='共享资料 · '+p.files.length+' 个文件'
 const entries=localSources(t)
 const sources=$('#connections')
 sources.replaceChildren()
 $('#railInfo').textContent=buddy(name)?'通过本机 '+name+' 发送，回答从本地会话记录读取。':
 isCodexChat(name)?'通过本机 Codex CLI 只读执行，优先续聊已关联的 Codex 会话。':
 name===qwenDesktop?'使用本机 Qwen 桌面端收发。':name.endsWith(' API')?'通过 API 发送，使用服务商额度。':directExtension?'网页后台发送 · 自动归档':'请连接新版 Chrome 扩展'
 $('#openClient').hidden=!(buddy(name)||isCodexChat(name))
 for(const source of entries){
  const card=document.createElement('div')
  card.className='connection'
  const btn=actionButton(clientOf(source)+' · '+(problems.has(source)?'异常':source.active?'已启用':'暂停'),()=>$('#sync').click())
  btn.className=source.active&&!problems.has(source)?'online':''
  const label=document.createElement('small')
  label.textContent=source.name
  label.title=source.name
  card.append(btn,label)
  if(clientOf(source)==='Codex'&&source.active)card.append(actionButton('设为发送目标',()=>chooseCodex(source)))
  if(buddy(clientOf(source))&&source.active)card.append(actionButton('续聊 '+clientOf(source)+' ↗',()=>chooseBuddy(source)))
  else if(buddy(clientOf(source)))card.append(actionButton('切换到此平台',()=>{
   platform.value=clientOf(source);platform.onchange()
  }))
  sources.append(card)
 }
 for(const [key,s] of Object.entries(t.web||{})){
  const el=actionButton(key+' · '+(s.active?s.url?'已关联':'待发送':'暂停'),()=>$('#sync').click())
  if(s.active)el.className='online'
  sources.append(el)
 }
 if(!sources.children.length)sources.textContent='暂无关联会话'
}
async function chooseCodex(source){
 if(busy||failed||running.has(source))throw Error('请等待当前操作完成')
 const target=t
 await pullCodex(target,source)
 if(target!==t||!source.active||target.codex?.[source.id]!==source)return
 if(problems.has(source))throw Error(problems.get(source))
 target.codexDestination=source.id
 target.platform='Codex CLI'
 dialog.close()
 render()
 await save()
 input.focus()
}

$('#openClient').onclick=()=>api('launch',{name:t.platform})
$('#menu').onclick=()=>document.body.classList.toggle('flipNav')
$('#toggleRail').onclick=()=>document.body.classList.toggle('flipRail')
$('#closeRail').onclick=$('#toggleRail').onclick
$('#lastReply').onclick=()=>{
 modal('Codex 暂存回复','<textarea id="temporary" rows="14" readonly></textarea><small>此回复可能尚未出现在会话文件中，不会重复写入聊天记录。</small>','清除暂存',()=>{delete t.lastReply;update();return save()})
 $('#temporary').value=t.lastReply
}
