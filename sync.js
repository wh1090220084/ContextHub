const allTasks=()=>state.projects.flatMap(project=>project.tasks)
const timeLabel=stamp=>stamp?new Date(stamp).toLocaleString():'等待同步'
const problems=new Map()
const running=new Set()
function syncBadge(){
 const sources=[...Object.values(t.codex||{}),...Object.values(t.web||{})]
 const count=sources.filter(item=>item.active).length
 $('#sync').textContent=sources.some(item=>problems.has(item))?'同步异常':count?'同步中 · '+count:'同步管理'
 if(t.web?.[t.platform]?.url)$('#hint').textContent='已关联原生会话 · 同步管理可重开'
}
async function pullCodex(target,source){
 if(buddy(source.client)&&target.wbRequest?.session===source.session&&source.client===(target.wbRequest?.client||'WorkBuddy'))return
 if(running.has(source)||failed)return
 running.add(source)
 try{
  const result=await api('sessions',{id:source.id,cursor:source.cursor,client:source.client})
  if(target.codex[source.id]!==source||!source.active)return
  problems.delete(source)
  if(source.cursor.offset!==result.cursor.offset){
   const additions=await desktopMessages(target,source,result.messages)
   if(target.codex[source.id]!==source||!source.active)return
   target.messages.push(...additions)
   source.cursor=result.cursor
   source.updated=Date.now()
   await save()
   if(target===t&&result.messages.length)render()
  }
 }catch(e){problems.set(source,e.message)}
 finally{running.delete(source);syncBadge();renderClients()}
}
function pollCodex(){
 if(!state||failed)return
 for(const target of allTasks()){
  for(const source of Object.values(target.codex||{})){
   if(source.active)pullCodex(target,source)
  }
 }
}
$('#import').onclick=()=>importClient('Codex')
async function importClient(client,connect=false){
 const target=t
 const rows=await api('sessions',{client})
 if(t!==target)return
 const attached=id=>allTasks().find(item=>item.codex?.[id])
 modal('客户端会话','<div id="clients" class="modes"></div><p>同步用户和助手的文字，不导入工具日志、附件和内部状态。相同目录的会话优先显示。</p><input id="search" placeholder="搜索标题或目录"><select id="sessions" size="7" required></select><small id="location"></small><label><input type="checkbox" checked id="newtask"> 在当前项目新建任务</label><label><input type="checkbox" checked id="follow"> 工作空间打开时每 15 秒同步这条会话</label><label><input type="checkbox" id="tail"> 仅同步今后的消息，跳过已有记录</label>','导入',async()=>{
  const id=$('#sessions').value,row=rows.find(r=>r.id===id)
  const existing=attached(id)
  const follow=$('#follow').checked
  if(existing){
   const entry=existing.codex[id]
   entry.active=true
   await pullCodex(existing,entry)
   entry.active=follow
   const i=state.projects.findIndex(pr=>pr.tasks.includes(existing))
   await select(i,state.projects[i].tasks.indexOf(existing))
   if(problems.has(entry))throw Error(problems.get(entry))
   return
  }
  const tail=$('#tail').checked
  if(tail&&!follow)throw Error('仅同步新消息时，请启用自动同步')
  const {cursor,messages}=await api('sessions',{id,client,tail})
  if(!messages.length&&!follow)throw Error('当前没有可导入的消息')
  const fresh=$('#newtask').checked
  const dest=fresh?task(row.name):t
  // A v0.2 manual import may already contain the original prefix.
  const previous=dest.messages.filter(m=>m.source===client)
  let skip=0
  if(!fresh&&!Object.keys(dest.codex||{}).length&&previous.length){
   for(let i=0;i<previous.length;i++){
    let k=0
    while(previous[i+k]&&messages[k]&&previous[i+k].role===messages[k].role&&previous[i+k].text===messages[k].text)k++
    if(k>=2||k===messages.length||k===previous.length)skip=Math.max(skip,k)
   }
  }
  dest.codex??={}
  const entry={...row,cursor,active:follow,updated:Date.now()}
  const additions=await desktopMessages(dest,entry,messages.slice(skip))
  dest.messages.push(...additions)
  dest.codex[id]=entry
  if(fresh)dest.platform=client==='Codex'?'Codex CLI':client
  if(fresh){p.tasks.unshift(dest);await select(state.i,0)}
  else{render();await save()}
 })
 wideDialog()
 $('#newtask').checked=!connect
 for(const name of ['Codex','WorkBuddy','WorkBuddy AI']){
  const b=actionButton(name,()=>importClient(name,connect))
  b.classList.toggle('active',name===client)
  $('#clients').append(b)
 }
 const list=$('#sessions')
 list.onchange=()=>{
  const row=rows.find(r=>r.id===list.value),owner=attached(list.value)
  $('#location').textContent=row?[row.cwd||'未记录目录',timeLabel(row.modified),row.session].join(' · '):'没有匹配的本地会话'
  $('#newtask').disabled=!!owner
  $('#tail').disabled=!!owner
  $('#ok').disabled=!row
  $('#ok').textContent=owner?'更新原任务':'导入'
 }
 const directories=new Set(p.tasks.flatMap(a=>Object.values(a.codex||{}).map(c=>c.cwd)).filter(Boolean))
 if(p.root)directories.add(p.root)
 const match=r=>r.cwd&&(directories.has(r.cwd)||r.cwd.split(/[\\/]/).at(-1)===p.name)
 rows.sort((a,b)=>Number(!!match(b))-Number(!!match(a))||b.modified-a.modified)
 const filter=()=>{
  list.innerHTML=rows.filter(r=>(r.name+' '+r.cwd+' '+r.session).toLowerCase().includes($('#search').value.toLowerCase())).map(r=>'<option value="'+esc(r.id)+'">'+(attached(r.id)?'已导入 · ':match(r)?'同目录 · ':'')+esc(r.name)+' · '+new Date(r.modified).toLocaleDateString()+'</option>').join('')
  if(list.length)list.selectedIndex=0
  list.onchange()
 }
 $('#search').oninput=filter;filter()
}

