const indexCall=(action,options)=>api('index',{action,...options})
const indexStatus=new Map()
const indexing=new Set()
function libraryBadge(){
 const status=indexStatus.get(p.root)
 $('#library').textContent='▱　项目目录'+(p.root?' · '+(status?.error?'异常':indexing.has(p.root)?'索引中':(status?.count??p.indexCount??0)+' 个文件'):'')
}
async function refreshRoot(project,force=false){
 const {root,exclude}=project
 if(!root||indexing.has(root))return
 indexing.add(root);libraryBadge()
 try{
  const result=await indexCall('refresh',{root,exclude,force})
  indexStatus.set(root,{...result,time:new Date().toLocaleTimeString()})
 }catch(error){indexStatus.set(root,{error:error.message})}
 finally{indexing.delete(root);libraryBadge()}
}
setInterval(()=>{if(p?.root&&!dialog.open)refreshRoot(p)},60000)
function actionButton(text,fn){
 const el=document.createElement('button')
 el.type='button';el.textContent=text
 el.onclick=async()=>{el.disabled=true;try{await fn()}catch(e){toast(e.message)}finally{el.disabled=false}}
 return el
}
function showFile(root,path,diff=false){
 const owner=state.projects.find(pr=>pr.root===root)
 if(!owner)throw Error('该目录已解除关联')
 const key=diff?'Git 差异 · '+path:path
 modal(key,'<small id="fileOwner"></small><textarea readonly rows="17" id="code"></textarea><small>加入后，文件快照将由该项目所有任务共享，并可能在交接和模型调用时发送。请先检查敏感内容。</small>','加入共享上下文',async()=>{
  if(!loaded)throw Error('文件内容尚未加载')
  const existing=owner.files.find(f=>f.name===key)
  if(existing&&!confirm('项目内已有同名文件，是否更新其内容？'))return false
  const file={name:key,text:$('#code').value}
  if(existing)Object.assign(existing,file)
  else owner.files.push(file)
  update();await save()
 })
 wideDialog()
 let loaded=false
 const area=$('#code')
 area.value='加载中…'
 $('#fileOwner').textContent=owner.name+' · '+root
 $('#cancel').textContent='返回'
 $('#cancel').onclick=()=>{
  dialog.close()
  if(owner===p)setTimeout(()=>openLibrary(diff?'git':'files'),0)
 }
 dialog.addEventListener('close',()=>{$('#cancel').textContent='取消';$('#cancel').onclick=()=>dialog.close()},{once:true})
 const load=diff?indexCall('git',{root,path}).then(r=>r.diff):indexCall('read',{root,path})
 load.then(text=>{area.value=text||'';loaded=!!text}).catch(err=>{area.value=err.message})
}
function openLibrary(view=p.root?'suggest':'bind'){
 const project=p
 modal('项目目录 · '+project.name,'<div class="modes" id="views"></div><div id="panel"></div>','完成',()=>{})
 wideDialog()
 const wrap=$('#panel')
 let version=0
 async function show(key){
  const versionNow=++version
  const root=project.root
  $('#error').textContent=''
  $('#views').replaceChildren()
  for(const [kind,title] of Object.entries({suggest:'相关文件',files:'浏览索引',git:'Git 变更',bind:'目录设置'})){
   const button=actionButton(title,()=>show(kind))
   button.disabled=!root&&kind!=='bind'
   button.classList.toggle('active',kind===key)
   $('#views').append(button)
  }
  if(key==='bind'){
   wrap.innerHTML='<label>本地项目绝对路径<input id="rootPath" placeholder="D:\\研究项目\\WFUSE"></label><label>额外排除规则 · 每行一个文件名、目录名或通配符<textarea id="exclude" rows="3" placeholder="private&#10;*.log"></textarea></label><p>源码和配置正文会保存在本机索引库。跳过隐藏项、常见密钥文件、大型文件、数据集及 Git 忽略项。仅关联可信项目。每个目录只能关联一个项目。</p>'
   $('#rootPath').value=project.root||''
   $('#exclude').value=project.exclude||''
   $('#rootPath').disabled=!!root
   const bind=actionButton(root?'重建索引':'关联并索引',async()=>{
    const raw=$('#rootPath').value.trim().replace(/^"|"$/g,'')
    const exclude=$('#exclude').value
    if(state.projects.some(pr=>pr!==project&&pr.root&&pr.root.toLowerCase()===raw.toLowerCase()))throw Error('目录已绑定到其他项目')
    bind.textContent='正在索引…'
    try{
     const result=await indexCall('refresh',{root:raw,exclude,force:true,occupied:state.projects.filter(pr=>pr!==project&&pr.root).map(pr=>pr.root)})
     project.root=result.root;project.exclude=exclude;project.indexCount=result.count
     indexStatus.set(project.root,{...result,time:new Date().toLocaleTimeString()})
     libraryBadge();await save()
     if(wrap.isConnected)await show('files')
    }finally{bind.textContent='重建索引'}
   })
   bind.className='primary';wrap.append(bind)
   if(root)wrap.append(actionButton('解除目录关联',async()=>{
    if(!confirm('移除本机文件索引？不会删除源文件，已加入的共享快照仍将保留。'))return
    await indexCall('clear',{root})
    delete project.root;delete project.indexCount;delete project.exclude
    indexStatus.delete(root);libraryBadge();await save();await show('bind')
   }))
   return
  }
  wrap.innerHTML='<p>正在读取项目…</p>'
  if(key==='git'){
   const result=await indexCall('git',{root})
   if(versionNow!==version)return
   if(!result.repo){wrap.textContent='此目录没有可读取的 Git 仓库。';return}
   wrap.innerHTML='<div class="source"><b></b><pre></pre></div><p>仅显示索引内的已修改、新增和暂存文件。点击查看差异，最多显示前 10 万字符。</p>'
   wrap.querySelector('b').textContent=result.branch+' · '+(result.head||'暂无提交')
   wrap.querySelector('pre').textContent=result.log
   wrap.querySelector('.source').append(actionButton('加入版本信息',async()=>{
    if(!confirm('将上方分支、提交号和最近提交标题加入项目共享上下文？'))return
    const snapshot={name:'Git 版本信息.txt',text:[result.branch,result.head,result.log].join('\n')}
    const previous=project.files.find(f=>f.name===snapshot.name)
    if(previous)Object.assign(previous,snapshot)
    else project.files.push(snapshot)
    update();await save();dialog.close()
   }))
   if(!result.changes.length)wrap.append('未发现索引内变更')
   for(const item of result.changes){
    const button=actionButton(item.status+'　'+item.path,()=>showFile(root,item.path,item.status!=='??'))
    button.className='hit';wrap.append(button)
   }
   return
  }
  const status=indexStatus.get(root)
  wrap.innerHTML='<div class="bar"><small></small></div><input id="fileQuery" placeholder="搜索文件名或正文"><div id="results"></div>'
  wrap.querySelector('small').textContent=status?.error||((status?.count??project.indexCount)+' 个文件 · '+(status?.time?'上次检查 '+status.time:'本地索引')+' · 每分钟检查')
  wrap.querySelector('.bar').append(actionButton('立即刷新',async()=>{await refreshRoot(project);await show(key)}))
  const field=$('#fileQuery'),out=$('#results')
  if(key==='suggest')field.value=[t.name,input.value,t.notes].join(' ').trim().slice(0,200)
  let seq=0
  async function run(){
   const n=++seq
   const rows=await indexCall('search',{roots:[root],q:field.value,suggest:key==='suggest'})
   if(seq!==n||versionNow!==version)return
   out.replaceChildren()
   if(!rows.length)out.textContent='没有匹配内容，试试更短的关键词。'
   for(const row of rows)out.append(fileHit(row))
  }
  field.oninput=debounce(run)
  await run()
 }
 show(view).catch(e=>toast(e.message))
}
function debounce(fn){
 let timeout
 return ()=>{clearTimeout(timeout);timeout=setTimeout(()=>fn().catch(e=>toast(e.message)),220)}
}
function hit(title,detail,open){
 const el=actionButton(title,open)
 el.className='hit'
 const small=document.createElement('small')
 small.textContent=detail;el.append(small)
 return el
}
function fileHit(row){
 const pr=state.projects.find(item=>item.root===row.root)
 return hit(row.path,(pr?.name||'')+(row.snippet?' · L'+row.line+'　'+row.snippet:''),()=>showFile(row.root,row.path))
}
$('#library').onclick=()=>openLibrary()
$('#searchAll').onclick=()=>{
 modal('全局搜索','<input id="globalQuery" placeholder="搜索项目、消息、任务记忆和文件" maxlength="200"><select id="scope"><option>全部</option><option>对话</option><option>记忆</option><option>文件</option></select><div id="hits"></div>','关闭',()=>{})
 wideDialog()
 const field=$('#globalQuery'),out=$('#hits'),scope=$('#scope')
 let seq=0
 async function run(){
  const n=++seq,q=field.value.trim().toLowerCase()
  out.replaceChildren()
  if(!q)return
  const kind=scope.value
  let count=0
  function match(type,text,i,j,k=-1){
   if(!text||count>=100||kind!=='全部'&&kind!==type)return
   const pos=text.toLowerCase().indexOf(q)
   if(pos<0)return
   const pr=state.projects[i],target=pr.tasks[j]
   count++
   out.append(hit(type+' · '+pr.name+' / '+target.name,text.slice(Math.max(0,pos-45),pos+120),async()=>{
    dialog.close()
    await select(i,j)
    if(k>=0){
     const el=area.querySelectorAll('article')[k]
     el?.scrollIntoView({block:'center'})
     el?.animate([{background:'#bde8d8'},{background:'transparent'}],1600)
    }else if(type==='记忆')$('#context').click()
    else if(type==='文件')$('#context').click()
   }))
  }
  state.projects.forEach((pr,i)=>{
   match('项目',pr.name,i,0)
   match('记忆',pr.memory,i,0)
   pr.files.forEach(f=>match('文件',f.name+'\n'+f.text,i,0))
   pr.tasks.forEach((task,j)=>{
    match('项目',task.name,i,j)
    match('记忆',task.notes,i,j)
    factsFor(task).filter(f=>!f.hidden).forEach(f=>match('记忆',f.text,i,j,f.n))
    task.messages.forEach((m,k)=>match('对话',m.text,i,j,k))
   })
  })
  const roots=state.projects.map(pr=>pr.root).filter(Boolean)
  if(roots.length&&['全部','文件'].includes(kind)){
   const files=await indexCall('search',{roots,q})
   if(seq!==n)return
   files.forEach(f=>out.append(fileHit(f)))
  }
  if(!out.children.length)out.textContent='未找到相关内容'
 }
 field.oninput=debounce(run);scope.onchange=run;field.focus()
}
document.addEventListener('keydown',e=>{
 if(e.ctrlKey&&e.key.toLowerCase()==='k'&&!dialog.open&&!$('#studio').open){e.preventDefault();$('#searchAll').click()}
})

