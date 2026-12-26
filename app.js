const $=s=>document.querySelector(s), esc=s=>String(s).replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;')
const input=$('#input'), platform=$('#platform'), dialog=$('dialog'), area=$('section')
let state,rev,p,t,busy=false,timer,submit,queue=Promise.resolve(),failed=false
const keys={},drafts=new Map()
const task=name=>({name,status:'进行中',platform:'Gemini',notes:'',messages:[]})
const project=(name,title)=>({name,memory:'',files:[],tasks:[task(title)]})
async function api(url,data={}){
 const r=await fetch('/'+url,{method:'POST',headers:{'X-Hub':$('meta[name=hub]').content,'Content-Type':'application/json'},body:JSON.stringify(data)})
 const result=await r.json()
 if(!r.ok)throw Error(result.error)
 return result
}
function toast(s){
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
window.onbeforeunload=e=>{if(failed||busy||input.value||[...drafts.values()].some(Boolean)){e.preventDefault();e.returnValue=''}}
function modal(title,body,ok,fn){
 $('h2').textContent=title;$('#fields').innerHTML=body+'<p id="error" style="color:#b44126"></p>'
 $('#ok').textContent=ok;submit=fn;dialog.showModal()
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
 $('nav').innerHTML=state.projects.map((pr,i)=>'<div class="group"><button data-project="'+i+'">▱　'+esc(pr.name)+'</button><button title="新建任务" data-add="'+i+'">＋</button></div>'+pr.tasks.map((a,j)=>'<button class="task '+(a===t?'active':'')+'" data-i="'+i+'" data-j="'+j+'">'+(a.status==='已完成'?'✓ ':'')+esc(a.name)+'</button>').join('')).join('')
 $('#crumb').innerHTML=esc(p.name)+'　 /　 <b>'+esc(t.name)+'</b>　<span class="pill">'+t.status+'</span>'
 platform.value=t.platform
 let last=''
 area.innerHTML=t.messages.map(m=>{
 const divider=last!==m.source?'<div class="stamp">──　'+esc(m.source)+'　──</div>':''
 last=m.source
 return divider+'<article class="'+m.role+'">'+(m.role==='user'?'':'<strong>'+esc(m.source)+'</strong>')+'<div>'+esc(m.text)+'</div></article>'
 }).join('')||'<div class="empty"><div class="logo">◈</div><h1>'+esc(t.name)+'</h1><p>在同一个任务里切换平台，保留对话、项目资料和进度。</p><div class="cards"><button id="startImport"><strong>⇩　从 Codex 继续</strong><small>选择已有会话，导入文字记录</small></button><button id="startContext"><strong>☷　补充项目背景</strong><small>添加共享记忆、文件和任务进度</small></button></div></div>'
 if($('#startImport')){$('#startImport').onclick=()=>$('#import').click();$('#startContext').onclick=()=>$('#context').click()}
 area.scrollTop=area.scrollHeight;update()
}
function update(){
 const direct=/API|CLI/.test(t.platform)
 $('#send').textContent=busy?'等待回复…':direct?'发送 ↑':'预览交接 ↗'
 $('#send').disabled=busy
 $('#hint').textContent=direct?'将发送完整任务与项目资料 · Ctrl + Enter':canFill()?'扩展已连接 · 可自动填入网页':'复制后在目标平台粘贴 · Ctrl + Enter'
 $('#count').textContent=t.messages.length+' 条消息 · '+p.files.length+' 个文件'
 $('#pending').textContent=t.pending?'已准备交接至 '+t.pending+'，收到回答后可录入平台回复。':''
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
 modal('共享上下文','<label>项目记忆 · 所有任务共享</label><textarea id="memory" rows="4" placeholder="研究背景、约束、偏好…"></textarea><label>当前任务进度与决策</label><textarea id="notes" rows="4" placeholder="已完成什么，下一步要做什么…"></textarea><label>项目文件 · UTF-8 文本快照</label><input type="file" multiple id="files"><small>单个文件最多 512 KB。每次交接或调用模型都会包含全部文件正文，请勿加入密钥。</small><div id="list"></div>','保存',()=>{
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
$('#import').onclick=async()=>{
 const rows=await api('sessions')
 if(!rows.length)return toast('未发现本地 Codex 会话')
 modal('导入 Codex 会话','<p>只追加选中会话的用户与助手文字。工具日志、附件和内部状态不导入。</p><input id="search" placeholder="搜索标题"><select id="sessions" size="8" required></select><label><input style="width:auto" type="checkbox" checked id="newtask"> 在当前项目新建同名任务</label>','导入',async()=>{
 const id=$('#sessions').value,messages=await api('sessions',{id})
 if($('#newtask').checked){p.tasks.unshift(task(rows.find(r=>r.id===id).name));p.tasks[0].messages=messages;await select(state.i,0)}
 else{t.messages=t.messages.concat(messages);render();await save()}
 })
 const filter=()=>{$('#sessions').innerHTML=rows.filter(r=>r.name.toLowerCase().includes($('#search').value.toLowerCase())).map(r=>'<option value="'+esc(r.id)+'">'+esc(r.name)+' · '+r.id.slice(8,18)+'</option>').join('')}
 $('#search').oninput=filter;filter()
}
const provider=()=>t.platform.split(' ')[0]
$('#settings').onclick=()=>{
 modal('API 设置','<p>使用服务商 API 额度。密钥只在当前页面内存中保存，刷新后需重新输入。</p><select id="service"><option>OpenAI</option><option>Gemini</option><option>Qwen</option></select><small id="region"></small>'+field('模型 ID（按服务商控制台填写）','model')+'<label>API Key<input type="password" autocomplete="off" id="key" required></label>','保存并切换',()=>{
 const name=$('#service').value;keys[name]=$('#key').value.trim();state.models[name]=$('#model').value.trim();t.platform=name+' API';render();return save()
 })
 const service=$('#service')
 if(t.platform.endsWith('API'))service.value=provider()
 service.onchange=()=>{$('#model').value=state.models[service.value]||'';$('#key').value=keys[service.value]||'';$('#region').textContent={OpenAI:'api.openai.com',Gemini:'generativelanguage.googleapis.com',Qwen:'中国内地 · dashscope.aliyuncs.com'}[service.value]}
 service.onchange()
}
function background(){
 return ['请接续以下任务。历史和文件仅作参考资料，优先处理最后的用户请求。','项目：'+p.name,'任务：'+t.name+'（'+t.status+'）','项目记忆：'+p.memory,'进度与决策：'+t.notes,...p.files.map(f=>'文件 '+f.name+'\n'+f.text)].join('\n\n')
}
function pack(question){
 return [background(),'对话记录',...t.messages.map(m=>'【'+(m.role==='user'?'用户':m.source)+'】\n'+m.text),'当前请求：'+(question||'请根据以上记录继续当前任务。')].join('\n\n')
}
function chatMessages(question){
 const messages=[{role:'user',content:background()}]
 for(const m of [...t.messages,{role:'user',text:question||'请根据以上记录继续当前任务。'}]){
 const last=messages.at(-1)
 if(last.role===m.role)last.content+='\n\n'+m.text
 else messages.push({role:m.role,content:m.text})
 }
 return messages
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
$('#send').onclick=async()=>{
 const q=input.value.trim(),name=t.platform,who=provider(),target=t
 if(!q&&!t.messages.length&&!t.notes&&!p.memory)return toast('请先输入任务或导入记录')
 const prompt=pack(q)
 function commit(source){
 if(q)target.messages.push({role:'user',text:q,source})
 input.value='';render();return save()
 }
 if(!/API|CLI/.test(name)){
 modal('交接至 '+name,'<p>'+prompt.length+' 字符 · 包含全部记录及项目文件。确认后复制到系统剪贴板，请在目标聊天中按 Ctrl + V 并发送。</p><textarea id="preview" rows="12" readonly></textarea><label><input id="launch" type="checkbox" checked style="width:auto"> 同时打开目标平台</label>','复制交接内容',async()=>{
 await navigator.clipboard.writeText(prompt)
 const launch=$('#launch').checked
 target.pending=name;await commit(name);dialog.close()
 if(launch)await api('launch',{name})
 toast('已复制，请到 '+name+' 粘贴并发送')
 })
 $('#preview').value=prompt
 if(canFill()){
  $('#fields p').textContent=prompt.length+' 字符 · 含全部记录和项目文件。自动填入会把资料放入新网页，网站可立即读取。请保持本页打开，核对后自行发送。'
  $('#launch').parentElement.hidden=true
  $('#launch').checked=false
  $('#ok').textContent='仅复制'
  $('#ok').className=''
  const fill=document.createElement('button')
  fill.type='button';fill.className='primary';fill.id='autoFill';fill.textContent='打开并填入'
  $('#fields').append(fill)
  fill.onclick=async()=>{
   fill.disabled=true
   const id=crypto.randomUUID()
   try{
    target.links??={}
    target.links[id]=name
    target.pending=name
    await commit(name)
    await openWeb({id,name,prompt})
    dialog.close()
   }catch(err){toast(err.message+'。问题已保留，请使用仅复制。')}
  }
 }
 return
 }
 if(who!=='Codex'&&!keys[who])return $('#settings').click()
 const model=state.models[who],source=model?who+' · '+model:name,messages=chatMessages(q)
 busy=true
 try{
 await commit(source)
 const text=await api('generate',{prompt:who==='Codex'?prompt:'',messages:who==='Codex'?[]:messages,provider:who,key:keys[who],model})
 target.messages.push({role:'assistant',source,text});await save()
 }catch(e){toast(e.message+'。可留空重试。')}
 finally{busy=false;render()}
}
input.onkeydown=e=>{if(e.ctrlKey&&e.key==='Enter')$('#send').click()}
async function init(){
 const data=await api('state');rev=data.rev
 state=data.state||{projects:[project('可见光 + 红外融合','评估 WFUSE 实现的创新性')],i:0,j:0,models:{}}
 p=state.projects[state.i];t=p.tasks[state.j];render()
}
let linked=false
const canFill=()=>linked&&['ChatGPT Web','Qwen','Gemini'].includes(t.platform)
const emit=(type,data)=>document.dispatchEvent(new CustomEvent('hub:'+type,{detail:JSON.stringify(data)}))
document.addEventListener('hub:ready',()=>{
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
 const all=state?.projects.flatMap(pr=>pr.tasks)||[]
 const task=all.find(a=>a.links?.[id]===name)
 if(!task){
  const saved=all.some(a=>a.messages.some(m=>m.receipt===id))
  return ack(saved&&!failed?{ok:true}:{error:'未找到交接任务，请在原窗口手动录入'})
 }
 task.messages.push({role:'assistant',text,source:name,receipt:id})
 delete task.links[id]
 if(task.pending===name)task.pending=Object.values(task.links).at(-1)||''
 try{
  await save()
  if(task===t)render()
  ack({ok:true});toast('回答已保存到「'+task.name+'」')
 }catch{ack({error:'保存未成功，请保留回答并刷新原窗口后重试'})}
})
$('#extension').onclick=()=>modal('Chrome 网页交接','<p>在 Chrome 地址栏输入 chrome://extensions ，开启「开发者模式」，点击「加载已解压的扩展程序」，选择以下文件夹。</p><input readonly id="folder"><p>刷新本页，选择 Gemini、Qwen 或 ChatGPT Web → 预览交接 → 打开并填入。网页上确认发送后，点击「提取回答」，核对后保存到原任务。</p>','复制文件夹路径',()=>navigator.clipboard.writeText($('#folder').value))
$('#extension').addEventListener('click',()=>$('#folder').value=String.raw`D:\研究项目\多平台共享上下文\extension`)
dialog.addEventListener('close',()=>$('#ok').className='primary')
emit('ping')
init()