$('#sync').onclick=()=>{
 modal('同步管理','<p>只同步已授权的来源。暂停保留记录，解除关联不会删除已有消息。网页同步需要保持两个标签页打开。</p><div id="sources"></div><button type="button" id="connect">＋ 关联客户端会话</button>','完成',()=>{})
 $('#cancel').hidden=true
 dialog.addEventListener('close',()=>$('#cancel').hidden=false,{once:true})
 $('#connect').onclick=()=>{dialog.close();importClient(defaultClient(),true)}
 const refresh=()=>{
  const list=$('#sources')
  list.replaceChildren()
  for(const kind of ['codex','web']){
   for(const [key,source] of Object.entries(t[kind]||{})){
    const web=kind==='web'
    const card=document.createElement('div')
    card.className='source'
    card.innerHTML='<b>'+esc(web?key:(source.client||'Codex')+' · '+source.name)+'</b><small>'+esc(web?source.url||'等待确认发送后识别会话地址':source.cwd||source.id)+'</small><small>'+esc(problems.get(source)||((source.active?'已启用':'已暂停')+' · 上次写入 '+timeLabel(source.updated)))+'</small>'
    function action(title,fn){
     const btn=document.createElement('button')
     btn.type='button';btn.textContent=title
     btn.onclick=async()=>{btn.disabled=true;try{await fn();refresh();syncBadge();renderClients()}catch(e){toast(e.message)}finally{btn.disabled=false}}
     card.append(btn)
    }
    action(source.active?'暂停':'恢复',async()=>{
     source.active=!source.active;await save()
     if(!web&&source.active)await pullCodex(t,source)
    })
    if(web&&source.url)action('打开原会话',async()=>{
     if(!linked)throw Error('请连接新版扩展')
     if(!source.active)throw Error('请先恢复同步')
     await openWeb({name:key,id:source.id,url:source.url,sync:true,anchor:source.anchor})
     dialog.close()
    })
    if(!web&&source.active)action('立即同步',()=>pullCodex(t,source))
    if(!web&&source.client?.startsWith('WorkBuddy'))action('打开客户端',()=>api('launch',{name:source.client}))
    if(!web&&buddy(source.client)&&source.active)action('在原会话续聊',async()=>{dialog.close();await chooseBuddy(source)})
    if(!web&&(!source.client||source.client==='Codex')&&source.active)action('在原会话续聊',()=>resumeCodex(source))
    if(!web&&clientOf(source)==='Codex'&&source.active)action('设为发送目标',async()=>{
     t.codexDestination=source.id
     if(!isCodexChat(t.platform))t.platform='Codex CLI'
     dialog.close();render();await save()
    })
    action('解除关联',async()=>{
     if(!confirm('解除此来源？本地历史将保留。'))return
     delete t[kind][key];problems.delete(source)
     if(t.codexDestination===key)delete t.codexDestination
     if(buddy(source.client)){
      if(t[buddyChoice(source.client)]===key)delete t[buddyChoice(source.client)]
      if(t[buddyKey(source.client)]===source.session)delete t[buddyKey(source.client)]
     }
     if(t.pending===key)t.pending=''
     await save();update()
    })
    list.append(card)
   }
  }
  if(!list.children.length)list.innerHTML='<p>此任务还未关联会话。使用网页交接时勾选「关联并自动归档」即可添加网页来源。</p>'
 }
 refresh()
}