function snapshotData(task){
 const {name,status,platform,notes,messages,policy,factEdits,refs,refCounter,rag,pastRefs,assists,toolCounter}=task
 return structuredClone({name,status,platform,notes,messages,policy,factEdits,refs,refCounter,rag,pastRefs,assists,toolCounter})
}
$('#snapshots').onclick=async()=>{
 if(busy)return toast('请等待当前模型回复完成')
 const target=t,project=p
 target.uid??=crypto.randomUUID()
 const owner=target.uid
 const call=(action,extra)=>api('snapshots',{owner,action,...extra})
 modal('任务快照','<p>保存任务消息、进度、记忆编辑和迁移设置。项目共享资料仍使用当前版本。恢复前自动备份，恢复或分叉后需重新关联同步来源。不会修改项目文件。</p><input id="snapName" maxlength="120" placeholder="快照名称，例如：消融实验前"><div id="history"></div>','创建快照',async()=>{
  await save()
  await call('create',{title:$('#snapName').value.trim()||target.name,task:snapshotData(target)})
  $('#snapName').value=''
  await list()
  return false
 })
 wideDialog()
 const history=$('#history')
 async function list(){
  const rows=await call('list')
  history.replaceChildren()
  for(const row of rows){
   const card=document.createElement('div')
   card.className='source'
   const label=document.createElement('b')
   label.textContent=row.title+' · '+new Date(row.created.replace(' ','T')+'Z').toLocaleString()
   card.append(label,document.createElement('br'))
   for(const fork of [true,false])card.append(actionButton(fork?'分叉为新任务':'恢复此版本',async()=>{
    if(!fork&&!confirm('保存当前任务备份后恢复？当前同步关联会解除。'))return
    const restored=await call('read',{id:row.id})
    if(t!==target||!history.isConnected)return
    if(fork){
     restored.name+=' · 分叉 '+row.id
     project.tasks.unshift(restored)
     await select(state.i,0)
    }else{
     const size=target.messages.length
     await call('create',{title:'恢复前自动备份',task:snapshotData(target)})
     if(size!==target.messages.length||t!==target||!history.isConnected)throw Error('任务已更新，请重新确认')
     restored.uid=owner
     project.tasks[state.j]=restored
     t=restored;render();await save()
    }
    dialog.close()
   }))
   history.append(card)
  }
 }
 await list()
}
