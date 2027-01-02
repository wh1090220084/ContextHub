const $=s=>document.querySelector(s), esc=s=>String(s).replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;')
const input=$('#input'), platform=$('#platform'), dialog=$('dialog'), area=$('section')
let state,rev,p,t,busy=false,timer,submit,queue=Promise.resolve(),failed=false
const keys={},drafts=new Map()
const advanced=$('#advanced')
try{advanced.open=sessionStorage.getItem('contextHub.advanced')==='open'}catch{}
advanced.ontoggle=()=>{
 try{sessionStorage.setItem('contextHub.advanced',advanced.open?'open':'closed')}catch{}
}
// An immediate reload can happen before the queued toggle event fires.
window.addEventListener('pagehide',advanced.ontoggle)
const task=name=>({name,status:'进行中',platform:'Gemini',notes:'',messages:[]})
const project=(name,title)=>({name,memory:'',files:[],tasks:[task(title)]})
async function api(url,data={},signal){
 const r=await fetch('/'+url,{method:'POST',signal,headers:{'X-Hub':$('meta[name=hub]').content,'Content-Type':'application/json'},body:JSON.stringify(data)})
 const result=await r.json()
 if(!r.ok)throw Error(result.error)
 return result
}
function toast(s){
 if($('#agentDesk').open){$('#agentError').textContent=s;return}
 if($('#studio').open){$('#labError').textContent=s;return}
 if(dialog.open){$('#error').textContent=s;return}
 clearTimeout(timer);$('#toast').textContent=s;$('#toast').hidden=false
 timer=setTimeout(()=>$('#toast').hidden=true,3800)
}
window.onunhandledrejection=e=>toast(e.reason.message)
function save(){
 const copy=structuredClone(state)
 $('#saved').textContent='正在保存…'
 queue=queue.then(async()=>{
  rev=await api('save',{state:copy,rev})
  $('#saved').textContent='已保存到本机'
 }).catch(e=>{failed=true;$('#saved').textContent='未保存 · 请导出后刷新';throw e})
 return queue
}
window.onbeforeunload=e=>{if(failed||busy||collabPending()||input.value||[...drafts.values()].some(Boolean)){e.preventDefault();e.returnValue=''}}
function modal(title,body,ok,fn){
 $('h2').textContent=title;$('#fields').innerHTML=body+'<p id="error" style="color:#b44126"></p>'
 $('#ok').disabled=false;$('#ok').textContent=ok;submit=fn;dialog.showModal()
}
$('#close').onclick=$('#cancel').onclick=()=>dialog.close()
$('form').onsubmit=async e=>{
 e.preventDefault();$('#ok').disabled=true
 try{if(await submit()!==false)dialog.close()}catch(err){toast(err.message)}finally{$('#ok').disabled=false}
}
const field=(title,id,value='')=>'<label>'+title+'<input required maxlength="160" pattern=".*\\S.*" id="'+id+'" value="'+esc(value)+'"></label>'
function select(i,j){
 if(t)drafts.set(t,input.value)
 state.i=i;state.j=j;p=state.projects[i];t=p.tasks[j]
 input.value=drafts.get(t)||'';drafts.delete(t);render();return save()
}
function render(){
 // Older workspaces used ChatGPT as an alias for the local Codex route.
 if(t.platform==='ChatGPT')t.platform='Codex CLI'
 $('nav').innerHTML=state.projects.map((pr,i)=>'<div class="group"><button data-project="'+i+'">▱　'+esc(pr.name)+'</button><button title="新建任务" data-add="'+i+'">＋</button></div>'+pr.tasks.map((a,j)=>'<button class="task '+(a===t?'active':'')+'" data-i="'+i+'" data-j="'+j+'">'+(a.status==='已完成'?'✓ ':'')+esc(a.name)+'</button>').join('')).join('')
 $('#crumb').innerHTML=esc(p.name)+'　 /　 <b>'+esc(t.name)+'</b>　<span class="pill">'+t.status+'</span>'
 platform.value=t.platform
 let last=''
 area.innerHTML=t.messages.map(m=>{
 const divider=last!==m.source?'<div class="stamp">──　'+esc(m.source)+'　──</div>':''
 last=m.source
 const log=Array.isArray(m.agentTrace)?'<details class="agentTrace"><summary>查看执行过程</summary>'+m.agentTrace.map(x=>'<div>'+esc(x)+'</div>').join('')+'</details>':''
 return divider+'<article class="'+m.role+'">'+(m.role==='user'?'':'<strong>'+esc(m.source)+'</strong>')+'<div>'+citationText(m)+'</div>'+log+proposalMarkup(m)+'</article>'
 }).join('')||'<div class="empty"><img class="logo" src="/assets/context-hub.svg" width="55" height="55" alt=""><div class="eyebrow">任务工作区</div><h1>'+esc(t.name)+'</h1><p>选择已有的客户端会话继续工作，或直接在下方输入新问题。</p><div class="cards"><button id="startImport"><strong>从 Codex 继续　↗</strong><small>导入历史或跟进新消息</small></button><button id="startBuddy"><strong>关联 WorkBuddy　↗</strong><small>支持 WorkBuddy 和 AI 版</small></button><button id="startContext"><strong>补充项目背景　＋</strong><small>添加文件、记忆与进度</small></button></div></div>'
 if($('#startImport')){$('#startImport').onclick=()=>importClient('Codex',true);$('#startBuddy').onclick=()=>importClient('WorkBuddy',true);$('#startContext').onclick=()=>$('#context').click()}
 area.scrollTop=area.scrollHeight;update()
}
function update(){
 deliveryRuntime.draw()
 input.placeholder='输入下一步任务，或直接交接已有记录…'
 const direct=/API|CLI/.test(t.platform)
 $('#send').textContent=busy?'等待回复…':'发送'
 $('#send').disabled=busy
 $('#hint').textContent=direct?'将发送完整任务与项目资料 · Ctrl + Enter':canFill()?'扩展已连接 · 可自动填入网页':'复制后在目标平台粘贴 · Ctrl + Enter'
 $('#count').textContent=t.messages.length+' 条消息 · '+p.files.length+' 个文件'
 $('#pending').textContent=t.pending==='WorkBuddy AI'?'':t.pending?'已准备交接至 '+t.pending+'，收到回答后可录入平台回复。':''
 syncBadge()
 updateBudget()
 libraryBadge()
 renderClients()
 collabBadge()
 evidenceBar()
 toolChips()
 renderBuddy()
 renderChannel()
 window.showTaskAgent?.()
}
$('nav').onclick=e=>{
 const d=e.target.dataset
 if(d.add!=null)modal('新建任务',field('任务名称','title'),'创建',()=>{
  state.projects[d.add].tasks.unshift(task($('#title').value.trim()));return select(+d.add,0)
 })
 else if(d.project!=null)select(+d.project,0)
 else if(d.i!=null)select(+d.i,+d.j)
}
$('#add').onclick=()=>modal('新建项目',field('项目名称','name')+field('第一个任务','title'),'创建',()=>{
 state.projects.unshift(project($('#name').value.trim(),$('#title').value.trim()));return select(0,0)
})
$('#edit').onclick=()=>{
 modal('编辑任务',field('所属项目名称（项目内共享）','name',p.name)+field('任务名称','title',t.name)+'<label>任务状态</label><select id="status"><option>进行中</option><option>暂停</option><option>已完成</option></select>','保存',()=>{
 p.name=$('#name').value.trim();t.name=$('#title').value.trim();t.status=$('#status').value;render();return save()
 })
 $('#status').value=t.status
}
platform.onchange=()=>{t.platform=platform.value;update();save()}
$('#context').onclick=()=>{
 let files=[...p.files]
 modal('共享上下文','<label>项目记忆 · 所有任务共享</label><textarea id="memory" rows="4" placeholder="研究背景、约束、偏好…"></textarea><label>当前任务进度与决策</label><textarea id="notes" rows="4" placeholder="已完成什么，下一步要做什么…"></textarea><label>项目文件 · UTF-8 文本快照</label><input type="file" multiple id="files"><small>单个文件最多 512 KB。文件可能随上下文发送，请勿加入密钥。</small><div id="list"></div>','保存',()=>{
 p.memory=$('#memory').value;t.notes=$('#notes').value;p.files=files;update();return save()
 })
 $('#memory').value=p.memory;$('#notes').value=t.notes
 function list(){$('#list').innerHTML=files.map((f,i)=>'<div class="file">'+esc(f.name)+' · '+f.text.length+' 字符<button type="button" data-file="'+i+'">移除</button></div>').join('')}
 list();$('#list').onclick=e=>{if(e.target.dataset.file!=null){files.splice(+e.target.dataset.file,1);list()}}
 $('#files').onchange=async e=>{
 $('#ok').disabled=true
 try{for(const f of e.target.files){
 if(f.size>524288)throw Error(f.name+' 超过限制')
 const text=new TextDecoder('utf-8',{fatal:true}).decode(await f.arrayBuffer())
 if(text.includes('\0'))throw Error('仅支持文本')
 files.push({name:f.name,text});list()
 }}finally{$('#ok').disabled=false}
 }
}
$('#attach').onclick=()=>{$('#context').click();$('#files').click()}
const provider=()=>t.platform.split(' ')[0]
$('#settings').onclick=()=>{
 const custom='自定义'
 let pending
 modal('API 设置',`<p>密钥默认仅在本页使用。保存到 Windows 后，刷新需重新启用。调用 API 可能产生费用。</p>
 <select id="service"><option>OpenAI</option><option>Gemini</option><option>Qwen</option><option value="自定义">自定义 · OpenAI 兼容</option></select><small id="region"></small>
 <div id="customFields"><label>接口地址（Base URL）<input id="baseUrl" placeholder="https://ai.example.org/v1" autocomplete="off"></label>
 <small>请核对单位提供的地址。发送时会向该地址提交任务上下文。修改地址会清空本次输入的密钥。</small></div>
 <label>API Key / Token<input type="password" autocomplete="off" id="key"></label>
 <div id="discover"></div>
 `+field('模型 ID（可手动填写）','model')+'<label><input type="checkbox" id="keepKey"> 将新密钥保存到 Windows 凭据管理器</label><div id="vaultActions"></div>','保存并切换',async()=>{
 const name=service.value,key=readToken(),model=$('#model').value.trim(),existing=active()
 if(key.startsWith('vault:'))throw Error('请填写真实密钥或启用已保存凭据')
 if($('#keepKey').checked&&!key)throw Error('请填写新密钥')
 if(!key&&!existing)throw Error('请填写密钥或启用已保存凭据')
 const keep=$('#keepKey').checked,raw=base.value.trim()
 const baseUrl=name===custom?await api('custom-api',{action:'validate',baseUrl:raw}):''
 const token=keep?await vault(name,baseUrl,'store',key):key||existing
 if(name===custom)state.customBaseUrl=baseUrl
 keys[name]=name===custom?{baseUrl,token}:token
 $('#key').value=''
 state.models[name]=model;t.platform=name+' API';render();return save()
 })
 const service=$('#service'),base=$('#baseUrl'),models=$('#discover')
 const vault=(provider,baseUrl,action,key)=>api(provider===custom?'custom-api':'vault',{provider,baseUrl,action,key,confirmed:true})
 const readToken=()=>$('#key').value.trim().replace(/^Bearer\s+/i,'')
 const active=()=>service.value!==custom?keys[service.value]:pending||(keys[custom]?.baseUrl===base.value.trim()?keys[custom].token:'')
 const resetKey=()=>{
  $('#key').value='';$('#keepKey').checked=false
  $('#key').placeholder=active()?'已启用 · 留空继续使用':'请输入密钥'
 }
 const choices=document.createElement('select')
 choices.hidden=true;choices.id='modelChoices'
 choices.onchange=()=>{$('#model').value=choices.value}
 models.append(actionButton('获取模型列表',async()=>{
  const token=readToken()||active(),baseUrl=base.value.trim()
  if(!token)throw Error('请先填写 Token 或启用已保存凭据')
  const ids=await api('custom-api',{action:'list',baseUrl,token})
  if(!models.isConnected||service.value!==custom||baseUrl!==base.value.trim()||token!==(readToken()||active()))return
  choices.replaceChildren(new Option('选择模型（'+ids.length+'）',''),...ids.map(id=>new Option(id,id)))
  choices.hidden=false
  if(ids.length===1){choices.selectedIndex=1;choices.onchange()}
 }),choices)
 base.oninput=()=>{pending=null;choices.hidden=true;resetKey()}
 $('#key').oninput=()=>{choices.hidden=true}
 if(t.platform.endsWith('API'))service.value=provider()
 service.onchange=()=>{
  $('#customFields').hidden=models.hidden=service.value!==custom
  base.value=state.customBaseUrl||'';base.oninput()
  $('#model').value=state.models[service.value]||''
  $('#region').textContent={OpenAI:'api.openai.com',Gemini:'generativelanguage.googleapis.com',Qwen:'中国内地 · dashscope.aliyuncs.com',自定义:'Chat Completions · Bearer Token'}[service.value]
 }
 for(const [action,label] of [['use','启用已保存凭据'],['forget','删除已保存凭据']]){
  $('#vaultActions').append(actionButton(label,async()=>{
   const provider=service.value,raw=base.value.trim()
   const url=provider===custom?await api('custom-api',{action:'validate',baseUrl:raw}):''
   if(action==='forget'&&!confirm('移除 Windows 中 ContextHub 保存的 '+(url||provider)+' 密钥？'))return
   const value=await vault(provider,url,action)
   if(action==='forget'&&(!url||keys[provider]?.baseUrl===url))delete keys[provider]
   if(service.value!==provider||raw!==base.value.trim())return
   if(url)pending=action==='use'?value:null
   else if(action==='use')keys[provider]=value
   resetKey()
  }))
 }
 service.onchange()
}
function background(){
 return ['请接续以下任务。历史和文件仅作参考资料，优先处理最后的用户请求。','项目：'+p.name,'任务：'+t.name+'（'+t.status+'）','项目记忆：'+p.memory,'进度与决策：'+t.notes,evidenceBlock(t),toolBlock(t),...p.files.map(f=>'文件 '+f.name+'\n'+f.text)].filter(Boolean).join('\n\n')
}
function pack(question){
 return [background(),'对话记录',...t.messages.map(m=>'【'+(m.role==='user'?'用户':m.source)+'】\n'+m.text),'当前请求：'+(question||'请根据以上记录继续当前任务。')].join('\n\n')
}
$('#export').onclick=()=>{
 const a=document.createElement('a');a.download=t.name+'.txt';a.href=URL.createObjectURL(new Blob([pack('')],{type:'text/plain'}));a.click();setTimeout(()=>URL.revokeObjectURL(a.href),2000)
}
$('#record').onclick=()=>{
 modal('录入平台回复',field('来源','source',t.pending||t.platform)+'<textarea id="reply" rows="10" required placeholder="在此粘贴平台的回答"></textarea>','加入对话',()=>{
 const text=$('#reply').value.trim();if(!text)throw Error('请粘贴回复')
 t.messages.push({role:'assistant',source:$('#source').value,text});t.pending='';render();return save()
 })
}
$('#send').onclick=()=>sendCurrent(false)
$('#buddyManual').onclick=()=>sendCurrent(true)
$('#channelManual').onclick=()=>sendCurrent(true)
async function sendCurrent(manual){
 if(busy||failed)return
 const q=input.value.trim(),name=t.platform,who=provider(),target=t
 if(!q&&!t.messages.length&&!t.notes&&!p.memory&&!t.refs?.length&&!t.assists?.length)return toast('请先输入任务或导入记录')
 const plan=planContext(p,t,q,t.policy)
 const {prompt,messages}=plan
 const route=deliveryRuntime.adapter(name)
 if(!manual&&route){
  if(!deliveryRuntime.allow(target,name))return
  if(isWeb(name)&&(!canFill()||!directExtension))return $('#extension').click()
  if(buddy(name)&&plan.over)return $('#budget').click()
  if(route.kind!=='API')return route.send(target,q,plan)
 }
 if(plan.over&&!(canFill()&&t.web?.[name]?.active&&t.web[name].url)&&!(buddy(name)&&localSources(t).some(s=>s.client===name&&s.active&&s.through))){
  $('#budget').click()
  return
 }
 function commit(source){
 if(q&&!commit.done)target.messages.push({role:'user',text:q,source})
 commit.done=true
 input.value='';render();return save()
 }
 if(!name.endsWith(' API')){
 let desktopPlan
 modal('交接至 '+name,'<p>'+describePlan(plan)+'。复制后请在目标聊天粘贴发送。</p><textarea id="preview" rows="12" readonly></textarea><label><input id="launch" type="checkbox" checked style="width:auto"> 同时打开目标平台</label>','复制交接内容',async()=>{
 const delivery=desktopPlan?.()||{plan}
 if(delivery.plan.over)throw Error('超出预算，请调整迁移设置')
 await navigator.clipboard.writeText(delivery.plan.prompt)
 const launch=$('#launch').checked
 if(buddy(name))await rememberDelivery(target,name,delivery.plan.prompt,delivery.id,delivery.context,delivery.through)
 target.pending=name;await commit(name);dialog.close()
 if(launch)await api('launch',{name})
 toast('已复制，请到 '+name+' 粘贴并发送')
 })
 $('#preview').value=prompt
 if(buddy(name))desktopPlan=buddyPreview(name,q,plan)
 if(canFill()){
  $('#launch').parentElement.hidden=true
  $('#launch').checked=false
  $('#ok').textContent='仅复制'
  $('#ok').className=''
  const fill=document.createElement('button')
  fill.type='button';fill.className='primary';fill.id='autoFill';fill.textContent='打开并填入'
  $('#fields').append(fill)
  const prepare=setupSyncPreview(name,q,plan)
  fill.onclick=async()=>{
   fill.disabled=true
   $('#ok').disabled=true
   const id=crypto.randomUUID()
   try{
    const job=await prepare(id)
    if(!job.sync){
     target.links??={}
     target.links[id]=name
    }
    target.pending=name
    await commit(name)
    await openWeb(job)
    dialog.close()
   }catch(err){toast(err.message+'。请使用仅复制。')}
   finally{$('#ok').disabled=false}
  }
 }
 return
 }
 if(!keys[who])return $('#settings').click()
 const model=state.models[who],source=model?who+' · '+model:name
 busy=true
 try{
 await commit(source)
 const text=await route.send(target,name,{prompt:'',messages,provider:who,key:keys[who],model})
 target.messages.push({role:'assistant',source,text});await save()
 }catch(e){toast(e.message)}
 finally{busy=false;render()}
}
input.onkeydown=e=>{if(e.ctrlKey&&e.key==='Enter')$('#send').click()}
async function init(){
 const data=await api('state');rev=data.rev
 state=data.state||{projects:[project('可见光 + 红外融合','评估 WFUSE 实现的创新性')],i:0,j:0,models:{}}
 p=state.projects[state.i];t=p.tasks[state.j];render();window.reconnectTasks?.()
}
let geminiReady=false,qwenReady=false,linked=false,directExtension=false
const canFill=()=>linked&&['ChatGPT Web','Qwen','Gemini'].includes(t.platform)
const emit=(type,data)=>document.dispatchEvent(new CustomEvent('hub:'+type,{detail:JSON.stringify(data)}))
document.addEventListener('hub:ready',e=>{
 const version=JSON.parse(e.detail)
 geminiReady=['0.5.3','0.6.0','0.6.1'].includes(version)
 qwenReady=['0.5.2','0.5.3','0.6.0','0.6.1'].includes(version)
 directExtension=['0.5.0','0.5.1','0.5.2','0.5.3','0.6.0','0.6.1'].includes(version)
 if(!directExtension&&!['0.3.1','0.4.0'].includes(version)){
  $('#extension').textContent='◇　请重新加载扩展'
  return
 }
 linked=true
 $('#extension').textContent='◈　Chrome 扩展已连接'
 if(t)update()
})
function openWeb(job){
 return new Promise((resolve,reject)=>{
  const receive=e=>{
   const r=JSON.parse(e.detail)
   if(r.id!==job.id)return
   clearTimeout(timer);document.removeEventListener('hub:opened',receive)
   r.ok?resolve():reject(Error(r.error||'无法打开网页'))
  }
  const timer=setTimeout(()=>{document.removeEventListener('hub:opened',receive);reject(Error('扩展未响应'))},6000)
  document.addEventListener('hub:opened',receive)
  emit('open',job)
 })
}
document.addEventListener('hub:return',async e=>{
 const {id,name,text}=JSON.parse(e.detail)
 const ack=result=>emit('saved:'+id,result)
 if(await receiveAgentReply(id,name,text,ack))return
 if(await receiveCollab(id,name,text,ack))return
 const all=state?.projects.flatMap(pr=>pr.tasks)||[]
 const task=all.find(a=>a.links?.[id]===name)
 if(!task){
  const saved=all.some(a=>a.messages.some(m=>m.receipt===id))
  return ack(saved&&!failed?{ok:true}:{error:'未找到交接任务，请在原窗口手动录入'})
 }
 task.messages.push({role:'assistant',text,source:name,receipt:id})
 const transfer=task.transfers?.find(r=>r.id===id)
 if(transfer)transfer.status='已收到回复'
 delete task.links[id]
 if(task.pending===name)task.pending=Object.values(task.links).at(-1)||''
 try{
  await save()
  if(task===t)render()
  ack({ok:true});toast('回答已保存到「'+task.name+'」')
 }catch{ack({error:'保存未成功，请保留回答并刷新原窗口后重试'})}
})
$('#extension').onclick=()=>modal('Chrome 网页交接','<p>在 Chrome 地址栏输入 chrome://extensions ，开启「开发者模式」，点击「加载已解压的扩展程序」，选择以下文件夹。已安装旧版请点扩展的重新加载按钮。</p><input readonly id="folder"><p>刷新本页，选择 Gemini、Qwen 或 ChatGPT Web。新版扩展 0.6.1 默认在后台标签页发送，并把回答自动带回原任务。请确认当前 Chrome 登录账号并保留两个页面。如需预览，请点「手动交接」。</p>','复制文件夹路径',()=>navigator.clipboard.writeText($('#folder').value))
$('#extension').addEventListener('click',async()=>{
 const folder=$('#folder')
 folder.readOnly=true;$('#ok').disabled=true
 const path=await api('extension-path')
 if(folder.isConnected){folder.value=path;$('#ok').disabled=false}
})
dialog.addEventListener('close',()=>$('#ok').className='primary')
