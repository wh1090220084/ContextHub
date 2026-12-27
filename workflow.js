// Web replies are staged for human review, never treated as permission to start paid steps.
async function receiveAgentReply(id,name,text,ack){
 if(!id?.startsWith('agent-'))return false
 try{
  const task=state.projects.flatMap(p=>p.tasks).find(t=>Object.hasOwn(t.agentLinks||{},id))
  const entry=task?.agentLinks[id]
  if(!entry||entry.route!==name||!text?.trim()||text.length>120000)throw Error('步骤已结束或回传内容无效')
  if(entry.answer&&entry.answer!==text)throw Error('已有回传，请先在 Agent 中心检查')
  entry.answer=text
  await save()
  document.dispatchEvent(new CustomEvent('agent-reply',{detail:id}))
  ack({ok:true})
 }catch(e){ack({error:e.message})}
 return true
}

const Workflow=(()=>{
 const deps=(s,i)=>s.deps??(i?[i-1]:[])
 function diagram(host,list,move,focus){
  const levels=[],cols=[]
  const pos=list.map((s,i)=>{
   const x=Math.max(-1,...deps(s,i).map(n=>levels[n]))+1
   levels.push(x)
   const y=cols[x]||0
   cols[x]=y+1
   return {x:16+x*154,y:12+y*70}
  })
  const inner=document.createElement('div')
  inner.className='flowInner'
  inner.style.width=cols.length*154+4+'px'
  inner.style.height=Math.max(1,...cols)*70+10+'px'
  const svg=document.createElementNS('http://www.w3.org/2000/svg','svg')
  svg.setAttribute('width','100%');svg.setAttribute('height','100%')
  inner.append(svg)
  list.forEach((s,i)=>{
   const {x,y}=pos[i]
   for(const parent of deps(s,i)){
    const a=pos[parent],path=document.createElementNS(svg.namespaceURI,'path')
    const start=a.x+122,end=x-2,mid=(start+end)/2
    path.setAttribute('d','M'+start+' '+(a.y+25)+' H'+mid+' V'+(y+25)+' H'+end+' l-5 -4 m5 4 l-5 4')
    if(s.condition)path.setAttribute('stroke-dasharray','4 2')
    svg.append(path)
   }
   const tile=document.createElement('button')
   tile.className='flowNode '+(s.state||'')
   tile.type='button';tile.style.left=x+'px';tile.style.top=y+'px'
   tile.innerHTML='<strong>'+ (i+1)+' · '+esc(s.agent)+'</strong><small>'+esc(s.actual||s.route)+(s.condition?' · 条件':'')+'</small>'
   tile.title='步骤 '+(i+1)+' · '+s.agent+' · '+(deps(s,i).length?'依赖 '+deps(s,i).map(n=>n+1).join('、'):'独立执行')
   tile.onclick=()=>focus(i)
   if(move){
    tile.draggable=true
    tile.ondragstart=e=>e.dataTransfer.setData('application/x-agent',String(i))
    tile.ondragover=e=>e.preventDefault()
    tile.ondrop=e=>{
     e.preventDefault()
     const from=e.dataTransfer.getData('application/x-agent')
     if(/^[0-7]$/.test(from)&&list[from])move(Number(from),i)
    }
   }
   inner.append(tile)
  })
  host.replaceChildren(inner)
 }
 function options(card,s,i,steps,roles,byId,draw,preview){
  const pane=document.createElement('details')
  pane.className='flowOptions';pane.open=!!s.expanded
  pane.ontoggle=()=>{s.expanded=pane.open}
  const parents=deps(s,i)
  const info=parents.length?'依赖 '+parents.map(n=>n+1).join('、'):'独立执行'
  pane.innerHTML='<summary>'+info+' · 分支与执行设置</summary>'
  const row=document.createElement('div')
  row.className='depRow'
  function refresh(){s.expanded=true;draw()}
  if(i){
   const reset=actionButton('跟随上一步',()=>{delete s.deps;refresh()})
   row.append(reset)
   for(let n=0;n<i;n++){
    const label=document.createElement('label')
    const box=document.createElement('input')
    box.type='checkbox';box.checked=parents.includes(n)
    box.onchange=()=>{
     s.deps=box.checked?[...parents,n].sort((a,b)=>a-b):parents.filter(x=>x!==n)
     if(!s.deps.length)s.condition=''
     refresh()
    }
    label.append(box,' '+(n+1)+' '+byId(steps[n].id).name);row.append(label)
   }
   pane.append(row)
  }
  function choice(title,key,values){
   const label=document.createElement('label')
   const el=document.createElement('select')
   el.setAttribute('aria-label',title)
   for(const [val,text] of values)el.add(new Option(text,val))
   el.value=s[key]??values[0][0]
   el.onchange=()=>{s[key]=el.value;preview()}
   label.append(title,el);pane.append(label)
   return el
  }
  if(parents.length){
   choice('启动条件','match',[['has','任一直接依赖包含'],['missing','所有直接依赖均不含'],['last','任一直接依赖末行等于']])
   const field=document.createElement('input')
   field.placeholder='匹配原文，留空始终执行';field.maxLength=200
   field.value=s.condition||'';field.oninput=()=>{s.condition=field.value;preview()}
   pane.append(field)
  }
  if(isDirect(byId(s.id).route)){
   choice('失败重试','retries',[[0,'不重试'],[1,'重试 1 次'],[2,'重试 2 次']])
   choice('自检迭代','rounds',[[1,'仅执行 1 轮'],[2,'修订至第 2 轮'],[3,'修订至第 3 轮']])
   const until=document.createElement('input')
   until.placeholder='提前结束修订的末行标记，例如【通过】'
   until.maxLength=100;until.value=s.until||''
   until.oninput=()=>{s.until=until.value;preview()}
   pane.append(until)
   choice('备用模型 · 沿用原角色记忆','backup',[['','不切换'],...roles.filter(r=>isDirect(r.route)&&r.id!==s.id).map(r=>[r.id,r.name+' · '+r.route+' '+r.model])])
  }
  card.append(pane)
 }
 function price(r){
  return state.prices?.[r.route.split(' ')[0]]?.[r.model]||{}
 }
 function summary(list){
  let tokens=0,amount=0,missing=0,failed=0,estimated=false
  const usage=list.flatMap(s=>s.usage||[])
  if(!usage.length)return ''
  for(const u of usage){
   if(u.failed){failed++;continue}
   tokens+=u.inputs+u.outputs
   estimated||=u.estimated
   const {inputRate,outputRate}=price(u)
   if(inputRate==null||outputRate==null)missing++
   else amount+=(u.inputs*inputRate+u.outputs*outputRate)/1e6
  }
  return (estimated?'约 ':'')+fmt(tokens)+' tokens · 已定价部分约 ¥'+amount.toFixed(5)+(missing?' · '+missing+' 次未定价':'')+(failed?' · '+failed+' 次失败未计费估算':'')
 }
 function memory(s,role){
  const fold=document.createElement('details')
  fold.innerHTML='<summary>提取角色记忆候选</summary><small>本地摘录结论、约束和后续行动。确认后追加到该项目的角色记忆。</small>'
  const edit=document.createElement('textarea')
  const lines=s.result.split(/[\n。]+/).map(x=>x.trim()).filter(Boolean)
  const hits=lines.filter(x=>/结论|决定|后续|约束|必须|建议|下一步|decision|next step|requirement/i.test(x))
  edit.value=(hits.length?hits:lines).slice(0,5).join('\n').slice(0,1600);edit.rows=4
  const append=actionButton('确认追加到 '+role.name,async()=>{
   const text=edit.value.trim()
   if(!text||role.memory.includes(text))throw Error('候选为空或已在记忆中')
   if(role.memory.length+text.length+1>12000)throw Error('请先精简角色记忆')
   role.memory=[role.memory,text].filter(Boolean).join('\n')
   await save();fold.replaceChildren('已写入 '+role.name+' 的记忆')
  })
  fold.append(edit,append)
  return fold
 }
 function web(task,s,token,card,answer){
  const id='agent-'+token
  const load=()=>{
   const text=task.agentLinks?.[id]?.answer
   if(!text)return
   if(!answer.value)answer.value=text
   else if(answer.value!==text)card.append(detailsBlock('网页回传（请检查已有草稿）',text))
  }
  load()
  answer.dataset.receipt=id
  if(linked)card.append(actionButton('网页填入并回传',async()=>{
   task.agentLinks??={}
   task.agentLinks[id]??={route:s.route}
   await save()
   await openWeb({id,name:s.route,prompt:s.prompt})
  }))
 }
 document.addEventListener('agent-reply',e=>{
  const a=[...document.querySelectorAll('[data-receipt]')].find(el=>el.dataset.receipt===e.detail)
  const text=t?.agentLinks?.[e.detail]?.answer
  if(a&&text){
   if(!a.value)a.value=text
   else if(a.value!==text)a.parentElement.append(detailsBlock('网页回传（请检查已有草稿）',text))
  }
  toast('网页回复已暂存，请在 Agent 中心检查并提交')
 })
 return {deps,diagram,options,price,summary,memory,web}
})()
