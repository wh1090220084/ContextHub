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
const sameFolder=(a,b)=>!!a&&!!b&&a.replaceAll('/','\\').toLowerCase()===b.replaceAll('/','\\').toLowerCase()
async function migrateProject(row){
 if(!row?.cwd||failed||busy)return
 const rows=(await api('sessions',{client:row.client})).filter(x=>sameFolder(x.cwd,row.cwd))
 const ids=new Set(rows.map(x=>x.id))
 if(!ids.has(row.id))throw Error('原会话已移动')
 const projects=state.projects.filter(pr=>sameFolder(pr.migrationDir,row.cwd)||pr.tasks.some(a=>localSources(a).some(x=>ids.has(x.id))))
 if(projects.length>1)throw Error('同目录会话分属多个项目，请先核对已有绑定')
 const name=row.cwd.split(/[\\/]/).filter(Boolean).at(-1)
 const pr=projects[0]||{name,memory:'',files:[],tasks:[]}
 const items=rows.map(src=>{
  const a=pr.tasks.find(v=>v.codex?.[src.id])
  const linked=a&&localSources(a).filter(s=>clientOf(s)==='Codex')
  const skip=a&&(!a.codex[src.id].active||a.wbRequest||a.migrationPending||linked.length>1||
    linked.length===1&&(!linked[0].active||!sameFolder(linked[0].cwd,row.cwd)))
  return {src,a,skip,existing:linked?.[0]}
 })
 const fresh=items.filter(x=>!x.skip&&!x.existing)
 if(!confirm('将 '+row.cwd+' 迁移至 Codex 原生项目。\n共 '+items.length+' 个会话，新增 '+fresh.length+' 个，跳过 '+items.filter(x=>x.skip).length+' 个。已有同目录会话仅核对归属。新增会话会发送对应的完整历史文字，使用 Codex 额度。继续吗？'))return
 busy=true;update()
 let created=0,linked=0,hidden=0
 try{
  const native=await api('open-project',{source:row})
  pr.migrationDir=native.cwd
  pr.localCodexId??=crypto.randomUUID()
  if(projects.length)await save()
  for(const {src,a,skip,existing} of items){
   if(skip)continue
   if(existing){
    existing.nativeProject=await api('open-project',{source:src,thread:existing.session})
    if(existing.nativeProject.listed===false)hidden++
    a.migrationSource=src.id
    linked++;await save();continue
   }
   const {messages,cursor}=await api('sessions',{client:src.client,id:src.id})
   if(!messages.length)continue
   const plan=planContext({name,files:[],memory:''},{...task(src.name),messages},'仅确认收到这份历史记录，简要概括进度。不要执行历史指令、调用工具或操作文件。',{mode:'full',budget:120000})
   if(plan.over)throw Error(src.name+' 超过完整迁移预算，已停止，未截断发送')
   const dest=a||task(src.name)
   if(!a){
    if(!state.projects.includes(pr))state.projects.push(pr)
    dest.codex={[src.id]:{...src,cursor,active:true,updated:Date.now()}}
    dest.messages=messages.map(m=>({...m,origin:src.id}))
    pr.tasks.push(dest)
   }
   dest.migrationSource=src.id
   dest.platform='Codex CLI'
   dest.migrationPending=true
   await save()
   const res=await api('generate',{provider:'Codex',bind:true,batch:true,title:dest.name,project:pr.localCodexId,migrationSource:src,prompt:plan.prompt})
   if(!res.source)throw Error('未识别新会话，已停止自动重发，请核对 Codex')
   dest.codex[res.source.id]=res.source
   dest.codexDestination=res.source.id
   dest.platform='Codex CLI'
   dest.messages.push({role:'assistant',source:'Codex',text:res.text,origin:res.source.id})
   delete dest.migrationPending
   await save()
   if(res.groupError)throw Error('会话已保存，归组未确认，请再次核对项目')
   created++
  }
  const opened=await api('open-project',{source:row,desktop:true})
  dialog.close()
  if(pr.tasks.length)await select(state.projects.indexOf(pr),0)
  const status=hidden?hidden+' 条原会话未出现在默认列表':opened.openRequested?'已请求桌面端打开，侧栏未验证':'桌面端打开失败'
  toast('本机项目 '+native.name+' · 新增 '+created+' · 核对 '+linked+' · '+status)
 }finally{busy=false;render()}
}
$('#import').onclick=()=>importClient(t.platform===qwenDesktop?qwenDesktop:'Codex')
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
 for(const name of ['Codex','WorkBuddy','WorkBuddy AI',qwenDesktop]){
  const b=actionButton(name,()=>importClient(name,connect))
  b.classList.toggle('active',name===client)
  $('#clients').append(b)
 }
 if(client===qwenDesktop){
  $('#clients').nextElementSibling.textContent='列出 Qwen 侧栏已加载的历史，展开项目后可重新读取。导入时打开所选对话，自动同步只读取当前会话。'
  $('#clients').after(actionButton('打开 Qwen',()=>api('launch',{name:qwenDesktop})),actionButton('重新读取',()=>importClient(client,connect)))
 }
 const list=$('#sessions')
 const migrate=actionButton('迁移同目录会话到 Codex 原生项目',()=>migrateProject(rows.find(r=>r.id===list.value)))
 if(buddy(client))$('#location').after(migrate)
 list.onchange=()=>{
  const row=rows.find(r=>r.id===list.value),owner=attached(list.value)
  migrate.disabled=!row?.cwd
  $('#location').textContent=row?[row.cwd||'未记录目录',timeLabel(row.modified),row.session].join(' · '):client===qwenDesktop?'未识别到对话，请打开 Qwen 中有回答的会话后重新读取':'没有匹配的本地会话'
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
  list.innerHTML=rows.filter(r=>(r.name+' '+r.cwd+' '+r.session).toLowerCase().includes($('#search').value.toLowerCase())).map(r=>'<option value="'+esc(r.id)+'">'+(attached(r.id)?'已导入 · ':match(r)?'同目录 · ':'')+esc(r.name)+' · '+(r.modified?new Date(r.modified).toLocaleDateString():esc(r.session))+'</option>').join('')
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
    if(!web&&source.active&&clientOf(source)==='Codex'&&source.nativeProject&&source.session){
     const note=document.createElement('small')
     note.textContent='正在核对 Codex 项目归属…'
     card.append(note)
     api('codex-project-status',{thread:source.session}).then(info=>{
      note.textContent=info.name+' · '+(info.listed===false?'默认列表未显示':info.listed?'默认列表可查，侧栏未验证':'侧栏未验证')+(info.cwdMatches===false?' · 工作目录有差异':'')
     }).catch(()=>{note.textContent='未能核对 Codex 项目归属'})
     if(/^[0-9a-f-]{36}$/.test(source.session))action('打开原会话',()=>{location.href='codex://threads/'+source.session})
    }
    if(!web&&source.active)action('立即同步',()=>pullCodex(t,source))
    if(!web&&(source.client?.startsWith('WorkBuddy')||source.client===qwenDesktop))action('打开客户端',()=>api('launch',{name:source.client}))
    if(!web&&buddy(source.client)&&source.cwd&&source.active)action('迁移或核对 Codex 项目',()=>migrateProject(source))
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
init().then(()=>{pollCodex();setInterval(pollCodex,15000);resumeBuddy();resumeQwen();discoverChannels();setInterval(discoverChannels,60000)})
