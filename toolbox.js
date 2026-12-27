const toolsRequest=(action,data={})=>api('tools',{action,...data})
function proposedCall(message){
 if(message.role!=='assistant'||!message.text.includes('"hub_tool"'))return
 for(const line of message.text.split('\n')){
  if(line.length>16000||!line.includes('"hub_tool"'))continue
  try{
   const data=JSON.parse(line)
   const item=t.assists?.find(s=>s.kind==='proposal'&&s.code===data.hub_tool)
   if(item&&data.arguments&&typeof data.arguments==='object'&&!Array.isArray(data.arguments)){
    return {item,args:data.arguments}
   }
  }catch{}
 }
}
function proposalMarkup(message){
 const proposal=proposedCall(message)
 return proposal?'<button class="inspectProposal" type="button">检查调用建议 · '+esc(proposal.item.title)+'</button>':''
}
area.addEventListener('click',e=>{
 if(!e.target.classList.contains('inspectProposal'))return
 const index=[...area.querySelectorAll('article')].indexOf(e.target.closest('article'))
 const suggestion=proposedCall(t.messages[index])
 if(suggestion)openTools('tools',suggestion)
})
function toolChips(){
 const host=$('#toolChips')
 host.replaceChildren()
 const items=t.assists||[]
 if(items.length)host.append(actionButton('任务工具 · '+items.length+' 项 · 约 '+fmt(estimate(toolBlock(t)))+' tokens　管理',()=>openTools('active')))
}
function objectText(x){return JSON.stringify(x,null,2)}
function makeExample(schema){
 if(schema.default!==undefined)return schema.default
 if(schema.enum?.length)return schema.enum[0]
 if(schema.type==='object')return Object.fromEntries(Object.entries(schema.properties||{}).map(([key,s])=>[key,makeExample(s)]))
 if(schema.type==='array')return []
 if(schema.type==='boolean')return false
 if(['integer','number'].includes(schema.type))return schema.minimum??0
 return ''
}
function expandArgs(value,q,prev){
 if(typeof value==='string')return value.replace(/\{\{(question|previous)\}\}/g,(_,key)=>key==='question'?q:prev)
 if(Array.isArray(value))return value.map(v=>expandArgs(v,q,prev))
 if(value&&typeof value==='object')return Object.fromEntries(Object.entries(value).map(([k,v])=>[k,expandArgs(v,q,prev)]))
 return value
}
function parseArgs(raw){
 let obj
 try{obj=JSON.parse(raw)}catch{throw Error('请输入有效的 JSON 参数')}
 if(!obj||Array.isArray(obj)||typeof obj!=='object')throw Error('参数必须为 JSON 对象')
 return obj
}
function toolCard(title,subtitle){
 const card=document.createElement('div')
 card.className='toolCard'
 const heading=document.createElement('b')
 heading.textContent=title
 const sub=document.createElement('small')
 sub.textContent=subtitle
 card.append(heading,sub)
 return card
}
function toolAction(text,fn,primary=false){
 const btn=actionButton(text,async()=>{if($('#error'))$('#error').textContent='';await fn()})
 if(primary)btn.classList.add('primary')
 return btn
}
function runItem(row){
 return {id:row.id,kind:'result',title:row.server+' / '+row.tool,time:timeLabel(row.ts),text:row.result}
}
$('#toolbox').onclick=()=>openTools()
async function openTools(initial='tools',suggestion=null){
 const project=p,target=t
 project.kbId??=crypto.randomUUID()
 target.uid??=crypto.randomUUID()
 await save()
 if(project!==p||target!==t)return
 const owner=project.kbId
 const call=(action,options={})=>toolsRequest(action,{owner,...options})
 modal('工具与技能','<small id="toolTitle"></small><div id="toolTabs"></div><div id="toolsBody"></div>','完成',()=>{})
 wideDialog();dialog.classList.add('toolsDialog')
 dialog.addEventListener('close',()=>dialog.classList.remove('toolsDialog'),{once:true})
 $('#cancel').hidden=true
 dialog.addEventListener('close',()=>$('#cancel').hidden=false,{once:true})
 const title=$('#toolTitle'),body=$('#toolsBody'),tabs=$('#toolTabs')
 let servers=await call('list'),screen=0,executing=false
 const cap=await call('capabilities')
 const draft=[]
 if(!body.isConnected)return
 function label(){
  const mode=target.platform
  const detail=mode==='Codex CLI'?(cap.codex?'CLI 已检测到':'CLI 未检测到'):mode.endsWith(' API')?(keys[provider()]?'已填密钥':'待配置密钥'):isWeb(mode)&&linked?'Chrome 扩展已连接':'手动交接'
  title.textContent=project.name+' / '+target.name+'　·　'+mode+'　·　'+detail+'　·　'+(target.assists||[]).length+' 项随任务发送'
 }
 const selected=item=>(target.assists||[]).some(r=>r.id===item.id)
 async function attach(item){
  target.assists??=[]
  if(selected(item))target.assists=target.assists.filter(r=>r.id!==item.id)
  else target.assists.push(item)
  render();label();await save()
 }
 function include(item,active=false){
  const button=toolAction(selected(item)?'从任务移除':'加入当前任务',async()=>{
   await attach(item)
   if(active)await show('active')
   else button.textContent=selected(item)?'从任务移除':'加入当前任务'
  })
  button.classList.add('attachTool')
  return button
 }
 function output(row){
  const item=runItem(row)
  const card=toolCard(item.title,(row.ok?'完成':'失败')+' · '+item.time+' · '+row.elapsed+' ms'+(row.task===target.uid?' · 当前任务':' · 同项目其他任务'))
  card.append(detailsBlock('查看输出',item.text))
  if(row.ok)card.append(include(item))
  return card
 }
 async function refresh(key){
  servers=await call('list')
  let changed=false
  for(const task of project.tasks){
   if(!task.assists)continue
   const keep=task.assists.filter(x=>x.kind!=='proposal'||servers.some(s=>s.id===x.server&&s.granted.includes(x.tool)))
   if(keep.length!==task.assists.length){task.assists=keep;changed=true}
  }
  if(changed){render();label();await save()}
  await show(key)
 }
 function resolveStep(step){
  const server=servers.find(s=>s.id===step.server)
  if(!server||!server.granted.includes(step.tool))throw Error('工具已移除或没有授权：'+step.tool)
  return server
 }
 async function executeStep(step,q,prev){
  const server=resolveStep(step)
  const args=step.literal?step.args:expandArgs(step.args,q,prev)
  const text='项目「'+project.name+'」将连接 '+server.name+' 并调用 '+step.tool+'\n'+objectText(server.argv)+'\n\n实际参数\n'+objectText(args)
  const preview=detailsBlock('服务入口与参数',text)
  preview.open=true;body.append(preview)
  preview.scrollIntoView({block:'nearest'})
  const risk=server.remote?'以上参数将发送给远程服务。':'服务拥有本机进程权限。'
  if(!confirm(text+'\n\n'+risk+'输出将保存在项目执行记录中。确认运行？')){
   preview.remove();return null
  }
  const report=document.createElement('p')
  report.textContent='正在执行 '+step.tool+' …'
  body.append(report)
  const row=await call('call',{...step,args,task:target.uid,confirmed:true,token:tokens.get(server.id)})
  const card=output(row)
  report.replaceWith(card);card.querySelector('details').open=true
  card.scrollIntoView({block:'nearest'})
  return row
 }
 async function run(steps,question){
  if(executing)return
  if(!steps.length)throw Error('请先添加工作流步骤')
  steps.forEach(resolveStep)
  let prev=''
  executing=true
  try{
   for(const step of steps){
    if(!body.isConnected||!dialog.open)break
    const result=await executeStep(step,question,prev)
    if(!result?.ok)break
    prev=result.result
   }
  }finally{executing=false}
 }
 function edit(server,tool,proposed=null){
  ++screen;body.replaceChildren()
  const schema=tool.inputSchema||{type:'object'}
  const card=toolCard(server.name+' / '+tool.name,tool.description||'无描述')
  card.append(detailsBlock('参数定义',objectText(schema)))
  const editor=document.createElement('textarea')
  editor.id='toolArgs';editor.rows=6
  const args=makeExample(schema)
  if(args&&typeof args==='object'&&(args.query===''||args.text===''))args[args.query===''?'query':'text']='{{question}}'
  editor.value=objectText(proposed||args)
  const note=document.createElement('small')
  note.textContent='{{question}} 使用当前问题，{{previous}} 使用工作流上一步的文字输出。不要填写密码或密钥。'
  const q=document.createElement('textarea')
  q.rows=2;q.value=input.value||target.name;q.placeholder='当前问题'
  if(proposed){
   note.textContent='参数由模型建议，请检查内容及工具影响。这里不会替换模板变量。'
   q.hidden=true
  }
  const step=()=>({server:server.id,tool:tool.name,args:parseArgs(editor.value),literal:!!proposed})
  card.append(editor,note,q,toolAction('预览并执行',()=>run([step()],q.value),true),
    toolAction('加入工作流',()=>{
     if(draft.length>=6)throw Error('工作流最多 6 步')
     draft.push(step());return show('flows')
    }),toolAction('返回工具',()=>show('tools')))
  body.append(card)
 }
 function tools(){
  body.innerHTML='<p>按项目授权。调用前逐次确认实际参数，选中的工具结果才会加入模型输入。服务权限不等同于进程沙箱。</p>'
  for(const server of servers){
   const h=document.createElement('h3')
   h.textContent=server.name+' · '+server.tools.length
   body.append(h)
   for(const tool of server.tools){
    const enabled=server.granted.includes(tool.name)
    const card=toolCard(tool.name,tool.description||'无描述')
    if(enabled){
     card.append(toolAction('配置调用',()=>edit(server,tool),true))
     const item={kind:'proposal',id:'tool:'+server.id+':'+tool.name,server:server.id,tool:tool.name,
      title:server.name+' / '+tool.name,text:(tool.description||'')+'\n'+JSON.stringify(tool.inputSchema||{})}
     card.append(toolAction(selected(item)?'取消共享定义':'共享工具定义',async()=>{
      if(!selected(item)){
       if(!confirm('把以下工具说明和参数定义加入任务？模型只能建议，不会自动运行。\n'+item.text))return
       target.toolCounter=(target.toolCounter||0)+1
       item.code='T'+target.toolCounter
      }
      await attach(item);await show('tools')
     }))
    }
    card.append(toolAction(enabled?'撤销授权':'授权本项目',async()=>{
     await call('grant',{server:server.id,tool:tool.name,enabled:!enabled})
     await refresh('tools')
    }))
    body.append(card)
   }
  }
 }
 const tokens=new Map()
 dialog.addEventListener('close',()=>{
  tokens.clear()
  const auth=body.querySelectorAll('input[type=password]')
  auth.forEach(el=>el.value='')
 },{once:true})
 function manage(){
  body.innerHTML='<p>登记后手动发现工具。仅使用可信服务，地址和参数明文保存，请勿包含凭据。</p>'
  for(const server of servers){
   const card=toolCard(server.name,server.tools.length+' 个工具 · 已授权 '+server.granted.length)
   card.append(detailsBlock(server.remote?'查看远程地址':'查看启动参数',objectText(server.argv)))
   if(server.remote){
    const auth=document.createElement('input')
    auth.type='password';auth.autocomplete='off';auth.placeholder='Bearer Token（可选，仅本次工具窗口有效）'
    auth.value=tokens.get(server.id)||''
    auth.oninput=()=>tokens.set(server.id,auth.value.trim())
    card.append(auth)
   }
   if(server.id!=='local'){
    card.append(toolAction('发现工具',async()=>{
     if(!confirm((server.remote?'将连接远程服务':'将以当前系统用户启动以下程序')+'并读取工具清单。成功后需重新授权。\n'+objectText(server.argv)))return
     await call('discover',{server:server.id,confirmed:true,token:tokens.get(server.id)})
     await refresh('services')
    },true),toolAction('移除服务',async()=>{
     if(!confirm('移除服务和相关授权？保留历史输出。'))return
     await call('remove',{server:server.id});await refresh('services')
    }))
   }
   body.append(card)
  }
  const form=toolCard('登记本地服务','填写 .py、.js、.mjs、.cjs 或 .exe 文件绝对路径。Python 和 Node 入口自动选择解释器。')
  form.insertAdjacentHTML('beforeend','<input id="srvName" placeholder="服务名称"><input id="srvPath" placeholder="本机入口文件路径"><textarea id="srvArgs" rows="2" aria-label="启动参数">[]</textarea>')
  form.append(toolAction('登记服务',async()=>{
   let args
   try{args=JSON.parse($('#srvArgs').value)}catch{throw Error('请填写有效的 JSON 数组')}
   await call('register',{name:$('#srvName').value,path:$('#srvPath').value.trim().replace(/^"|"$/g,''),args})
   await refresh('services')
  },true))
  body.append(form)
  const remote=toolCard('登记远程服务','公网 HTTPS（443）· 支持 Bearer 认证。登记后在对应服务填写令牌，仅向该服务发送。')
  remote.insertAdjacentHTML('beforeend','<input id="remoteName" placeholder="远程服务名称"><input id="remoteURL" placeholder="https://example.com/mcp">')
  remote.append(toolAction('登记远程服务',async()=>{
   const url=$('#remoteURL').value.trim()
   if(!url)throw Error('请填写服务地址')
   await call('register',{name:$('#remoteName').value,url})
   await refresh('services')
  },true))
  body.append(remote)
 }
 async function skillList(version){
  body.innerHTML='<p>读取本机 .codex/skills 和 .agents/skills 中的 SKILL.md。确认后仅共享文字，不运行脚本，不附带资源文件。</p><input id="skillSearch" placeholder="筛选技能"><label>也可以选择自己的 Markdown 说明<input id="skillUpload" type="file" accept=".md"></label><div id="availableSkills"></div>'
  const list=$('#availableSkills')
  const preview=(name,text,id)=>{
   if(version!==screen)return
   const card=toolCard(name,'请核对内容，可编辑后将副本加入任务。不会修改原文件。')
   const editor=document.createElement('textarea')
   editor.rows=12;editor.value=text;editor.id='skillText'
   card.append(editor,toolAction('应用技能',async()=>{
    if(!editor.value.trim())throw Error('技能说明不能为空')
    const item={kind:'skill',title:name,id:'skill:'+id,text:editor.value}
    target.assists=(target.assists||[]).filter(r=>r.id!==item.id)
    await attach(item);await show('active')
   },true),toolAction('返回列表',()=>show('skills')))
   body.replaceChildren(card)
  }
  $('#skillUpload').onchange=async e=>{
   const f=e.target.files[0]
   if(!f)return
   if(f.size>131072||!f.name.toLowerCase().endsWith('.md'))throw Error('请选择不超过 128 KB 的 Markdown 文件')
   const text=await f.text()
   preview(f.name,text,await digest(text))
  }
  const rows=await call('skills')
  if(version!==screen)return
  const search=$('#skillSearch')
  if(!search)return
  const draw=()=>{
   list.replaceChildren()
   for(const row of rows.filter(s=>s.name.toLowerCase().includes(search.value.toLowerCase()))){
    list.append(hit(row.name,row.location+' / skills',async()=>preview(row.name,await call('skill',{id:row.id}),row.id)))
   }
  }
  search.oninput=draw;draw()
 }
 function flows(){
  body.innerHTML='<p>在「工具」中配置调用后添加步骤。按顺序执行，每一步单独确认。取消或失败会停止后续步骤。</p>'
  const card=toolCard('当前工作流 · '+draft.length+' 步','保存时会保留参数模板，不保存实际问题。')
  draft.forEach((step,i)=>{
   const row=toolCard((i+1)+' · '+(servers.find(s=>s.id===step.server)?.name||'已移除')+' / '+step.tool,'')
   row.append(detailsBlock('查看参数模板',objectText(step.args)),toolAction('删除步骤',()=>{draft.splice(i,1);flows()}))
   if(i)row.append(toolAction('上移',()=>{[draft[i-1],draft[i]]=[draft[i],draft[i-1]];flows()}))
   card.append(row)
  })
  if(draft.length){
   const q=document.createElement('textarea');q.value=input.value||target.name;q.rows=2
   const name=document.createElement('input');name.placeholder='流程名称';name.id='flowName'
   card.append(q,name,toolAction('保存到项目',async()=>{
    if(!name.value.trim())throw Error('请输入流程名称')
    project.flows??=[]
    project.flows.push({name:name.value.trim(),steps:structuredClone(draft)})
    await save();flows()
   }),toolAction('执行工作流',()=>run(structuredClone(draft),q.value),true))
  }else card.append(toolAction('选择工具',()=>show('tools')))
  body.append(card)
  for(const [i,flow] of (project.flows||[]).entries()){
   const item=toolCard(flow.name,flow.steps.map(s=>s.tool).join(' → '))
   item.append(toolAction('载入',()=>{
    if(draft.length&&!confirm('替换当前步骤？'))return
    draft.splice(0,draft.length,...structuredClone(flow.steps));flows()
   }),toolAction('移除流程',async()=>{
    if(!confirm('移除此流程？'))return
    project.flows.splice(i,1);await save();flows()
   }))
   body.append(item)
  }
 }
 async function show(key){
  if(executing)return toast('请等待当前调用结束')
  if(!body.isConnected)return
  const version=++screen
  tabs.replaceChildren();body.replaceChildren();label();$('#error').textContent=''
  for(const [k,text] of Object.entries({tools:'工具',services:'MCP 服务',skills:'Skills',flows:'工作流',history:'执行记录',active:'任务输入'})){
   const b=toolAction(text,()=>show(k));b.classList.toggle('active',k===key);tabs.append(b)
  }
  if(key==='tools')tools()
  if(key==='services')manage()
  if(key==='skills')await skillList(version)
  if(key==='flows')flows()
  if(key==='history'){
   const rows=await call('history')
   if(version!==screen)return
   body.append('本项目最近 100 次调用。仅保留输出和状态，不保存实际输入参数。')
   rows.forEach(row=>body.append(output(row)))
  }
  if(key==='active'){
   body.append('以下资料随当前任务发送，也用于多模型协作。移除后不再加入新输入，已有消息和历史快照不变。')
   for(const item of target.assists||[]){
    const card=toolCard(item.title,(item.kind==='skill'?'技能说明':item.kind==='proposal'?'工具定义 '+item.code:'工具结果')+' · 约 '+fmt(estimate(item.text))+' tokens')
    card.append(detailsBlock('查看正文',item.text),include(item,true));body.append(card)
   }
   body.append(toolAction('前往多模型协作',()=>{dialog.close();$('#collab').click()}))
  }
  body.scrollTop=0
 }
 await show(initial)
 if(suggestion){
  const server=resolveStep(suggestion.item)
  edit(server,server.tools.find(r=>r.name===suggestion.item.tool),suggestion.args)
 }
}
