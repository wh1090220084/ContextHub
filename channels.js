document.addEventListener('hub:deliveryIssue',async e=>{
 const {name,id,request,problem}=JSON.parse(e.detail)
 const target=allTasks().find(a=>a.web?.[name]?.id===id)
 const delivery=target?.web[name]?.delivery
 if(delivery&&!delivery.confirmed){
  deliveryRuntime.mark(target,id,'unknown')
  delivery.problem=String(problem).slice(0,160)
  if(t===target)renderChannel()
  await save()
 }
 emit('saved:'+request,{ok:true})
})
const isCodexChat=name=>name==='Codex CLI'
const codexStatus=new WeakMap()
function trackCodex(target,request){
 const start=Date.now(),run={}
 codexStatus.set(target,run)
 let reading=false,confirmed=false,latest=''
 const tick=async()=>{
  if(codexStatus.get(target)!==run)return
  const elapsed=Math.floor((Date.now()-start)/1000)
  run.label=(confirmed?'Codex 已接收':'正在等待 Codex')+' · '+elapsed+' 秒'+(latest?' · '+latest:'')
  if(target===t&&isCodexChat(t.platform))renderChannel()
  if(reading)return
  reading=true
  try{
   const page=await api('codex-progress',{request})
   if(page.confirmed){
    if(!confirmed&&deliveryRuntime.mark(target,request,'waiting'))await save()
    confirmed=true
    latest=page.latest.replace(/\s+/g,' ').slice(-120)
   }
  }catch{ /* A progress read must never retry the send. */ }
  finally{reading=false}
 }
 const timer=setInterval(tick,1000)
 tick()
 return problem=>{
  clearInterval(timer)
  if(problem)codexStatus.set(target,{label:problem})
  else codexStatus.delete(target)
 }
}
function codexTarget(task){
 const sources=localSources(task).filter(s=>clientOf(s)==='Codex')
 if(!sources.length)return null
 const active=sources.filter(s=>s.active)
 return task.codexDestination?active.find(s=>s.id===task.codexDestination):active.length===1?active[0]:undefined
}
async function sendCodexChat(target,q,plan,transfer=null){
 const source=codexTarget(target),project=p,name=target.platform
 if(busy||failed)return
 if(source===undefined)return toast('请在同步管理选择已启用的 Codex 会话')
 if(!source&&target.migrationPending)return toast('上次迁移未确认，请先核对并关联已有 Codex 会话')
 if(source&&running.has(source))return toast('会话正在同步，请稍后发送')
 if(source&&!transfer){
  const context=await digest(JSON.stringify([background(),target.policy||{},target.factEdits||{}]))
  if(t!==target||t.platform!==name||input.value.trim()!==q||busy)return
  // Codex already has the original turns, even before the first ContextHub send.
  const through=source.context===context&&source.through>0?source.through:0
  plan=planContext(project,target,q,target.policy,{through,url:source.id,includeBackground:through===0,legacyCodex:!source.client})
 }
 if(plan.over)return $('#budget').click()
 busy=true;update()
 if(source)running.add(source)
 let stop,problem
 try{
  project.localCodexId??=crypto.randomUUID()
  const context=await digest(JSON.stringify([background(),target.policy||{},target.factEdits||{}]))
  const through=target.messages.length+(q?1:0)
  await save()
  if(t!==target||target.platform!==name||source!==codexTarget(target)||input.value.trim()!==q)throw Error('任务已变更，请重新发送')
  const origin=target.codex?.[target.migrationSource]
  const migrationSource=!source||origin?.active&&sameFolder(source.cwd,origin.cwd)?origin:null
  if(target.migrationSource&&!source&&!migrationSource?.active)throw Error('迁移来源已暂停或解除，请核对原项目')
  const request=crypto.randomUUID()
  stop=trackCodex(target,request)
  const result=await deliveryRuntime.generate(target,name,{provider:'Codex',bind:true,request,title:target.name,projectName:project.name,project:project.localCodexId,resume:source?.id,prompt:plan.prompt,migrationSource})
  const binding=source||result.source
  if(source&&result.nativeProject)source.nativeProject=result.nativeProject
  if(binding&&!source){
   target.codex??={}
   target.codex[binding.id]=binding
  }
  if(q)target.messages.push({role:'user',text:q,source:'Codex',origin:binding?.id})
  if(t===target&&input.value.trim()===q)input.value=''
  if(drafts.get(target)?.trim()===q)drafts.delete(target)
  if(binding){
   binding.context=transfer?null:context;binding.through=through
  }
  if(source){
   await rememberDelivery(target,'Codex',plan.prompt,source.id,binding.context,through)
   target.codexEcho={id:source.id,text:result.text,expires:Date.now()+86400000}
  }
  target.messages.push({role:'assistant',source:'Codex',text:result.text,origin:binding?.id})
  if(transfer)transfer.status='已收到回复'
  await save()
  if(source){
   running.delete(source)
   await pullCodex(target,source)
  }
  if(!binding)toast('已收取回答，但未识别到会话编号，请从客户端会话关联')
 }catch(e){problem=e.message;toast(problem)}
 finally{stop?.(problem);if(source)running.delete(source);busy=false;render()}
}
document.addEventListener('hub:verifyDelivery',async e=>{
 const {id,name,request,claim}=JSON.parse(e.detail)
 const matches=state?allTasks().filter(a=>a.web?.[name]?.id===id):[]
 const source=matches[0]?.web[name]
 const valid=()=>!failed&&matches.length===1&&matches[0].web?.[name]===source&&source.id===id&&source.active&&!!source.delivery&&!source.delivery.confirmed
 let ok=valid()
 if(ok&&claim){
  try{
   await api('delivery-claim',{deliveryId:id})
   ok=valid()
  }catch{ok=false}
 }
 emit('saved:'+request,{ok})
})
function renderChannel(){
 const name=t.platform,web=['Gemini','Qwen','ChatGPT Web'].includes(name)
 const source=t.web?.[name],pending=name===qwenDesktop?t.qwenRequest:source?.delivery
 const direct=web&&canFill()&&directExtension&&(name!=='Gemini'||geminiReady)&&(name!=='Qwen'||qwenReady)
 $('#channelManual').hidden=!web&&!isCodexChat(name)&&name!==qwenDesktop
 $('#channelManual').disabled=!!pending||busy
 $('#webRelease').hidden=(!web&&name!==qwenDesktop)||!pending
 $('#qwenOpen').hidden=name!==qwenDesktop
 $('#qwenNew').hidden=name!==qwenDesktop||!t.qwenLast||!!pending
 $('#qwenRecover').hidden=name!=='Qwen'||!pending
 $('#webRelease').disabled=busy
 let label=''
 if(web){
  label=linked?'重新加载 0.6.1 扩展以启用后台发送':'连接 Chrome 扩展即可直接发送'
  $('#hint').textContent=direct?'保留本页和目标网页以自动同步':'点击发送查看扩展设置'
  if(pending)label=pending.problem||(pending.confirmed?'已确认发送 · 等待网页回复':'正在后台发送 · 请保留目标标签页')
  else if(direct){
   label=source&&!source.active?'同步已暂停，请在同步管理恢复':source?.url?'发至关联会话 · 自动补充上下文':'新项目 · 在后台新建网页对话'
   $('#send').textContent=busy?'准备中…':'发送'
   $('#hint').textContent='保留本页和目标网页以自动同步'
  }
  if(pending){$('#send').disabled=true;$('#send').textContent='等待回复…'}
 }else if(name===qwenDesktop){
  label=pending?.problem||(pending?'等待本机 Qwen 回答':t.qwenIssue||(t.qwenLast?'续聊本机 Qwen 任务':'首次发送将查找或新建同名本地项目'))
  $('#hint').textContent='项目：'+p.name+' · 请保持 Qwen 登录和侧栏展开，发送将附带本轮识别码'
  $('#send').disabled=busy||!!pending
  if(pending)$('#send').textContent='等待回复…'
 }else if(isCodexChat(name)){
  const source=codexTarget(t)
  label=source===undefined?'会话已暂停或有多个目标，请在同步管理选择':source?'续聊 · '+source.name+(source.nativeProject?' · 原生项目 '+source.nativeProject.name:''):t.migrationSource?'首次发送将在原目录创建 Codex 会话':'新项目 · 首次发送自动建立本机 Codex 会话'
  $('#hint').textContent='Codex App Server · 只读执行'
  if(codexStatus.has(t))label=codexStatus.get(t).label
  $('#send').disabled=busy||source===undefined
 }else if(name.endsWith(' API')){
  label=keys[provider()]?'本页已配置密钥':'发送前需配置 API 密钥'
  if(name==='自定义 API'&&keys[provider()])label=state.models[provider()]+' · '+keys[provider()].baseUrl
 }
 $('#channelBar').hidden=!label
 $('#channelStatus').textContent=label
}
$('#webRelease').onclick=async()=>{
 if(t.platform===qwenDesktop){
  if(!t.qwenRequest||busy||!confirm('停止等待并恢复问题？已发送的内容无法撤回，请先核对 Qwen。'))return
  endQwen(t,t.qwenRequest,'已停止等待')
  return save()
 }
 const source=t.web?.[t.platform]
 if(!source?.delivery||!confirm('停止本轮归档？已点击的发送无法撤回，请先检查目标网页。'))return
 if(!source.delivery.confirmed&&!input.value)input.value=source.delivery.question
 deliveryRuntime.mark(t,source.id,'stopped')
 delete source.delivery
 source.id=crypto.randomUUID()
 if(!source.url)delete t.web[t.platform]
 update();await save()
}
async function deliverWeb(target,name,q,full,transfer=null){
 const source=target.web?.[name]
 if(busy||failed||source?.delivery)return
 if(name==='Gemini'&&!geminiReady||name==='Qwen'&&!qwenReady)return $('#extension').click()
 if(source&&!source.active)return toast('请先恢复网页同步，或解除关联')
 busy=true;update()
 try{
  const base=JSON.stringify([background(),target.policy||{},target.factEdits||{}])
  const context=await digest(base)
  if(t!==target||name!==t.platform||input.value.trim()!==q||source!==target.web?.[name]||
     JSON.stringify([background(),target.policy||{},target.factEdits||{}])!==base)return toast('任务已变化，请重新发送')
  const delta=!transfer&&source?.url&&source.context===context&&source.through>0
  const plan=delta?planContext(p,target,q,target.policy,source):full
  if(plan.over)return $('#budget').click()
  const id=crypto.randomUUID()
  target.web??={}
  const echo=name==='Qwen'?await digest('user:'+plan.prompt.replace(/\s+/g,'')):undefined
  const entry=target.web[name]={...source,id,active:true,preparedContext:context,
   prepared:target.messages.length,delivery:{echo,question:q,confirmed:false,transfer:transfer?.id}}
  deliveryRuntime.begin(target,name,id)
  await save()
  try{
   await openWeb({name,id,prompt:plan.prompt,project:name==='Qwen'?p.name:undefined,url:entry.url,sync:true,anchor:entry.anchor,direct:true})
   if(t===target&&input.value.trim()===q)input.value=''
   if(drafts.get(target)?.trim()===q)drafts.delete(target)
  }catch(e){
   if(deliveryRuntime.mark(target,id,'unknown'))await save()
   if(entry.delivery)entry.delivery.problem=e.message+'，请核对目标网页后再操作'
   toast(e.message+'，请核对目标网页后再操作')
  }
 }finally{busy=false;render()}
}

