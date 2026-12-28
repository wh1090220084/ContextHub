let channels={}
document.addEventListener('hub:deliveryIssue',async e=>{
 const {name,id,request,problem}=JSON.parse(e.detail)
 const target=allTasks().find(a=>a.web?.[name]?.id===id)
 const delivery=target?.web[name]?.delivery
 if(delivery&&!delivery.confirmed){
  delivery.problem=String(problem).slice(0,160)
  if(t===target)renderChannel()
  await save()
 }
 emit('saved:'+request,{ok:true})
})
const isCodexChat=name=>name==='Codex CLI'||name==='ChatGPT'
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
 if(source&&running.has(source))return toast('会话正在同步，请稍后发送')
 if(source&&!transfer){
  const context=await digest(JSON.stringify([background(),target.policy||{},target.factEdits||{}]))
  if(t!==target||t.platform!==name||input.value.trim()!==q||busy)return
  if(source.context===context&&source.through>0)plan=planContext(project,target,q,target.policy,{through:source.through,url:source.id})
 }
 if(plan.over)return $('#budget').click()
 busy=true;update()
 if(source)running.add(source)
 try{
  project.localCodexId??=crypto.randomUUID()
  const context=await digest(JSON.stringify([background(),target.policy||{},target.factEdits||{}]))
  const through=target.messages.length+(q?1:0)
  await save()
  if(t!==target||target.platform!==name||source!==codexTarget(target)||input.value.trim()!==q)throw Error('任务已变更，请重新发送')
  const result=await api('generate',{provider:'Codex',bind:true,project:project.localCodexId,resume:source?.id,prompt:plan.prompt})
  const binding=source||result.source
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
 }catch(e){toast(e.message)}
 finally{if(source)running.delete(source);busy=false;render()}
}
document.addEventListener('hub:verifyDelivery',e=>{
 const {id,name,request}=JSON.parse(e.detail)
 const matches=state?allTasks().filter(a=>a.web?.[name]?.id===id):[]
 const source=matches[0]?.web[name]
 const ok=!failed&&matches.length===1&&source.active&&!!source.delivery&&!source.delivery.confirmed
 emit('saved:'+request,{ok})
})
async function discoverChannels(){
 try{channels=await api('channels');renderChannel()}catch{ /* Discovery is optional. */ }
}
function renderChannel(){
 const name=t.platform,web=['Gemini','Qwen','ChatGPT Web'].includes(name)
 const source=t.web?.[name],pending=source?.delivery
 const direct=web&&canFill()&&directExtension
 const channel=channels[name]
 $('#channelManual').hidden=!web&&name!=='ChatGPT'
 $('#channelManual').disabled=!!pending||busy
 $('#webRelease').hidden=!web||!pending
 let label=''
 if(web){
  label=linked?'重新加载 0.5.0 扩展以启用后台发送':'连接 Chrome 扩展即可直接发送'
  $('#hint').textContent=direct?'保留本页和目标网页以自动同步':'点击发送查看扩展设置'
  if(pending)label=pending.problem||(pending.confirmed?'已确认发送 · 等待网页回复':'正在后台发送 · 请保留目标标签页')
  else if(direct){
   label=source&&!source.active?'同步已暂停，请在同步管理恢复':source?.url?'发至关联会话 · 自动补充上下文':'新项目 · 在后台新建网页对话'
   $('#send').textContent=busy?'准备中…':'发送'
   $('#hint').textContent='保留本页和目标网页以自动同步'
  }
  if(pending){$('#send').disabled=true;$('#send').textContent='等待回复…'}
 }else if(isCodexChat(name)){
  const source=codexTarget(t)
  label=source===undefined?'会话已暂停或有多个目标，请在同步管理选择':source?'续聊 · '+source.name:'新项目 · 首次发送自动建立本机 Codex 会话'
  $('#hint').textContent='本机 Codex CLI · 只读执行'
  $('#send').disabled=busy||source===undefined
 }else if(name.endsWith(' API')){
  label=keys[provider()]?'本页已配置密钥':'发送前需配置 API 密钥'
 }else if(channel){
  label=channel.running?'客户端正在运行':channel.installed?'已安装 · 未检测到运行进程':'未检测到客户端'
  if(name==='Codex CLI')label=channel.installed?'已找到 Codex CLI':'未找到 codex.cmd'
  if(name==='WorkBuddy')label+=' · 使用桌面端登录状态'
 }
 $('#channelBar').hidden=!label
 $('#channelStatus').textContent=label
}
$('#webRelease').onclick=async()=>{
 const source=t.web?.[t.platform]
 if(!source?.delivery||!confirm('停止本轮归档？已点击的发送无法撤回，请先检查目标网页。'))return
 if(!source.delivery.confirmed&&!input.value)input.value=source.delivery.question
 delete source.delivery
 source.id=crypto.randomUUID()
 if(!source.url)delete t.web[t.platform]
 update();await save()
}
async function deliverWeb(target,name,q,full,transfer=null){
 const source=target.web?.[name]
 if(busy||failed||source?.delivery)return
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
  const entry=target.web[name]={...source,id,active:true,preparedContext:context,
   prepared:target.messages.length,delivery:{question:q,confirmed:false,transfer:transfer?.id}}
  await save()
  try{
   await openWeb({name,id,prompt:plan.prompt,url:entry.url,sync:true,anchor:entry.anchor,direct:true})
   if(t===target&&input.value.trim()===q)input.value=''
   if(drafts.get(target)?.trim()===q)drafts.delete(target)
  }catch(e){
   if(entry.delivery)entry.delivery.problem=e.message+'，请核对目标网页后再操作'
   toast(e.message+'，请核对目标网页后再操作')
  }
 }finally{busy=false;render()}
}
