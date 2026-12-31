// A portable package contains data only. Never import service definitions, links or executable configuration.
;(()=>{
function download(name,value){
 const a=document.createElement('a')
 a.download=name;a.href=URL.createObjectURL(new Blob([JSON.stringify(value,null,2)],{type:'application/json'}))
 a.click();setTimeout(()=>URL.revokeObjectURL(a.href),3000)
}
function portable(pr,source){
 const str=(s,max=32000000)=>{
  if(typeof s!=='string'||s.length>max)throw Error('任务包字段无效')
  return s
 }
 const name=s=>str(s,600)
 const files=pr.files.map(f=>({name:name(f.name),text:str(f.text)}))
 const messages=source.messages.map(m=>{
  if(!['assistant','user'].includes(m.role))throw Error('任务包包含未知的消息角色')
  return {role:m.role,source:name(m.source||'导入'),text:str(m.text)}
 })
 const refs=(source.refs||[]).map((r,i)=>{
  if(!Number.isSafeInteger(r.number)||r.number<1||r.number>999999)throw Error('引用编号无效')
  return {number:r.number,name:name(r.name),project:name(r.project),text:str(r.text),loc:name(r.loc),kind:'快照',owner:'import',id:'ref-'+i}
 })
 const assists=(source.assists||[]).filter(s=>['skill','result'].includes(s.kind)).map((s,i)=>({
  kind:s.kind,title:name(s.title),text:str(s.text),time:name(s.time||'任务包'),id:'import-'+i
 }))
 const factEdits={}
 for(const [id,e] of Object.entries(source.factEdits||{})){
  if(!/^\d+-\d+$/.test(id))continue
  factEdits[id]={pin:!!e.pin,hidden:!!e.hidden}
  if(e.text!=null)factEdits[id].text=str(e.text,600)
 }
 return {name:name(pr.name),memory:str(pr.memory||''),files,task:{
  name:name(source.name),status:['进行中','暂停','已完成'].includes(source.status)?source.status:'进行中',
  notes:str(source.notes||''),messages,refs,assists,factEdits}}
}
async function exportPackage(){
 const data=portable(p,t)
 const checksum=await digest(JSON.stringify(data))
 download(t.name+'.context.json',{format:'ContextHub.task.1',data,checksum})
}
async function importPackage(file){
 if(!file)return
 if(file.size>32000000)throw Error('文件超过 32 MB')
 const {format,data,checksum}=JSON.parse(await file.text())
 if(format!=='ContextHub.task.1'||await digest(JSON.stringify(data))!==checksum)throw Error('格式错误或内容校验失败，未导入')
 const clean=portable(data,data.task)
 const imported=clean.task
 const id=await digest(JSON.stringify(clean))
 const existing=state.projects.findIndex(pr=>pr.importId===id)
 if(existing>=0){
  if(confirm('此任务包已导入。打开已有副本？')){
   await select(existing,Math.max(0,state.projects[existing].tasks.findIndex(x=>x.packageId===id)))
   dialog.close()
  }
  return
 }
 if(!confirm('将创建独立项目「'+clean.name+'」和任务「'+imported.name+'」，包含 '+imported.messages.length+' 条消息、'+clean.files.length+' 个文件。校验只检查内容变化，请确认来源可信。不会关联原会话或调用模型。'))return
 const item={...task(imported.name),...imported,packageId:id,uid:crypto.randomUUID(),refCounter:Math.max(0,...imported.refs.map(r=>r.number))}
 const pr={name:clean.name+' · 导入',files:clean.files,memory:clean.memory,importId:id,tasks:[item]}
 if(new TextEncoder().encode(JSON.stringify([state,pr])).length>31900000)throw Error('导入后工作空间将超过 32 MB')
 state.projects.unshift(pr);await select(0,0);dialog.close()
}
function related(){
 const tokens=text=>new Set(text.toLowerCase().match(/[a-z0-9_]{3,}|[\u4e00-\u9fff]{2}/g)||[])
 const terms=tokens(t.name+' '+t.notes+' '+input.value)
 const seen=new Set()
 return p.tasks.filter(a=>a!==t).flatMap(a=>factsFor(a).filter(f=>!f.hidden).map(f=>{
  const score=[...tokens(a.name+' '+f.text)].filter(w=>terms.has(w)).length
  return {name:a.name,f,score}
 })).filter(x=>x.score).sort((a,b)=>b.score-a.score).filter(x=>{
  if(seen.has(x.f.text))return false
  seen.add(x.f.text);return true
 }).slice(0,8)
}
function warnings(){
 const rows=factsFor(t).filter(f=>!f.hidden)
 const notes=[]
 const decisions=rows.filter(x=>x.kind==='决策')
 if(decisions.length>1)notes.push('有多条决策，请核对新旧版本：'+decisions.slice(0,4).map(x=>'#'+(x.n+1)+' '+x.text).join(' / '))
 const sources=[...localSources(t),...Object.values(t.web||{})]
 if(sources.some(s=>!s.active||problems.has(s)))notes.push('部分来源暂停或异常，请核对是否还有未同步的消息。')
 if(running.size)notes.push('客户端同步中，请在移交前核对最新记录。')
 if(t.pending)notes.push('还有来自 '+t.pending+' 的待回传回复。')
 return notes
}
function openTransfer(){
 if(busy||failed)return toast('请先等待调用完成或处理未保存的内容')
 const pr=p,source=t
 const policy={...defaults,...t.policy}
 const q=input.value.trim()
 const items=related(),selected=new Set()
 let current
 modal('迁移任务','<div class="handoff"><small id="transferTitle"></small><div class="transferGrid"><label>目标平台<select id="targetPlatform"></select></label><label>迁移范围<select id="transferMode"></select></label></div><label>下一步请求<textarea id="nextRequest" rows="2" maxlength="100000"></textarea></label><div id="transferCounts"></div><div id="transferInfo"></div><div id="suggestions"></div><details><summary>查看实际发送文本</summary><textarea id="transferText" rows="9" readonly></textarea></details><small id="transferChannel"></small><label id="alsoLaunch"><input type="checkbox" id="transferLaunch" checked> 复制后打开目标平台</label><div id="transferExtras"></div><details><summary>本任务最近 30 次迁移</summary><div id="transferHistory"></div></details></div>','继续',async()=>{
  if(source!==t||pr!==p||busy)throw Error('任务已切换，请重新打开')
  const before=current
  refresh()
  if(before.plan.prompt!==current.plan.prompt)throw Error('资料有更新，请核对后再试')
  const {name,question,plan,channel}=current
  if(channel==='qwenDesktop'&&qwenTicket())throw Error('请先完成或停止上轮 Qwen 桌面任务')
  if(channel==='buddy'&&buddyTicket())throw Error('请先等待本轮 WorkBuddy 回答')
  if(channel==='webSend'&&(!directExtension||name==='Gemini'&&!geminiReady||name==='Qwen'&&!qwenReady))throw Error('请先连接 Chrome 扩展 0.5.3，或选择手动交接')
  if(channel==='webSend'&&source.web?.[name]?.delivery)throw Error('请先等待本轮网页回复')
  if(plan.over)throw Error('超出预算，请更换范围或调整迁移设置')
  const provider=name.split(' ')[0]
  if(name.endsWith(' API')&&(!keys[provider]||!state.models[provider]))throw Error('请先在 API 设置中配置 '+provider+' 的模型与密钥')
  if(isDirect(name)&&!confirm('将预览内容发送给 '+name+'，可能产生费用。确认继续？'))return false
  const launch=$('#transferLaunch').checked
  const id=crypto.randomUUID()
  source.uid??=crypto.randomUUID()
  const original=JSON.stringify(snapshotData(source)),ts=Date.now()
  const snap=await api('snapshots',{action:'create',owner:source.uid,title:'迁移前 · '+name,task:snapshotData(source)})
  if(original!==JSON.stringify(snapshotData(source))||source!==t||!dialog.open)throw Error('任务已变化，请重新确认')
  const entry={id,from:source.platform,name,ts,snap,status:'已准备',count:plan.originals.length,total:plan.total,files:plan.fileCount,tokens:plan.tokens}
  if(channel==='copy'){
   await navigator.clipboard.writeText(plan.prompt)
   entry.status='已复制'
   if(buddy(name)){
    await rememberDelivery(source,name,plan.prompt,null,'',source.messages.length+(question?1:0))
    source.outgoing[name].transferId=id
   }
  }
  if(channel==='web'){
   source.links??={};source.links[id]=name
  }
  source.transfers=[entry,...(source.transfers||[])].slice(0,30)
  source.platform=name
  if(['buddy','webSend','codexChat','qwenDesktop'].includes(channel)){
   input.value=question
   dialog.close()
   render()
   await save()
   if(channel==='webSend')await deliverWeb(source,name,question,plan,entry)
   else if(channel==='qwenDesktop')await sendQwen(source,question,plan,entry)
   else if(channel==='codexChat')await sendCodexChat(source,question,plan,entry)
   else await sendBuddy(source,question,plan,entry)
   return false
  }
  if(question)source.messages.push({role:'user',source:name,text:question})
  if(channel!=='direct')source.pending=name
  input.value=''
  busy=true;render()
  try{
   await save()
   if(channel==='web'){
    await openWeb({name,prompt:plan.prompt,id})
    if(entry.status==='已准备')entry.status='已打开网页 · 待回传'
   }else if(channel==='direct'){
    const text=await api('generate',{provider,model:state.models[provider],key:keys[provider],prompt:plan.prompt,messages:[{role:'user',content:plan.prompt}]})
    source.messages.push({role:'assistant',source:name,text});entry.status='已收到回复'
   }else if(launch)await api('launch',{name})
  }catch(e){
   if(channel!=='copy'){entry.status='未确认送达';delete source.links?.[id]}
   throw Error((channel==='copy'?'已复制，打开平台失败。':'迁移前已留快照。')+e.message)
  }finally{
   busy=false;render();if(!failed)await save()
  }
 })
 wideDialog()
 $('#transferTitle').textContent=p.name+' / '+t.name+' · '+t.platform+' · '+t.status
 const target=$('#targetPlatform'),mode=$('#transferMode')
 target.innerHTML=platform.innerHTML;target.value=t.platform
 for(const [key,label] of Object.entries(modes))mode.add(new Option(label,key))
 mode.value=policy.mode
 $('#nextRequest').value=q
 const candidates=$('#suggestions')
 if(items.length){
  const fold=document.createElement('details'),summary=document.createElement('summary')
  summary.textContent='同项目相关记忆 · 仅本次选中后发送'
  fold.append(summary);candidates.append(fold)
  items.forEach((item,i)=>{
   const label=document.createElement('label'),b=document.createElement('input')
   b.type='checkbox';b.onchange=()=>{if(b.checked)selected.add(i);else selected.delete(i);refresh()}
   label.append(b,' '+item.name+' · '+item.f.text);fold.append(label)
  })
 }
 for(const r of source.transfers||[]){
  const line=document.createElement('p')
  line.textContent=timeLabel(r.ts)+' · '+r.from+' → '+r.name+' · '+r.status+' · 原文 '+r.count+'/'+r.total+' · 文件 '+r.files+' · 快照 #'+r.snap
  $('#transferHistory').append(line)
 }
 const manual=document.createElement('label')
 manual.innerHTML='<input type="checkbox" id="transferManual"> 手动交接（复制或仅填入）'
 $('#alsoLaunch').before(manual)
 $('#transferManual').onchange=refresh
 function refresh(){
  const name=target.value,question=$('#nextRequest').value.trim()
  const extra=[...selected].map(i=>items[i]).map(x=>({kind:'result',title:'相关记忆 · '+x.name,time:'本次交接',text:x.f.text}))
  const taskCopy={...source,assists:[...(source.assists||[]),...extra]}
  const plan=planContext(pr,taskCopy,question,{...policy,mode:mode.value})
  manual.hidden=!buddy(name)&&!isWeb(name)&&name!=='ChatGPT'&&name!==qwenDesktop
  const byHand=!manual.hidden&&$('#transferManual').checked
  const channel=byHand?(isWeb(name)&&linked?'web':'copy'):name===qwenDesktop?'qwenDesktop':buddy(name)?'buddy':isWeb(name)?'webSend':isCodexChat(name)?'codexChat':'direct'
  current={name,question,plan,channel}
  $('#transferText').value=plan.prompt
  $('#transferCounts').innerHTML=[['消息原文',plan.originals.length+'/'+plan.total],['文本文件',plan.fileCount+'/'+plan.fileTotal],['知识引用',source.refs?.length||0],['技能与资料',taskCopy.assists.length]].map(([k,n])=>'<div><strong>'+n+'</strong>'+k+'</div>').join('')
  const notices=warnings()
  const included=new Set(plan.originals)
  const gaps=source.messages.flatMap((m,i)=>included.has(i)?[]:['#'+(i+1)+' '+m.source+(i===plan.excerpt?'（节选）':'')])
  if(gaps.length)notices.push('未带完整原文：'+gaps.slice(0,15).join('、')+(gaps.length>15?'…':''))
  if(plan.skipped.length)notices.push('未带文件：'+plan.skipped.join('、'))
  if(mode.value==='custom'&&(!policy.memory||!policy.notes))notices.push('自定义模式排除了项目记忆或任务进度。')
  if(plan.over)notices.unshift('超过预算，请调整范围或导出任务包。')
  $('#transferInfo').textContent='预计 '+fmt(plan.tokens)+' / '+fmt(plan.budget)+' tokens · '+plan.facts+' 条记忆摘录\n'+(notices.join('\n')||'已包含所有消息原文和项目文本文件。')
  $('#transferInfo').classList.toggle('caution',!!notices.length)
  $('#alsoLaunch').hidden=channel!=='copy'
  $('#transferChannel').textContent='先保存任务快照。仅发送预览文本，不上传原始附件或平台内部状态。'+({copy:'请在目标平台粘贴并发送。',web:'扩展会打开新会话并尝试填入，请核对后发送。',direct:'直接调用模型，回复会加入当前任务。'}[channel])
  $('#ok').textContent={copy:'复制并切换',web:'打开并填入',direct:'发送并切换'}[channel]
  if(['buddy','webSend','codexChat','qwenDesktop'].includes(channel)){
   $('#ok').textContent='发送'
   $('#transferChannel').textContent=channel==='qwenDesktop'?'通过本机 Qwen 发送预览文本及本轮随机识别码，请保持目标任务打开以接收回答。':channel==='buddy'?'优先续聊已关联的 '+name+' 会话。无关联时在前台新建项目，自动收取回复。':channel==='webSend'?'在 Chrome 后台续聊或新建网页会话，自动回传回答。':'通过本机 Codex CLI 续聊或新建项目，自动回传回答。'
  }
  $('#ok').disabled=plan.over
 }
 mode.onchange=target.onchange=$('#nextRequest').oninput=refresh
 const extras=$('#transferExtras')
 extras.append(actionButton('导出任务包',exportPackage),actionButton('调整预算',()=>{dialog.close();$('#budget').click()}))
 extras.append(actionButton('使用原会话交接',async()=>{
  const name=target.value
  const web=linked&&source.web?.[name]?.active&&source.web[name].url
  const local=buddy(name)&&localSources(source).some(s=>s.client===name&&s.active)
  if(!web&&!local&&name!=='Codex CLI')throw Error('请先关联该平台的会话')
  if(selected.size||mode.value!==policy.mode)throw Error('原会话使用当前任务迁移设置，请恢复原范围并取消临时记忆')
  const codex=name==='Codex CLI'?localSources(source).filter(s=>clientOf(s)==='Codex'&&s.active):[]
  if(name==='Codex CLI'&&codex.length!==1)throw Error('请从任务概览选择要续聊的 Codex 会话')
  input.value=$('#nextRequest').value;source.platform=name;render();await save();dialog.close()
  if(codex.length)resumeCodex(codex[0]);else sendCurrent(false)
 }))
 refresh()
}
$('#transfer').onclick=openTransfer

$('#safe').onclick=async()=>{
 modal('备份与恢复','<h3>完整工作空间</h3><p>在 data/backups 生成仅当前 Windows 用户可解密的本机备份，包含工作空间、快照、知识库、索引、Agent 与工具数据库。不含凭据、模型文件及外部目录。恢复前会自动备份。</p><div id="backupList"></div><h3>导入任务包</h3><small>导入 .context.json 为独立项目，保留文本、消息与所选资料，排除会话关联、工具授权和执行配置。任务包为明文，请妥善保管。</small><input type="file" id="packageFile" accept=".json"><div id="packageActions"></div>','创建加密备份',async()=>{
  await save()
  const name=await api('backups',{action:'create',rev})
  await list();toast('已备份 · '+name)
  return false
 })
 wideDialog()
 $('#packageActions').append(actionButton('导入为新项目',()=>importPackage($('#packageFile').files[0])),actionButton('导出当前任务包',exportPackage))
 async function list(){
  const rows=await api('backups',{action:'list'})
  const host=$('#backupList')
  if(!host)return
  $('#ok').disabled=!rows.available
  host.replaceChildren()
  if(!rows.available)host.append('请安装 pywin32 后使用加密备份。')
  else if(!rows.items.length)host.append('尚无本机备份')
  for(const item of rows.items.sort((a,b)=>b.at-a.at)){
   const row=document.createElement('div')
   row.className='file'
   row.append(timeLabel(item.at)+' · '+Math.ceil(item.size/1024)+' KB',actionButton('恢复',async()=>{
    if(busy||failed||collabPending()||input.value||[...drafts.values()].some(Boolean))throw Error('请先保存草稿并等待当前任务完成')
    if(!confirm('将用 '+item.name+' 替换当前全部工作空间数据库。请先关闭其他窗口。当前版本将自动备份。确认恢复？'))return
    await queue
    await api('backups',{action:'restore',name:item.name,rev,confirmed:true})
    location.reload()
   }))
   row.title=item.name;host.append(row)
  }
 }
 await list()
}
})()
