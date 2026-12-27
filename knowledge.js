const kbCall=(action,fields)=>api('knowledge',{action,...fields})
const kbKey=pr=>pr.kbId||'project-'+state.projects.indexOf(pr)
const kbOwner=id=>state.projects.find(pr=>kbKey(pr)===id)
const kbProjects=all=>all?state.projects:[p]
const refKey=r=>JSON.stringify([r.owner,r.kind,r.doc||r.name,r.loc,r.text])
function citationText(message){
 const text=esc(message.text)
 if(message.role!=='assistant')return text
 return text.replace(/\[K(\d{1,6})\]/g,(tag,id)=>{
  const ref=t.refs?.find(r=>r.number===Number(id))||t.pastRefs?.[id]
  if(!ref)return tag
  return '<button type="button" class="citation" data-ref="'+id+'" title="'+esc(ref.name+' · '+ref.loc)+'">'+tag+'</button>'
 })
}
area.addEventListener('click',e=>{
 const id=e.target.dataset.ref
 if(!id)return
 if(t.refs?.some(r=>r.number===Number(id)))return openKnowledge('refs',Number(id))
 const ref=t.pastRefs?.[id]
 if(ref)modal('历史引用 [K'+id+']','<p>'+esc(ref.project+' / '+ref.name+' · '+ref.loc)+'</p><pre>'+esc(ref.text)+'</pre><small>历史快照，已从当前任务输入中移除。</small>','关闭',()=>{})
})
function memoryIndex(projects){
 const rows=[]
 for(const pr of projects){
  const owner=kbKey(pr)
  if(pr.memory)rows.push({owner,name:pr.name,loc:'项目记忆',text:pr.memory})
  for(const task of pr.tasks){
   if(task.notes)rows.push({owner,name:task.name,loc:'任务进度',text:task.notes})
   for(const f of factsFor(task).filter(f=>!f.hidden).slice(0,150)){
    rows.push({owner,name:task.name,loc:f.kind+' · 消息 '+(f.n+1),text:f.text})
   }
  }
 }
 return rows
}
async function lookup(query,all=false,semantic=true,kind='全部来源'){
 const projects=kbProjects(all)
 return kbCall('search',{query,semantic,kind,scope:projects.map(kbKey),memory:memoryIndex(projects),
  roots:Object.fromEntries(projects.filter(pr=>pr.root).map(pr=>[kbKey(pr),pr.root]))})
}
let suggestTimer,queryVersion=0
function evidenceBar(){
 const host=$('#evidence')
 host.replaceChildren()
 const refs=t.refs||[]
 $('#knowledge').textContent='▤　项目知识库'+(refs.length?' · '+refs.length:'')
 const trigger=actionButton(refs.length?'引用 '+refs.length+' 条':'＋ 检索资料',()=>openKnowledge(input.value.trim()?'search':refs.length?'refs':'docs'))
 trigger.id='pickEvidence'
 host.append(trigger)
 for(const r of refs.slice(0,4)){
  const chip=actionButton('K'+r.number+' · '+r.name,()=>openKnowledge('refs',r.number))
  chip.title=r.loc;host.append(chip)
 }
 const note=document.createElement('span')
 note.id='suggestion'
 host.append(note)
 scheduleLookup()
}
function scheduleLookup(){
 clearTimeout(suggestTimer)
 const version=++queryVersion
 const note=$('#suggestion')
 if(!note)return
 note.textContent=''
 if(!t?.rag||input.value.trim().length<2)return
 const q=input.value.trim()
 suggestTimer=setTimeout(async()=>{
  try{
   const matches=await lookup(q)
   if(version!==queryVersion||!matches.length)return
   note.append(actionButton('发现 '+matches.length+' 条参考资料 →',()=>openKnowledge('search')))
  }catch{if(version===queryVersion)note.textContent='检索失败，请检查知识库'}
 },600)
}
input.addEventListener('input',scheduleLookup)
function readUpload(file){
 return new Promise((resolve,reject)=>{
  const reader=new FileReader()
  reader.onload=()=>resolve(reader.result.split(',')[1])
  reader.onerror=()=>reject(Error('无法读取文件'))
  reader.readAsDataURL(file)
 })
}
$('#knowledge').onclick=()=>openKnowledge()
$('#railKB').onclick=()=>openKnowledge('refs')
async function openKnowledge(initial='docs',focus=null){
 const project=p,target=t
 if(!project.kbId){project.kbId=crypto.randomUUID();await save()}
 if(project!==p||target!==t)return
 const owner=project.kbId
 const refs=structuredClone(target.refs||[])
 let serial=target.refCounter||0
 let screen=0,model=false,query=input.value.trim(),all=false,semantic=true
 modal('项目知识库','<div class="kbInfo"></div><div id="kbTabs" class="modes"></div><div id="kbContent"></div><div class="kbBottom"><label><input id="rag" type="checkbox"> 输入问题时自动检索本项目</label><small id="refBudget"></small></div>','应用到任务',async()=>{
  target.rag=$('#rag').checked
  for(const r of target.refs||[]){
   if(!refs.some(kept=>kept.number===r.number)){
    target.pastRefs??={}
    target.pastRefs[r.number]=r
   }
  }
  target.refs=refs;target.refCounter=serial
  render();await save()
 })
 wideDialog()
 dialog.classList.add('kbDialog')
 dialog.addEventListener('close',()=>dialog.classList.remove('kbDialog'),{once:true})
 $('#rag').checked=!!target.rag
 const body=$('#kbContent'),tabs=$('#kbTabs'),info=$('.kbInfo')
 function budget(){
  const amount=estimate(evidenceBlock({refs}))
  $('#refBudget').textContent='已选 '+refs.length+' 条 · 约 '+fmt(amount)+' tokens · 随当前任务发送'
  tabs.lastChild.textContent='任务引用 ('+refs.length+')'
 }
 function status(text){info.textContent=project.name+'　/　'+text}
 function nav(view){
  tabs.replaceChildren()
  for(const [key,title] of [['docs','项目资料'],['search','联合检索'],['refs','任务引用']]){
   const button=actionButton(title,()=>show(key))
   button.classList.toggle('active',view===key)
   tabs.append(button)
  }
  budget()
 }
 function card(item,inRefs=false){
  const row=document.createElement('div')
  row.className='kbPassage'
  const label=document.createElement('b')
  const name=item.project||kbOwner(item.owner)?.name||'已移除项目'
  label.textContent=(inRefs?'[K'+item.number+'] ':'')+item.name
  const loc=document.createElement('small')
  loc.textContent=[item.kind,name,item.loc].join(' · ')
  const para=document.createElement('div')
  para.textContent=item.text
  const match=()=>refs.findIndex(r=>refKey(r)===refKey(item))
  const toggle=actionButton('',()=>{
   const i=match()
   if(i>=0)refs.splice(i,1)
   else{
    if(refs.length>=12)throw Error('每个任务最多保留 12 条引用，请先移除部分内容')
    refs.push({...item,browsing:false,project:name,number:++serial})
   }
   budget()
   if(inRefs)show('refs')
   else reflect()
  })
  function reflect(){
   toggle.textContent=match()>=0?'移除引用':'＋ 引用'
   toggle.classList.toggle('selected',match()>=0)
  }
  reflect()
  row.append(toggle,label,loc,para)
  if(inRefs)row.id='ref-'+item.number
  if(item.doc&&item.position!=null&&!item.browsing){
   row.append(actionButton('查看上下文',()=>browse(item.owner,item.doc,item.name,item.position)))
  }
  return row
 }
 async function browse(source,id,name,position=0){
  const version=++screen
  const rows=await kbCall('view',{owner:source,id})
  if(version!==screen||!body.isConnected)return
  if(!rows.length)throw Error('原资料已移除，任务引用仍保留当时的文字快照')
  function page(start){
   body.replaceChildren()
   const header=document.createElement('div')
   header.className='kbTools'
   header.append(actionButton('← 返回检索',()=>show('search')),document.createTextNode((start+1)+'–'+Math.min(rows.length,start+12)+' / '+rows.length))
   if(start)header.append(actionButton('上一页',()=>page(start-12)))
   if(rows.length>start+12)header.append(actionButton('下一页',()=>page(start+12)))
   body.append(header)
   for(const r of rows.slice(start,start+12)){
    const el=card({...r,owner:source,doc:id,name,kind:'文档',browsing:true})
    if(r.position===position)el.classList.add('atSource')
    body.append(el)
   }
   body.scrollTop=0
   body.querySelector('.atSource')?.scrollIntoView({block:'nearest'})
  }
  page(Math.floor(position/12)*12)
 }
 async function show(view){
  if(!body.isConnected)return
  const version=++screen
  nav(view);body.replaceChildren();body.scrollTop=0;$('#error').textContent=''
  if(view==='refs'){
   body.innerHTML='<p>仅已确认的引用随任务发送，也用于多模型协作。移除引用不会删除资料。请核对 OCR 和表格数值。</p>'
   for(const r of refs)body.append(card(r,true))
   if(!refs.length)body.append('还没有引用。请在联合检索中选择资料。')
   if(focus)document.getElementById('ref-'+focus)?.scrollIntoView({block:'center'})
   focus=null
   return
  }
  if(view==='docs'){
   body.innerHTML='<label class="kbUpload">导入资料<input id="kbFiles" type="file" multiple accept=".pdf,.docx,.xlsx,.png,.jpg,.jpeg,.webp,.txt,.md,.csv,.py,.log,.json,.yaml,.yml,.tex"></label><small>PDF、DOCX、XLSX、图片、文本、代码和日志。单文件最多 20 MB。仅保存提取文字与索引，不上传原文件。导入和删除立即生效。</small><div id="kbResult"></div><div id="kbDocs"></div>'
   const out=$('#kbResult'),list=$('#kbDocs'),upload=$('#kbFiles')
   async function refresh(){
    const result=await kbCall('list',{owner})
    if(!list.isConnected)return
    model=result.semantic
    status((model?'BGE 中文向量 + 关键词':'关键词模式')+' · '+result.items.length+' 份资料')
    list.replaceChildren()
    for(const item of result.items){
     const row=document.createElement('div');row.className='kbDoc'
     row.append(hit(item.name,item.count+' 个片段 · '+(item.model==='keyword'?'关键词':'向量已就绪'),()=>browse(owner,item.id,item.name)),
      actionButton('移除',async()=>{
       if(!confirm('移除「'+item.name+'」的文字和向量索引？已保存的引用快照将保留。'))return
       await kbCall('remove',{owner,id:item.id});await refresh()
      }))
     list.append(row)
    }
   }
   upload.onchange=async()=>{
    const files=[...upload.files],summary=[]
    upload.disabled=true
    try{
     for(const file of files){
      out.textContent='正在本地解析 '+file.name+' …'
      try{
       if(file.size>20971520)throw Error('超过 20 MB')
       const result=await kbCall('ingest',{owner,name:file.name,content:await readUpload(file)})
       summary.push(file.name+' · '+(result.duplicate?'已存在':result.count+' 个片段'))
      }catch(e){summary.push(file.name+' · '+e.message)}
     }
     out.textContent=summary.join('\n')
     await refresh()
    }finally{upload.value='';upload.disabled=false}
   }
   await refresh()
   return
  }
  body.innerHTML='<div class="kbTools"><input id="kbQuery" maxlength="500" placeholder="输入研究问题、指标或代码关键词"><button type="button" class="primary" id="kbGo">检索</button></div><div class="kbTools"><label><input id="allProjects" type="checkbox"> 跨项目检索</label><label><input id="semantic" type="checkbox"> 语义增强</label><select id="kbKind"><option>全部来源</option><option>文档</option><option>工程</option><option>记忆</option></select></div><div id="kbHits"></div>'
  const field=$('#kbQuery'),out=$('#kbHits'),kind=$('#kbKind')
  field.value=query;$('#allProjects').checked=all;$('#semantic').checked=semantic&&model;$('#semantic').disabled=!model
  let pending=0
  async function run(){
   const n=++pending
   query=field.value.trim();all=$('#allProjects').checked;semantic=$('#semantic').checked
   if(!query){out.textContent='输入问题后可同时检索资料、项目代码与任务记忆。';return}
   out.textContent='正在本地检索…'
   const found=await lookup(query,all,semantic,kind.value)
   if(n!==pending||version!==screen)return
   out.replaceChildren()
   const filtered=found.filter(r=>kind.selectedIndex===0||kind.value===r.kind)
   if(!filtered.length)out.textContent='没有匹配结果，试试缩短关键词。'
   for(const item of filtered)out.append(card(item))
  }
  $('#kbGo').onclick=run
  field.onkeydown=e=>{if(e.key==='Enter'){e.preventDefault();run()}}
  $('#allProjects').onchange=$('#semantic').onchange=kind.onchange=run
  field.focus()
  await run()
 }
 status('正在加载本地索引…')
 if(initial!=='docs'){
  const data=await kbCall('list',{owner})
  if(!body.isConnected)return
  model=data.semantic;status(model?'BGE 中文向量 + 关键词':'关键词模式')
 }
 await show(initial)
}