async function digest(s){
 const buf=await crypto.subtle.digest('SHA-256',new TextEncoder().encode(s))
 return Array.from(new Uint8Array(buf),n=>n.toString(16).padStart(2,'0')).join('')
}
function setupSyncPreview(name,q,full){
 const source=t.web?.[name]
 const form=document.createElement('div')
 form.innerHTML='<label><input type="checkbox" id="autoSync"> 关联并自动归档此网页的双方消息</label><small id="mode"></small>'
 $('#autoFill').before(form)
 const check=$('#autoSync')
 check.checked=!!source?.active
 check.disabled=!!source&&!source.active
 const base=JSON.stringify([background(),t.policy||{},t.factEdits||{}])
 const count=t.messages.length
 const delta=source?.url?planContext(p,t,q,t.policy,source):null
 let incremental=false
 function show(){
  const resume=check.checked&&source?.url
  const plan=resume&&incremental?delta:full
  $('#preview').value=plan.prompt
  $('#mode').textContent=check.disabled?'已暂停。请在同步管理恢复。':resume?'将打开原会话 · '+(incremental?'仅补充其他来源的新记录':'重新提供项目资料'):check.checked?'新建关联。仅归档本次发送后识别到的对话。':'本次仅手动回传。'
  $('#fields p').textContent=describePlan(plan)+'。网页可在发送前读取，请核对后发送。'
  $('#autoFill').disabled=plan.over
  $('#autoFill').textContent=resume?'返回并填入':'打开并填入'
  $('#ok').hidden=!!resume
 }
 check.onchange=show
 dialog.addEventListener('close',()=>$('#ok').hidden=false,{once:true})
 show()
 const hash=digest(base)
 hash.then(value=>{if(form.isConnected&&dialog.open){incremental=source?.context===value&&source?.through>0;show()}})
 return async id=>{
  if(!check.checked)return {name,id,prompt:full.prompt}
  const context=await hash
  t.web??={}
  const entry=t.web[name]={...source,id,active:true,preparedContext:context,through:source?.through||0,prepared:count+(q?1:0)}
  return {name,id,prompt:$('#preview').value,url:entry.url,sync:true,anchor:entry.anchor}
 }
}
document.addEventListener('hub:archive',async e=>{
 const {name,id,url,events,anchor,prior,request}=JSON.parse(e.detail)
 const reply=result=>emit('saved:'+request,result)
 const target=allTasks().find(a=>a.web?.[name]?.id===id)
 const source=target?.web[name]
 if(!source||source.url&&source.url!==url)return reply({error:'关联已更换或解除，请从任务重新打开',stop:true})
 if(!source.active)return reply({error:'任务已暂停同步'})
 if(failed)return reply({error:'本地写入失败，请刷新工作空间'})
 if(source.anchor===anchor){await queue;return reply({ok:true})}
 if(source.anchor!==prior)return reply({error:'会话已在另一窗口更新，请重新打开',stop:true})
 if(allTasks().some(a=>a!==target&&a.web?.[name]?.url===url))return reply({error:'此会话已关联其他任务',stop:true})
 for(const item of events){
  if(item.echo){
   if(source.delivery){
    if(source.delivery.question)target.messages.push({role:'user',source:name,text:source.delivery.question,origin:url})
    source.delivery.confirmed=true
    delete source.delivery.problem
   }
   source.through=source.prepared
   source.context=source.preparedContext
   continue
  }
  target.messages.push({role:item.role==='user'?'user':'assistant',source:name,text:item.text,origin:url})
 }
 source.anchor=anchor;source.url=url;source.updated=Date.now()
 if(events.some(m=>m.role==='assistant')){
  if(target.pending===name)target.pending=''
  if(source.delivery?.confirmed&&events.slice(events.findIndex(m=>m.echo)+1).some(m=>m.role==='assistant')){
   const transfer=target.transfers?.find(x=>x.id===source.delivery.transfer)
   if(transfer)transfer.status='已收到回复'
   delete source.delivery
  }
 }
 try{
  await save()
  if(t===target)render()
  reply({ok:true})
 }catch{reply({error:'保存失败，请保留原会话'})}
})
emit('ping')
init().then(()=>{pollCodex();setInterval(pollCodex,15000);resumeBuddy();discoverChannels();setInterval(discoverChannels,60000)})
