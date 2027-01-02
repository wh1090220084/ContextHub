;(()=>{
 const panel=$('#activity'),rows=$('#acRows'),project=$('#acProject'),platformFilter=$('#acPlatform'),search=$('#acQuery')
 const labels={running:'执行中',scheduled:'已预约',pausing:'正在暂停',paused:'已暂停',waiting:'等待回传',stopped:'已停止',error:'执行失败',done:'已完成',pending:'待执行'}
 let runs=false,filter='',jobs=[],epoch=0,timer,last='',visible=[],error='',stamp=''
 function options(el,all,items){
  const prior=el.value
  el.replaceChildren(new Option(all,''),...items.map(([key,name])=>new Option(name,key)))
  if(items.some(([key])=>key===prior))el.value=prior
 }
 function collect(){
  const result=[],tasks=new Map()
  state.projects.forEach((pr,i)=>pr.tasks.forEach(task=>{
   const base={pr,i,task}
   if(task.uid&&pr.kbId)tasks.set(JSON.stringify([pr.kbId,task.uid]),base)
   if(runs){
    for(const r of task.deliveries||[]){
     const key=deliveryRuntime.status(r)
     const group=['sending','waiting'].includes(key)?'running':key==='done'?'done':key==='stopped'?'stopped':'issue'
     result.push({...base,group,platform:r.name,label:deliveryRuntime.labels[key],id:r.id,at:r.events.at(-1).at,
      detail:r.kind+' · '+r.events.map(e=>deliveryRuntime.labels[e.state]).join(' → '),action:'history'})
    }
    return
   }
   const sources=[...localSources(task).map(s=>[clientOf(s),s]),...Object.entries(task.web||{})]
   if(!sources.length)result.push({...base,group:'local',platform:task.platform,label:'本地任务',detail:task.messages.length+' 条消息',action:'sync'})
   for(const [platform,s] of sources){
    const issue=problems.get(s)||s.delivery?.problem
    result.push({...base,platform,group:issue?'issue':s.active?'linked':'paused',label:issue?'同步异常':s.active?'已关联':'已暂停',
     at:s.updated,id:s.session||s.id,detail:[s.name,s.cwd||s.url,issue].filter(Boolean).join(' · ')||'等待会话地址',action:'sync'})
   }
  }))
  if(runs)for(const job of jobs){
   const base=tasks.get(JSON.stringify([job.owner,job.task]))
   if(!base)continue
   if(job.kind==='worktree'){
    if(base.pr.root!==job.root)continue
    const group=job.status==='运行中'?'running':job.status==='已合并'?'done':'issue'
    result.push({...base,group,platform:job.route,label:job.status,id:job.id,at:job.updated,
     detail:'独立工作区 · '+job.title,action:'tree'})
    continue
   }
   const group=['running','pending','pausing','scheduled'].includes(job.status)?'running':['done','stopped'].includes(job.status)?job.status:'issue'
   const progress=job.calls==null?'编排步骤 '+job.cursor+'/'+job.total:'模型请求 '+job.calls+'/'+job.budget
   result.push({...base,group,routes:job.routes,platform:job.routes.join(' + ')||'智能体',label:labels[job.status]||job.status,id:job.id,at:job.updated||job.started,
    detail:[progress,job.status==='scheduled'&&job.runAt?new Date(job.runAt).toLocaleString():'',job.goal].filter(Boolean).join(' · '),action:'job'})
  }
  return result.sort((a,b)=>(b.at||0)-(a.at||0))
 }
 function draw(){
  if(!panel.open)return
  const data=collect()
  const platforms=[...new Set(data.flatMap(r=>r.routes||[r.platform]))].sort()
  if(JSON.stringify(platforms)!==last){
   options(platformFilter,'全部平台',platforms.map(n=>[n,n]))
   last=JSON.stringify(platforms)
  }
  const q=search.value.trim().toLowerCase()
  const found=data.filter(r=>(!project.value||String(r.i)===project.value)&&(!platformFilter.value||(r.routes||[r.platform]).includes(platformFilter.value))&&
   [r.pr.name,r.task.name,r.platform,r.id,r.detail,r.label].join(' ').toLowerCase().includes(q))
  const tabs=runs?{running:'运行与预约',issue:'待处理',done:'已完成',stopped:'已停止'}:{linked:'已关联',paused:'已暂停',issue:'同步异常',local:'本地任务'}
  const filters=Object.entries({'':'全部',...tabs}).map(([key,name])=>'<button data-filter="'+key+'" aria-pressed="'+(filter===key)+'">'+name+' '+found.filter(r=>!key||r.group===key).length+'</button>').join('')
  if($('#acFilters').innerHTML!==filters)$('#acFilters').innerHTML=filters
  visible=found.filter(r=>!filter||r.group===filter)
  const actions={tree:'查看工作区',sync:'同步管理',job:'执行详情',history:'收发记录'}
  const html=visible.map((r,i)=>`<div class="acRow">
    <div class="acMain"><small>${esc(r.pr.name)}　/　${esc(r.platform)}</small>
    <strong>${esc(r.task.name)}</strong><span title="${esc(r.detail)}">${esc(r.detail)}</span></div>
    <div class="acState"><b class="${r.group}">${esc(r.label)}</b><small>${r.at?new Date(r.at).toLocaleString():''}</small></div>
    <div><button data-index="${i}" data-detail="1">${actions[r.action]}</button><button data-index="${i}">进入任务</button></div></div>`).join('')||
    '<p>'+(data.length?'没有符合条件的记录，请更换筛选条件。':'还没有执行记录。发送消息或启动智能体后，可在这里查看进度。')+'</p>'
  if(rows.innerHTML!==html)rows.innerHTML=html
  $('#acNotice').textContent=error
  $('#acInfo').textContent=visible.length+' 条 · '+(runs?'本地收发与后台任务，每 5 秒更新 · '+stamp:'当前工作空间的已关联会话及本地任务')
 }
 async function refresh(){
  const token=++epoch
  clearTimeout(timer)
  if(!panel.open)return
  if(!runs){draw();timer=setTimeout(refresh,5000);return}
  try{
   const next=await api('activity')
   if(epoch!==token)return
   jobs=next;error='';stamp=new Date().toLocaleTimeString()
  }catch(e){
   if(epoch!==token)return
   error='后台任务更新失败，上次结果可能已过期。'+e.message
  }
  if(panel.open&&epoch===token){draw();timer=setTimeout(refresh,5000)}
 }
 function tab(value){
  runs=value;filter='';last='';error=''
  $('#acSessions').setAttribute('aria-pressed',String(!runs))
  $('#acRuns').setAttribute('aria-pressed',String(runs))
  rows.scrollTop=0
  if(runs)draw()
  refresh()
 }
 $('#activityOpen').onclick=()=>{
  options(project,'全部项目',state.projects.map((pr,i)=>[String(i),pr.name]))
  project.value='';search.value='';platformFilter.value=''
  jobs=[];stamp='';panel.showModal();tab(false);search.focus()
 }
 $('#acSessions').onclick=()=>tab(false)
 $('#acRuns').onclick=()=>tab(true)
 $('#acRefresh').onclick=refresh
 $('#acClose').onclick=()=>panel.close()
 panel.onclose=()=>{++epoch;clearTimeout(timer);rows.replaceChildren();jobs=[];visible=[]}
 $('#acFilters').onclick=e=>{if(e.target.dataset.filter!==undefined){filter=e.target.dataset.filter;rows.scrollTop=0;draw()}}
 search.oninput=project.onchange=platformFilter.onchange=()=>{rows.scrollTop=0;draw()}
 document.addEventListener('hub:run',()=>{if(panel.open&&runs)draw()})
 rows.onclick=async e=>{
  const row=visible[e.target.dataset.index]
  if(!row)return
  const {pr,task,action,id}=row,i=state.projects.indexOf(pr),j=pr.tasks.indexOf(task)
  if(i<0||j<0||failed){$('#acNotice').textContent='工作区已变化，请重新打开';return}
  panel.close()
  if(task!==t)await select(i,j)
  if(task!==t||!e.target.dataset.detail)return
  if(action==='sync')$('#sync').click()
  if(action==='history')deliveryRuntime.history(id)
  if(action==='tree')window.openWorktree(id)
  if(action==='job')await window.openAgentRun(id)
 }
})()