const qwenDesktop='Qwen 桌面版'
const qwenTicket=()=>state.projects.flatMap(pr=>pr.tasks).find(a=>a.qwenRequest)
$('#qwenOpen').onclick=()=>api('launch',{name:qwenDesktop})
$('#qwenNew').onclick=()=>{
 if(busy||t.qwenRequest)return
 delete t.qwenLast;delete t.qwenIssue;update();return save()
}
function endQwen(target,r,problem,text){
 const entry=target.transfers?.find(e=>e.id===r.transfer)
 if(entry)entry.status=problem||'已收到回复'
 if(text){
  if(r.question)target.messages.push({role:'user',source:qwenDesktop,text:r.question})
  target.messages.push({role:'assistant',source:qwenDesktop,text})
  target.qwenLast=r.tag
  if(target.pending===qwenDesktop)delete target.pending
 }else if(target===t&&!input.value)input.value=r.question
 else if(target!==t&&!drafts.get(target))drafts.set(target,r.question)
 else if(r.question){
  if(target===t)input.value=r.question+'\n'+input.value
  else drafts.set(target,r.question+'\n'+drafts.get(target))
 }
 target.qwenIssue=problem
 deliveryRuntime.mark(target,r.run,text?'done':problem==='已停止等待'?'stopped':'unsent')
 delete target.qwenRequest
 if(target===t)render()
}
let pollingQwen=false
async function resumeQwen(){
 const target=qwenTicket()
 if(!target||pollingQwen||failed)return
 const r=target.qwenRequest
 if(Date.now()-r.started>900000){
  if(deliveryRuntime.mark(target,r.run,'attention'))await save()
  r.problem='等待已超过 15 分钟，请核对 Qwen 后停止等待并手动录入'
  if(target===t)renderChannel()
  return
 }
 pollingQwen=true
 try{
  const result=await api('qwen',{action:'poll',tag:r.tag})
  if(target.qwenRequest!==r)return
  if(result.text&&result.text===r.candidate){
   endQwen(target,r,'',result.text)
   await save()
  }else{
   r.candidate=result.text||''
   r.problem=result.problem||''
   if(target===t)renderChannel()
  }
 }catch(e){r.problem=e.message;if(target===t)renderChannel()}
 finally{
  pollingQwen=false
  if(qwenTicket())setTimeout(resumeQwen,4000)
 }
}
async function sendQwen(target,question,plan,entry){
 if(busy||failed||target!==t||target.platform!==qwenDesktop||input.value.trim()!==question)return
 if(plan.over)return $('#budget').click()
 if(qwenTicket())return toast('请先完成或停止 Qwen 桌面任务：'+qwenTicket().name)
 const r=target.qwenRequest={run:deliveryRuntime.begin(target,qwenDesktop),project:p.name,started:Date.now(),tag:'[ContextHub '+crypto.randomUUID()+']',question,transfer:entry?.id}
 delete target.qwenIssue
 if(entry)entry.status='等待桌面确认'
 busy=true;input.value='';update()
 try{
  await save()
  if(target!==t||target.platform!==qwenDesktop){
   endQwen(target,r,'任务已切换，未发送')
  }else{
   const result=await api('qwen',{action:'send',deliveryId:r.run,project:r.project,tag:r.tag,previous:target.qwenLast,prompt:plan.prompt})
   if(result.status==='unsent')endQwen(target,r,result.problem)
   else {r.problem=result.problem||'';deliveryRuntime.mark(target,r.run,r.problem?'unknown':'waiting')}
  }
  await save()
 }catch(e){if(deliveryRuntime.mark(target,r.run,'unknown')&&!failed)await save();r.problem='未确认送达，请核对 Qwen，系统不会重发。';toast(e.message)}
 finally{busy=false;render();if(target.qwenRequest)setTimeout(resumeQwen,3000)}
}

$('#qwenRecover').onclick=async()=>{
 if(!qwenReady)return $('#extension').click()
 const target=t,source=target.web?.Qwen,d=source?.delivery
 if(!d||busy||!source.active)return
 const raw=source.url||prompt('请粘贴 Qwen 地址栏的对话网址。只核对本轮并补收回复，不重新发送。')
 if(!raw)return
 const u=new URL(raw.trim()),url=u.origin+u.pathname
 if(u.origin!=='https://chat.qwen.ai'||!/^\/(?:c|chat)\/[\w-]+\/?$/.test(u.pathname))return toast('请输入 chat.qwen.ai 的原对话网址')
 const echo=d.confirmed?undefined:d.echo||await digest('user:'+planContext(p,target,d.question,target.policy).prompt.replace(/\s+/g,''))
 if(t!==target||source.delivery!==d)return
 await openWeb({name:'Qwen',id:source.id,url,sync:true,anchor:source.anchor,echo,recover:true})
 toast('已打开原会话，正在核对并补收回答')
}
