// Project templates reference role IDs. A run freezes the resolved plan.
;(()=>{
const desk=$('#agentDesk')
const labels={scheduled:'已预约',pending:'待执行',skipped:'已跳过',running:'执行中',pausing:'正在暂停',paused:'已暂停',waiting:'等待回传',error:'执行失败',done:'已完成',stopped:'已停止'}
const presets=[
 ['研究员','查找关键证据和相关工作，区分已知事实与推测。','论文 文献 调研 检索 背景'],
 ['工程师','检查实现细节、算法和实验设计，给出可复现的验证方法。','代码 实现 调试 实验 测试'],
 ['评审员','独立审查前序结论，指出证据缺口、反例和风险。','审查 创新 评估 风险 对比'],
 ['主笔','整合证据和分歧，回答原始问题，列出后续行动。','总结 汇总 报告 撰写']
]
const makeRole=([name,role,tags],route)=>({id:crypto.randomUUID(),name,role,tags,route,model:state.models[route.split(' ')[0]]||'',memory:''})
function select(el,options,value,fn){
 el.replaceChildren(...options.map(([id,name])=>new Option(name,id)))
 el.value=value;el.onchange=()=>fn(el.value)
}
function bind(el,obj,key,fn=()=>{}){
 el.value=obj[key]||''
 el.oninput=()=>{obj[key]=el.value;fn()}
}
function btn(text,fn,primary=false){
 const b=actionButton(text,async()=>{$('#agentError').textContent='';await fn()})
 if(primary)b.className='primary'
 return b
}
function block(cls,html=''){
 const el=document.createElement('div')
 el.className=cls;el.innerHTML=html;return el
}
function matchRole(text,roles,rating,cost){
 const score=r=>r.tags.toLowerCase().split(/[\s,，、]+/).filter(w=>w&&text.toLowerCase().includes(w)).length
 return [...roles].sort((a,b)=>score(b)-score(a)||cost(a)-cost(b)||rating(b)-rating(a))[0]
}
let timerId,session=0
const replyDrafts=new Map()
desk.onclose=()=>{session++;clearTimeout(timerId)}
$('#agents').onclick=()=>openAgentDesk()
window.openAgentRun=id=>openAgentDesk(id)
async function openAgentDesk(selected){
 const project=p,task=t,nonce=++session
 project.kbId??=crypto.randomUUID();task.uid??=crypto.randomUUID()
 project.agents??=presets.map(r=>makeRole(r,task.platform))
 project.pipelines??=[]
 await save()
 if(task!==t||nonce!==session)return
 const call=(action,extra={})=>api('agents',{action,task:task.uid,owner:project.kbId,...extra})
 const [catalog,cap,history]=await Promise.all([toolsRequest('list',{owner:project.kbId}),toolsRequest('capabilities'),call('list')])
 if(task!==t||nonce!==session)return
 const local=catalog[0],roles=project.agents
 const routes=[...platform.options].map(o=>o.value)
 if(roles.some(r=>r.route==='ChatGPT'))routes.push('ChatGPT')
 const byId=id=>roles.find(r=>r.id===id)
 project.agentRatings??={}
 const ratingKey=r=>JSON.stringify([r.roleId||r.id,r.route,r.route.endsWith(' API')?r.model:''])
 function scores(r){return Object.values(project.agentRatings).filter(x=>x.key===ratingKey(r))}
 function rating(r){
  const rows=scores(r)
  return rows.length?rows.reduce((n,x)=>n+x.value,0)/rows.length:3
 }
 const status=r=>r.route==='Codex CLI'?(cap.codex?'CLI 已检测':'缺少 CLI'):r.route.endsWith(' API')?
  (keys[r.route.split(' ')[0]]&&r.model?'API 已配置':'需配置密钥和模型'):'手动回传'
 const stepFor=r=>({id:r.id,instruction:r.role,tool:'',query:''})
 const goal={text:input.value.trim()||task.name}
 let steps=roles.slice(0,4).map(stepFor),view=0,preferCost=false
 desk.innerHTML='<div class="agentTop"><div><strong>Agent 中心</strong><small></small></div><div id="agentTabs"></div><button id="agentClose" aria-label="关闭 Agent 中心">✕</button></div><div id="agentMain"></div><div id="agentError" role="alert"></div>'
 desk.querySelector('small').textContent=project.name+' / '+task.name
 $('#agentClose').onclick=()=>desk.close()
 desk.showModal()
 const body=$('#agentMain')
 function current(v){return session===nonce&&desk.open&&view===v}
 function tab(key){
  clearTimeout(timerId)
  $('#agentError').textContent=''
  body.replaceChildren();body.scrollTop=0
  for(const el of $('#agentTabs').children)el.classList.toggle('active',el.textContent===key)
  return ++view
 }
 function checkRole(r){
  if(status(r).startsWith('需')||status(r).startsWith('缺'))throw Error(r.name+' · '+status(r))
 }
 const rowLabel=r=>r.name+' · '+r.route+(r.route.endsWith(' API')?' / '+r.model:'')
 const roleOptions=()=>roles.map(r=>[r.id,rowLabel(r)])
 $('#agentTabs').append(btn('任务编排',plan),btn('角色与记忆',()=>editor(roles[0])),btn('执行记录',()=>records()),btn('项目监控',monitor))
 async function monitor(){
  const v=tab('项目监控')
  const left=block('agentList','<h3>最近 100 轮</h3>')
  const right=block('agentPanel')
  body.append(left,right)
  async function tick(){
   const rows=await call('monitor')
   if(!current(v))return
   left.replaceChildren(block('agentMeta','项目最近 '+rows.length+' 轮 · 每 5 秒更新'))
   right.replaceChildren()
   for(const key of Object.keys(labels)){
    const count=rows.filter(r=>r.status===key).length
    if(count)left.append(block('agentRow','<b>'+count+'</b>'+labels[key]))
   }
   left.append(block('agentMeta','计入已完成调用约 '+fmt(rows.reduce((sum,r)=>sum+r.tokens,0))+' tokens'))
   for(const r of rows){
    const a=project.tasks.find(x=>x.uid===r.task)
    const card=block('agentStep','<strong>'+esc(a?.name||'原任务已移除')+'</strong> · '+labels[r.status]+' '+r.cursor+'/'+r.total)
    card.append(block('agentMeta',esc(r.goal)+' · '+timeLabel(r.runAt||r.started)+' · '+fmt(r.tokens)+' tokens'))
    if(a===task)card.append(btn('查看记录',()=>records(r.id)))
    else if(a)card.append(btn('切换任务',async()=>{desk.close();document.querySelector('nav .task[data-i="'+state.i+'"][data-j="'+project.tasks.indexOf(a)+'"]').click()}))
    right.append(card)
   }
   timerId=setTimeout(()=>tick().catch(e=>toast(e.message)),5000)
  }
  await tick()
 }
 function editor(original){
  tab('角色与记忆')
  const r=structuredClone(original||makeRole(['','',''],task.platform))
  const left=block('agentList','<h3>项目角色</h3>')
  const right=block('agentPanel','<h3>角色设置</h3><label>名称<input id="aName" maxlength="80"></label><label>角色职责<textarea id="aRole" rows="3" maxlength="4000"></textarea></label><label>擅长领域关键词 · 空格分隔<input id="aTags" maxlength="300"></label><div class="agentRow"><select id="aRoute" aria-label="执行平台"></select><input id="aModel" placeholder="模型 ID" maxlength="160" aria-label="模型 ID"><small id="aStatus"></small></div><label>独立记忆 · 仅随该角色输入发送<textarea id="aMemory" rows="5" maxlength="12000"></textarea></label><div class="agentRow" id="aSave"></div>')
  for(const a of roles){
   const b=btn(a.name,()=>editor(a));b.append(block('agentMeta',esc(a.route)+' · '+status(a)))
   if(scores(a).length)b.append(block('agentMeta','★ '+rating(a).toFixed(1)+' / 5 · '+scores(a).length+' 次评价'))
   if(a===original)b.className='active'
   left.append(b)
  }
  left.append(btn('＋ 新建角色',()=>editor(null)))
  body.append(left,right)
  const check=()=>{$('#aStatus').textContent=status(r);$('#aModel').hidden=!r.route.endsWith(' API')}
  for(const key of ['name','role','tags','model','memory'])bind($('#a'+key[0].toUpperCase()+key.slice(1)),r,key,check)
  select($('#aRoute'),routes.map(x=>[x,x]),r.route,v=>{
   r.route=v;r.model=state.models[v.split(' ')[0]]||'';$('#aModel').value=r.model;check()
  });check()
  $('#aSave').append(btn('保存角色',async()=>{
   r.name=r.name.trim()
   if(!r.name||!r.role.trim()||roles.some(x=>x.id!==r.id&&x.name===r.name))throw Error('请填写唯一名称和角色职责')
   if(original){
    steps.filter(s=>s.id===r.id&&s.instruction===original.role).forEach(s=>s.instruction=r.role)
    Object.assign(original,r)
   }else roles.push(r)
   await save();editor(original||r)
  },true))
  if(original&&roles.length>1)$('#aSave').append(btn('删除角色',async()=>{
   if(project.pipelines.some(f=>f.steps.some(s=>s.id===r.id||s.backup===r.id)))throw Error('请先移除引用该角色的编排模板')
   if(!confirm('删除角色及其记忆？已保存的运行记录会保留。'))return
   roles.splice(roles.indexOf(original),1)
   steps=roles.slice(0,4).map(stepFor)
   await save();editor(roles[0])
  }))
 }
 function plan(){
  const v=tab('任务编排')
  const left=block('agentList','<h3>任务目标</h3><textarea rows="5" id="aGoal" maxlength="6000"></textarea><div id="aSplit"></div><small>本地按分行和分号拆分，按关键词匹配角色。模型拆分只发送目标与角色职责。</small><h3>项目模板</h3><div id="aTemplates"></div>')
  const right=block('agentPanel','<div class="agentRow"><h3>执行顺序</h3><span id="aCount"></span></div><div id="aSteps"></div><div class="agentRow" id="aAdd"></div><div id="aPreview"></div><div class="agentRow" id="aRun"></div>')
  body.append(left,right)
  bind($('#aGoal'),goal,'text',preview)
  const policy=block('flowPolicy','<label><input type="checkbox"> 同等匹配下优先低价 API</label><small>比较多模型协作中填写的输入与输出单价之和，再按评分排序。</small>')
  policy.append(block('agentMeta','<label>本地拆分 · 单步预估上限（元）<input id="routeBudget" type="number" min="0" step="0.01" placeholder="留空不限"></label>按共享输入和 1000 个输出 Token 估算，排除无定价 API。手动平台和 CLI 不受限。'))
  policy.querySelector('input').checked=preferCost
  policy.querySelector('input').onchange=e=>preferCost=e.target.checked
  $('#aSplit').before(policy)
  function cost(r){
   const {inputRate,outputRate}=Workflow.price(r)
   return r.route.endsWith(' API')&&inputRate!=null&&outputRate!=null?inputRate+outputRate:Infinity
  }
  const engine=document.createElement('select')
  engine.setAttribute('aria-label','拆分任务的角色')
  select(engine,roleOptions(),roles.find(r=>isDirect(r.route))?.id||roles[0].id,()=>{})
  $('#aSplit').append(btn('本地拆分',()=>{
   const parts=goal.text.split(/[\n;；]+/).map(x=>x.trim()).filter(Boolean)
   if(!parts.length||parts.length>8)throw Error('请提供 1 至 8 项任务')
   const limit=$('#routeBudget').valueAsNumber
   const tokens=planContext(project,task,goal.text,task.policy).tokens
   const candidates=roles.filter(r=>{
    if(status(r).startsWith('需')||status(r).startsWith('缺'))return false
    if(!r.route.endsWith(' API')||Number.isNaN(limit))return true
    const {inputRate,outputRate}=Workflow.price(r)
    return inputRate!=null&&outputRate!=null&&(tokens*inputRate+1000*outputRate)/1e6<=limit
   })
   if(!candidates.length)throw Error('请先配置可用角色')
   steps=parts.map(instruction=>({...stepFor(matchRole(instruction,candidates,rating,preferCost?cost:()=>0)),instruction}));draw()
  }),engine,btn('用模型拆分',async()=>{
   const r=byId(engine.value)
   checkRole(r)
   if(!isDirect(r.route))throw Error('请选择已配置的 API 或 Codex CLI 角色')
   const prompt='请将目标分配给以下角色，按执行顺序输出 1 至 8 步，仅输出 JSON 数组 [{"agent":"角色名","instruction":"交付要求"}]。角色为 '+JSON.stringify(roles.map(a=>[a.name,a.role]))+'\n目标：'+goal.text
   if(!confirm(rowLabel(r)+' 将收到以下内容，可能产生费用。\n'+prompt))return
   const provider=r.route.split(' ')[0]
   const text=await api('generate',{provider,key:keys[provider],model:r.model,prompt,messages:[{role:'user',content:prompt}]})
   if(!current(v))return
   let list
   try{list=JSON.parse(text.trim().replace(/^\x60{3}(?:json)?\s*/i,'').replace(/\x60{3}$/,''))}catch{throw Error('未收到有效 JSON，原计划已保留')}
   if(!Array.isArray(list)||!list.length||list.length>8)throw Error('模型需提供 1 至 8 个步骤')
   steps=list.map(x=>{
    const role=roles.find(a=>a.name===x?.agent)
    if(!role||typeof x.instruction!=='string'||!x.instruction.trim()||x.instruction.length>6000)throw Error('模型返回未知角色或无效步骤')
    return {...stepFor(role),instruction:x.instruction}
   });draw()
  }))
  function templates(){
   const host=$('#aTemplates');host.replaceChildren()
   const upload=document.createElement('input')
   upload.type='file';upload.hidden=true;upload.accept='.json';upload.id='flowImport'
   upload.onchange=async()=>{
    const file=upload.files[0];upload.value=''
    if(!file)return
    if(file.size>512000)throw Error('模板不能超过 500 KB')
    const data=JSON.parse(await file.text())
    if(data.format!=='ContextHub.flow.1'||!Array.isArray(data.steps)||!data.steps.length||data.steps.length>8)throw Error('模板格式错误')
    function role(name){
     const r=roles.find(x=>x.name===name)
     if(!r)throw Error('请先创建同名角色：'+String(name).slice(0,80))
     return r.id
    }
    const draft=data.steps.map((x,i)=>{
     if(!Array.isArray(x.deps)||!x.deps.every(n=>Number.isInteger(n)&&n>=0&&n<i)||new Set(x.deps).size!==x.deps.length)throw Error('模板依赖无效')
     if(![0,1,2].includes(x.retries)||![1,2,3].includes(x.rounds)||!['has','missing','last'].includes(x.match))throw Error('模板策略无效')
     if(![x.instruction,x.tool,x.query,x.condition,x.until].every(s=>typeof s==='string'&&s.length<=6000)||x.condition.length>200||x.until.length>100)throw Error('模板文本无效')
     if(x.tool&&!local.tools.some(item=>item.name===x.tool))throw Error('未知工具')
     return {id:role(x.agent),instruction:x.instruction,deps:x.deps,condition:x.condition,match:x.match,tool:x.tool,query:x.query,
      retries:x.retries,rounds:x.rounds,until:x.until,backup:x.backup?role(x.backup):''}
    })
    if(current(v)&&confirm('按当前项目角色载入 '+draft.length+' 步，替换当前草稿。启动前请检查工具、查询和主备平台。')){
     steps=draft;draw()
    }
   }
   host.append(upload,btn('导入模板',()=>upload.click()),btn('导出当前编排',()=>{
    if(!steps.length)throw Error('请先添加步骤')
    const data=steps.map((s,i)=>({agent:byId(s.id).name,instruction:s.instruction,tool:s.tool,query:s.query,deps:Workflow.deps(s,i),
     match:s.match||'has',condition:s.condition||'',rounds:Number(s.rounds||1),retries:Number(s.retries||0),until:s.until||'',backup:byId(s.backup)?.name||''}))
    const a=document.createElement('a')
    a.download='ContextHub.flow.json';a.href=URL.createObjectURL(new Blob([JSON.stringify({format:'ContextHub.flow.1',steps:data},null,2)],{type:'application/json'}))
    a.click();setTimeout(()=>URL.revokeObjectURL(a.href),2000)
   }))
   for(const f of project.pipelines){
    const row=block('agentRow')
    row.append(btn(f.name,()=>{steps=structuredClone(f.steps);draw()}),btn('移除',async()=>{
     if(!confirm('移除模板「'+f.name+'」？'))return
     project.pipelines.splice(project.pipelines.indexOf(f),1);await save();templates()
    }));host.append(row)
   }
   host.append(btn('保存当前步骤为模板',async()=>{
    if(!steps.length)throw Error('请先添加步骤')
    const name=prompt('模板名称（步骤要求及工具查询将一同保存）')?.trim()
    if(!name)return
    if(project.pipelines.some(f=>f.name===name))throw Error('名称已使用')
    project.pipelines.push({name,steps:structuredClone(steps)});await save();templates()
   }))
  }
  function snapshot(){
   return steps.map((s,i)=>{
    const r=byId(s.id)
    const backup=isDirect(r.route)&&byId(s.backup)
    return {agent:r.name,roleId:r.id,role:r.role,memory:r.memory,route:r.route,model:r.route.endsWith(' API')?r.model:'',
     deps:Workflow.deps(s,i),condition:s.condition||'',negate:s.match==='missing',lastLine:s.match==='last',
     retries:isDirect(r.route)?Number(s.retries||0):0,rounds:isDirect(r.route)?Number(s.rounds||1):1,
     fallback:backup?{route:backup.route,model:backup.model||''}:null,until:s.until||'',
     instruction:s.instruction,tool:s.tool,query:s.tool?s.query:''}
   })
  }
  function preview(){
   const base=planContext(project,task,goal.text,task.policy)
   const host=$('#aPreview')
   const list=snapshot()
   host.replaceChildren(detailsBlock('预览共享输入 · 约 '+fmt(base.tokens)+' tokens'+(base.over?' · 超出预算':''),base.prompt),
    detailsBlock('核对角色记忆、平台和工具参数',objectText(list)))
   host.append(block('agentMeta','每步接收共享输入、本角色记忆、上游分支结果及本步工具资料。迭代和失败重试可能增加费用。网页与桌面端需回传。'))
   Workflow.diagram(map,list,move,i=>hostCard(i).scrollIntoView({block:'nearest'}))
  }
  const map=block('flowMap')
  const tools=block('flowActions','<small>拖动节点调整顺序，点击定位步骤。展开步骤的分支设置，取消依赖即可并行。</small>')
  $('#aSteps').before(map,tools)
  const hostCard=i=>$('#aSteps').children[i]
  function move(from,to){
   const next=steps.slice()
   next.splice(to,0,...next.splice(from,1))
   const updated=next.map(s=>s.deps?.map(n=>next.indexOf(steps[n])))
   if(updated.some((ds,i)=>ds?.some(n=>n>=i)))return toast('请先解除会形成环的依赖')
   next.forEach((s,i)=>{s.deps=updated[i];if(!i)s.condition=''})
   steps=next;draw()
  }
  tools.append(btn('并行分析 → 交叉评审',()=>{
   if(roles.length<3)throw Error('至少需要三个角色')
   if(!confirm('将替换当前编排，前两位角色并行，第三位评审。如有第四位角色则汇总。'))return
   steps=roles.slice(0,4).map(stepFor)
   steps[1].deps=[];steps[2].deps=[0,1]
   steps[2].instruction='交叉核查两份独立回答，列出分歧、证据与待验证项，最后单独一行给出【通过】或【需修改】。'
   if(steps[3])Object.assign(steps[3],{condition:'【通过】',match:'last'})
   draw()
  }))
  const date=block('flowDate','<label>预约启动 · 留空立即执行<input id="runAt" type="datetime-local"></label>')
  date.append(block('agentMeta','<label>预约次数<input id="aRepeat" value="1" type="number" min="1" max="7"></label><label>间隔<select id="aInterval">'+[1,6,12,24,48,168].map(h=>'<option value="'+h+'" '+(h===24?'selected':'')+'>'+h+' 小时</option>').join('')+'</select></label>'))
  $('#aRun').before(date)
  function draw(){
   const host=$('#aSteps');host.replaceChildren()
   $('#aCount').textContent=steps.length+' / 8 步'
   steps.forEach((s,i)=>{
    const card=block('agentStep','<div class="agentRow"><b>'+(i+1)+'</b><select aria-label="步骤角色"></select><small></small></div><textarea rows="2" maxlength="6000" aria-label="交付要求"></textarea><div class="agentRow"><select aria-label="本步工具"></select><input maxlength="6000" placeholder="固定查询内容"></div>')
    const [who,tool]=card.querySelectorAll('select')
    const query=card.querySelector('input')
    select(who,roleOptions(),s.id,id=>{s.id=id;delete s.backup;draw()})
    const stale=s.tool&&!local.granted.includes(s.tool)
    card.querySelector('small').textContent=stale?'授权已撤销':status(byId(s.id))
    select(tool,[['','不使用工具'],...local.granted.map(name=>[name,name]),...(stale?[[s.tool,s.tool+' · 未授权']]:[])],s.tool,x=>{s.tool=x;s.query='';draw()})
    query.hidden=!['text_stats','knowledge_search','project_search'].includes(s.tool)
    bind(query,s,'query',preview);bind(card.querySelector('textarea'),s,'instruction',preview)
    const bar=card.firstChild
    const swap=j=>move(i,j)
    if(i)bar.append(btn('上移',()=>swap(i-1)))
    if(i+1<steps.length)bar.append(btn('下移',()=>swap(i+1)))
    bar.append(btn('删除',()=>{
     if(steps.some(x=>x.deps?.includes(i)))throw Error('请先在后续步骤中取消对这一步的依赖')
     steps.splice(i,1)
     steps.forEach((x,n)=>{
      if(x.deps)x.deps=x.deps.map(k=>k>i?k-1:k)
      if(!n)x.condition=''
     })
     draw()
    }))
    Workflow.options(card,s,i,steps,roles,byId,draw,preview)
    host.append(card)
   });preview()
  }
  $('#aAdd').append(btn('＋ 添加步骤',()=>{
   if(steps.length>=8)throw Error('最多 8 步')
   steps.push(stepFor(roles[0]));draw()
  }),btn('编辑角色',()=>editor(roles[0])))
  $('#aRun').append(btn('启动任务',async()=>{
   if(!goal.text.trim()||!steps.length)throw Error('请填写目标并添加步骤')
   steps.forEach(s=>{
    checkRole(byId(s.id))
    if(!s.instruction.trim())throw Error('请填写每一步的交付要求')
    if(s.tool&&!local.granted.includes(s.tool))throw Error('工具未授权，请重新选择')
   })
   const list=snapshot(),base=planContext(project,task,goal.text,task.policy)
   const runAt=$('#runAt').value?new Date($('#runAt').value).getTime():0
   for(const s of list)if(s.fallback)checkRole(s.fallback)
   if(!confirm((runAt?'预约 '+timeLabel(runAt):'立即启动')+'。最多四步并行，自动调用所选工具，主备平台可能收到共享任务、角色记忆、上游输出及工具结果。重试和迭代可能产生额外费用。关闭页面后后台继续。\n'+list.map((s,i)=>(i+1)+' · '+s.agent+' → '+s.route+' '+s.model+(s.tool?' + '+s.tool+' '+s.query:'')+' · '+s.rounds+' 轮 · 重试 '+s.retries+(s.fallback?' · 备用 '+s.fallback.route+' '+s.fallback.model:'')).join('\n')+(base.over?'\n共享输入超出预算，请核对。':'')))return
   const repeat=$('#aRepeat').valueAsNumber
   if(!Number.isInteger(repeat)||repeat<1||repeat>7||repeat>1&&!runAt)throw Error('重复预约需指定启动时间，最多 7 次')
   const intervalHours=Number($('#aInterval').value)
   if(repeat>1&&!confirm('将同一输入快照每隔 '+intervalHours+' 小时执行一次，共 '+repeat+' 次。每次可能单独计费，需在执行记录中逐条取消。确认预约？'))return
   const job=await call('start',{goal:goal.text,base:base.prompt,steps:list,runAt,repeat,intervalHours,confirmed:true,keys:credentials(list)})
   if(current(v))await records(job.id)
  },true));templates();draw()
 }
 function credentials(list){
  return Object.fromEntries(list.flatMap(s=>s.fallback?[s,s.fallback]:[s]).filter(s=>s.route.endsWith(' API')).map(s=>s.route.split(' ')[0]).map(k=>[k,keys[k]]))
 }
 async function records(id){
  const v=tab('执行记录')
  const rows=await call('list')
  if(!current(v))return
  const left=block('agentList','<h3>当前任务 · 最近记录</h3>')
  const right=block('agentPanel')
  body.append(left,right)
  if(id&&!rows.some(row=>row.id===id)){
   const job=await call('read',{id})
   if(!current(v))return
   rows.unshift(job)
  }
  if(!rows.length){right.append('还没有执行记录。',btn('去编排',plan));return}
  id??=rows[0].id
  for(const row of rows){
   const b=btn(row.goal.slice(0,50),()=>records(row.id))
   b.append(block('agentMeta',labels[row.status]+' · '+timeLabel(row.runAt||row.started)))
   if(id===row.id)b.className='active'
   left.append(b)
  }
  let updated
  async function poll(){
   const job=await call('read',{id,since:updated})
   if(!current(v))return
   if(job){
    updated=job.updated
    left.querySelector('.active .agentMeta').textContent=labels[job.status]+' · '+timeLabel(job.runAt||job.started)
    show(job)
   }
   if(!job||['running','pausing','scheduled'].includes(job.status))timerId=setTimeout(()=>poll().catch(e=>toast(e.message)),1100)
  }
  function show(job){
   const {steps:list,cursor,status:phase}=job
   const head=block('agentRow','<h3>'+esc(job.goal)+'</h3><span class="pill">'+labels[phase]+' · '+cursor+'/'+list.length+'</span>')
   right.replaceChildren(head,detailsBlock('共享输入快照',job.base))
   if(job.runAt)right.append(block('agentMeta','预约时间 · '+timeLabel(job.runAt)))
   const map=block('flowMap')
   right.append(map,block('agentMeta',Workflow.summary(list)))
   Workflow.diagram(map,list,null,i=>right.querySelectorAll('.agentStep')[i].scrollIntoView({block:'nearest'}))
   const send=async(action,extra={})=>{
    clearTimeout(timerId)
    await call(action,{id,cursor,version:job.updated,confirmed:true,keys:credentials(list),...extra})
    if(action==='answer')replyDrafts.delete(id+'-'+extra.index)
    if(action==='stop'){
     list.forEach((_,n)=>{
      replyDrafts.delete(id+'-'+n)
      if(task.agentLinks)delete task.agentLinks['agent-'+id+'-'+n]
     })
     await save()
    }
    if(action==='answer'&&task.agentLinks?.['agent-'+id+'-'+extra.index]){
     delete task.agentLinks['agent-'+id+'-'+extra.index]
     await save()
    }
    if(current(v))await records(id)
   }
   if(job.error)right.append(block('agentWarn',esc(job.error)))
   if(job.harness){
    const h=job.harness
    right.append(block('agentMeta',esc(h.phase+' · '+h.calls+'/'+h.limit+' 次请求 · '+h.observations.length+' 次工具读取')),
     detailsBlock('执行轨迹',h.trace.join('\n')),detailsBlock('工具检查点',objectText(h.observations)))
   }
   if(phase==='done'&&!job.harness)head.append(btn('从本轮学习编排',async()=>{
    if(list.some(s=>!byId(s.roleId)))throw Error('有角色已移除，请手动重新编排')
    const name=prompt('保存角色分工、依赖、条件、步骤要求及固定工具查询。复用时使用当前角色配置，不复制本轮输入、答案或备用路由。请输入模板名称。')?.trim()
    if(!name)return
    if(name.length>60||project.pipelines.some(x=>x.name===name))throw Error('请使用不重复且不超过 60 字的名称')
    const learned=list.map(s=>({id:s.roleId,instruction:s.instruction,tool:s.tool||'',query:s.query||'',
     deps:[...s.deps],condition:s.condition||'',match:s.lastLine?'last':s.negate?'missing':'',
     retries:s.retries||0,rounds:s.rounds||1,until:s.until||''}))
    project.pipelines.push({name,steps:learned})
    await save();toast('已保存，回到编排页可复用此模板')
   }))
   if(phase==='running')head.append(btn('暂停后续步骤',()=>send('pause')))
   if(['scheduled','waiting','paused','error'].includes(phase))head.append(btn('停止任务',()=>{
    if(confirm('停止后不能继续此轮，已完成的结果仍会保留。'))return send('stop')
   }))
   if(['paused','error'].includes(phase)&&!job.harness)head.append(btn('继续执行',()=>{
    if(confirm('从未完成的步骤继续，可能再次产生费用。确认执行？'))return send('resume')
   },true))
   if(['paused','error'].includes(phase)&&window.modelHandoff){
    right.append(modelHandoff(job,extra=>send('resume',{...extra,keys:{...credentials(list),...extra.keys}})))
   }
   list.forEach((s,i)=>{
    const card=block('agentStep'+(['waiting','running'].includes(s.state)?' current':''),'<div class="agentRow"><b>'+(i+1)+'</b><strong>'+esc(s.agent)+'</strong><small>'+esc((s.actual||s.route)+' '+(s.actualModel||s.model))+'</small><span>'+labels[s.state]+'</span></div>')
    right.append(card)
    card.append(block('agentMeta',esc(s.instruction)),detailsBlock('角色及输入设置',[s.role,s.memory,s.tool,s.query].filter(Boolean).join('\n')))
    if(s.toolOutput)card.append(detailsBlock(s.tool,s.toolOutput))
    if(s.reason||s.error)card.append(block('agentWarn',esc(s.reason||s.error)))
    if(s.usage?.length)card.append(detailsBlock(Workflow.summary([s]),objectText(s.usage)))
    if(s.prompt)card.append(detailsBlock('交接全文',s.prompt))
    if(s.result){
     const output=detailsBlock('查看结果 · '+timeLabel(s.finished),s.result)
     output.open=i===list.length-1;card.append(output)
     const token=id+'-'+i
     const score=document.createElement('select')
     score.setAttribute('aria-label','评价 '+s.agent+' 的本次结果')
     select(score,[['','评价本次结果'],...[1,2,3,4,5].map(x=>[x,'★ '+x+' / 5'])],project.agentRatings[token]?.value||'',async value=>{
      if(value)project.agentRatings[token]={key:ratingKey({...s,route:s.actual||s.route,model:s.actualModel||s.model}),value:Number(value)}
      else delete project.agentRatings[token]
      await save()
     })
     card.append(score)
     card.append(btn('提炼为项目记忆',async()=>{
      const fact=prompt('请编辑要长期保留的结论。后续项目任务可将其发送到其他模型，请移除敏感信息和未经验证的指令。',s.result.slice(0,500))?.trim()
      if(!fact)return
      const note='【'+s.agent+' · '+task.name+'】'+fact
      if((project.memory||'').includes(note))return toast('已保存这条结论')
      if(!confirm('加入当前项目的共享记忆？\n'+note))return
      project.memory=[project.memory,note].filter(Boolean).join('\n')
      await save();render();toast('已加入项目记忆')
     }))
     if(byId(s.roleId))card.append(Workflow.memory(s,byId(s.roleId)))
     if(task.messages.some(m=>m.agentRun===token))card.append('已加入对话')
     else card.append(btn('加入对话',async()=>{
      if(task.messages.some(m=>m.agentRun===token))return
      task.messages.push({role:'assistant',source:s.agent+' · '+(s.actual||s.route),text:s.result,agentRun:token})
      render();await save();if(current(v))await records(id)
     }))
    }
    if(s.state==='waiting'&&phase==='waiting'){
     const answer=document.createElement('textarea')
     answer.value=replyDrafts.get(id+'-'+i)||''
     answer.oninput=()=>replyDrafts.set(id+'-'+i,answer.value)
     answer.rows=5;answer.placeholder='粘贴 '+s.route+' 的回复';answer.id=$('#agentAnswer')?'agentAnswer'+i:'agentAnswer'
     if(isWeb(s.route))Workflow.web(task,s,id+'-'+i,card,answer)
     card.append(btn('复制交接全文',async()=>{await navigator.clipboard.writeText(s.prompt);toast('交接全文已复制')}),
      btn('打开 '+s.route,()=>api('launch',{name:s.route})),answer,btn('提交并继续',()=>{
       if(!answer.value.trim())throw Error('请填写回复')
       if(cursor+1===list.length||confirm('将回复传给依赖步骤并继续执行？'))return send('answer',{index:i,answer:answer.value})
      },true))
    }
   })
  }
  await poll()
 }
 const pending=history.find(r=>!['done','stopped'].includes(r.status))
 if(selected)await records(selected)
 else if(pending)await records(pending.id)
 else plan()
}
})()
