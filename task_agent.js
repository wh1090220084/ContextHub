// Chat and Agent Center share the server scheduler. The page only controls and
// observes jobs. No credential, timer or model response is needed for recovery.
;(()=>{
 const progress=$('#agentProgress')
 const tracks=new WeakMap()
 const allowed=new Set(['knowledge_search','project_search','project_memory','git_status','text_stats'])
 const call=(task,owner,action,data={})=>api('agents',{owner,task:task.uid,action,...data})
 const title={paused:'已暂停',pausing:'正在保存检查点',error:'需要处理',running:'后台执行中'}
 function field(label,control){
  const box=document.createElement('label')
  box.append(label,control)
  return box
 }
 // Reuse for both adaptive jobs and unfinished API steps in a role graph.
 window.modelHandoff=(job,resume)=>{
  const adaptive=!!job.harness,s=job.steps.find(x=>x.route.endsWith(' API')&&['pending','error'].includes(x.state))
  const box=document.createElement('div')
  box.className='modelHandoff'
  if(!s)return box
  const provider=document.createElement('select'),model=document.createElement('input')
  const original=s.route.split(' ')[0]
  for(const name of new Set([original,...Object.keys(keys)])){
   if(!keys[name]&&name!==original)continue
   provider.add(new Option(name+(keys[name]?'':' · 未启用'),name))
  }
  provider.setAttribute('aria-label','继续执行的平台')
  model.maxLength=160
  model.setAttribute('aria-label','继续执行的模型')
  provider.value=keys[original]?original:Object.keys(keys).find(k=>keys[k])||original
  const extra=document.createElement('input')
  const h=job.harness
  const submit=actionButton('从检查点继续',async()=>{
   const name=provider.value,id=model.value.trim(),key=keys[name]
   if(!key||!id)throw Error('请在 API 设置中启用密钥并填写模型 ID')
   const addition=adaptive?extra.valueAsNumber:0
   if(adaptive&&!extra.checkValidity()||!Number.isInteger(addition))throw Error('请检查追加次数')
   const target=name+' API · '+id+(key?.baseUrl?' · '+key.baseUrl:'')
   if(!confirm('继续使用 '+target+'？\n将发送原任务上下文、已完成步骤和已授权工具结果。'+
    (adaptive?'剩余可请求 '+(h.limit-h.calls+addition)+' 次。':'未完成的 API 步骤将统一切换并清除原备用模型。')+
    '\n已完成的步骤会保留。服务中断前的在途请求可能已经计费。'))return
   await resume({switch:{route:name+' API',model:id},keys:{[name]:key},extra:addition,...(adaptive?{budget:Math.max(h.budget,t.policy?.budget||0)}:{})})
  })
  provider.onchange=()=>{
   model.value=provider.value===original?s.model:state.models[provider.value]||''
  }
  provider.onchange()
  box.append(field('平台',provider),field('模型 ID',model))
  if(adaptive){
   extra.type='number';extra.required=true;extra.min=0;extra.max=Math.min(24,96-h.limit)
   extra.value=h.calls>=h.limit?Math.min(5,Number(extra.max)):0
   box.append(field('追加请求次数',extra))
  }
  box.append(submit)
  box.append(actionButton('配置其他模型',()=>{$('#agentDesk').close();$('#settings').click()}))
  return box
 }
 function show(){
  const track=tracks.get(t),job=track?.job
  progress.hidden=!t.harnessId
  $('#delegate').disabled=busy||!!t.harnessId
  if(!t.harnessId)return
  if(!track){watch(t,p.kbId);return}
  if(!job){progress.textContent=track.problem||'正在读取后台任务…';return}
  const stamp=job.id+'-'+job.updated+'-'+JSON.stringify([Object.keys(keys),state.models])
  if(progress.dataset.stamp===stamp&&!track.problem)return
  progress.dataset.stamp=stamp
  const heading=document.createElement('strong')
  heading.textContent=(title[job.status]||job.status)+' · '+job.model+' · '+job.calls+'/'+job.limit
  progress.replaceChildren(heading)
  if(track.problem){
   progress.dataset.stamp=''
   progress.append(document.createTextNode(' · '+track.problem))
  }
  const controls=document.createElement('div')
  controls.className='harnessControls'
  const action=async(name,extra={})=>{
   if(job!==track.job)throw Error('进度已更新，请重试')
   await call(track.task,track.owner,name,{id:job.id,cursor:job.cursor,version:job.updated,confirmed:true,...extra})
   await track.poll()
  }
  controls.append(actionButton('停止',()=>action('stop')))
  if(job.status==='running')controls.append(actionButton('暂停并切换模型',()=>action('pause')))
  progress.append(controls)
  const info=document.createElement('div')
  info.textContent=job.error||(job.status==='pausing'?'当前请求结束后暂停。':job.phase)
  progress.append(info)
  const list=document.createElement('ol')
  for(const line of job.trace){
   const li=document.createElement('li')
   li.textContent=line;list.append(li)
  }
  progress.append(list);list.scrollTop=list.scrollHeight
  if(['paused','error'].includes(job.status)){
   progress.append(modelHandoff({steps:[{route:job.route,model:job.model,state:'pending'}],harness:job},extra=>action('resume',extra)))
  }
 }
 function watch(task,owner){
  if(!task.harnessId||tracks.has(task))return
  const id=task.harnessId,track={task,owner}
  tracks.set(task,track)
  let timer,seq=0
  const valid=()=>task.harnessId===id&&state.projects.some(project=>project.kbId===owner&&project.tasks.includes(task))
  track.poll=async()=>{
   clearTimeout(timer)
   if(!valid())return
   const n=++seq
   try{
    const job=await call(task,owner,'progress',{id,since:track.job?.updated})
    if(n!==seq||!valid())return
    const changed=job||track.problem
    track.problem=''
    if(job)track.job=job
    if(job?.message){
     if(!task.messages.some(m=>m.agentRun===job.message.agentRun))task.messages.push(job.message)
     delete task.harnessId;tracks.delete(task)
     if(t===task)render()
     await save()
     return
    }
    if(changed&&t===task)show()
   }catch(e){
    if(n!==seq)return
    track.problem=e.message
    if(t===task)show()
   }
   if(n===seq&&valid())timer=setTimeout(track.poll,track.problem||['paused','error'].includes(track.job?.status)?2500:700)
  }
  if(t===task)progress.textContent='正在读取后台任务…'
  track.poll()
 }
 window.showTaskAgent=show
 window.reconnectTasks=()=>{
  for(const project of state.projects)for(const task of project.tasks)watch(task,project.kbId)
  show()
 }
 if(t)window.reconnectTasks()
 $('#delegate').onclick=async()=>{
  const project=p,task=t,goal=input.value.trim(),who=provider()
  if(!goal||goal.length>6000)return toast('请输入 1 至 6000 字的任务目标。')
  if(!task.platform.endsWith(' API')||!keys[who]||!state.models[who])return $('#settings').click()
  if(busy||task.harnessId)return
  const base=planContext(project,task,goal,task.policy)
  if(base.over)return $('#budget').click()
  const key=keys[who],model=state.models[who]
  project.kbId??=crypto.randomUUID();task.uid??=crypto.randomUUID()
  const owner=project.kbId
  await save()
  const [local]=await toolsRequest('list',{owner})
  if(t!==task||dialog.open||task.harnessId||busy||input.value.trim()!==goal)return
  const options=local.tools.filter(x=>allowed.has(x.name)&&local.granted.includes(x.name))
  modal('交给智能体','<p><b>'+esc(who)+' · '+esc(model)+'</b> '+esc(key.baseUrl||'')+'</p>'+
   '<p>关闭页面后由本机服务继续执行。每次请求可能计费，重启服务后需手动续跑。</p>'+
   '<label>本轮模型请求上限（1–24）<input type="number" required min="1" max="24" id="agentLimit" value="10"></label>'+
   '<details><summary>核对输入与本机保存的任务快照 · 约 '+base.tokens+' tokens</summary><pre class="agentInput">'+esc(base.prompt)+'</pre></details>'+
   '<p>勾选后允许将工具结果发给此模型。留空仅使用本轮输入。</p><div id="agentReads"></div>','开始执行',async()=>{
   if(task.harnessId||t!==task||busy||keys[who]!==key||state.models[who]!==model||task.platform!==who+' API'||input.value.trim()!==goal)throw Error('任务或模型已变更，请重新打开。')
   const tools=options.filter((_,i)=>$('#agentRead'+i).checked).map(x=>x.name)
   const params={goal,route:task.platform,model,base:base.prompt,budget:base.budget,tools,
    limit:$('#agentLimit').valueAsNumber,keys:{[who]:key},confirmed:true}
   const start=queue.then(()=>call(task,owner,'delegate',{...params,workspaceRev:rev}))
   queue=start.then(()=>{rev++},()=>{})
   const job=await start
   task.harnessId=job.id
   task.messages.push({role:'user',text:goal,source:'智能体',harnessRequest:job.id})
   input.value=''
   render()
  })
  if(!options.length)$('#agentReads').textContent='暂无授权工具。可在高级功能 → 工具与技能中配置。'
  options.forEach((tool,i)=>{
   const label=document.createElement('label'),box=document.createElement('input')
   box.type='checkbox';box.id='agentRead'+i
   label.append(box,tool.description);$('#agentReads').append(label)
  })
 }
})()
