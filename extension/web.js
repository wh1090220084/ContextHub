async function start(){
 const send=msg=>chrome.runtime.sendMessage(msg)
 const job=await send({action:'get'})
 if(!job?.name)return
 let [editors,answers,path]={
  'ChatGPT Web':['#prompt-textarea','[data-message-author-role="assistant"]','/'],
  Gemini:['rich-textarea [contenteditable="true"],.ql-editor[contenteditable="true"]','model-response message-content, model-response .markdown, model-response','/app'],
  Qwen:['textarea.message-input-textarea,textarea[placeholder="Ask"],textarea[placeholder*="Qwen"],.message-input [contenteditable="true"]','.qwen-chat-message-assistant,.chat-assistant-message,[data-role="assistant"],.response-message-body','/']
 }[job.name]
 const host=document.createElement('div')
 document.documentElement.append(host)
 const box=host.attachShadow({mode:'open'})
 box.innerHTML=`<style>
 :host{all:initial;position:fixed;top:74px;right:16px;z-index:2147483646;font:13px/1.6 system-ui;color:#22413b}
 div{width:250px;background:white;border:1px solid #bed8d0;box-shadow:0 6px 22px #102f2922;padding:14px;border-radius:14px}
 button,textarea{font:inherit;color:inherit;border:1px solid #dae7e4;border-radius:7px;background:white;padding:6px 9px;margin:3px;cursor:pointer}
 button:hover{background:#edf6f2}#save{color:white;background:#106657}#mini{float:right;padding:0 6px}
 textarea{width:96%;box-sizing:border-box;cursor:text}p{margin:10px 0;white-space:normal}
 </style><div><button id="mini">−</button><b>◈ ContextHub · </b><span></span>
 <section><p></p><button id="fill">重试填入</button><button id="read">提取回答</button>
 <article hidden><textarea rows="8" placeholder="检查提取内容，或粘贴回答"></textarea><button id="save">保存到原任务</button></article></section></div>`
 const $=q=>box.querySelector(q)
 const say=s=>$('p').textContent=s
 const issue=problem=>{
  say(problem)
  if(job.direct)send({action:'issue',problem}).catch(()=>{})
 }
 $('span').textContent=job.name
 $('#mini').onclick=()=>{$('section').hidden=!$('section').hidden;$('#mini').textContent=$('section').hidden?'+':'−'}
 const visible=e=>e.getClientRects().length&&getComputedStyle(e).visibility!=='hidden'
 const read=e=>e.value??e.innerText
 const clean=s=>s.replace(/\s+/g,'')
 function fill(){
  if(!job.prompt||location.pathname!==(job.url?new URL(job.url).pathname:path))return false
  const candidates=job.name==='Gemini'?[geminiInput(visible)].filter(Boolean):[...document.querySelectorAll(editors)].filter(e=>visible(e)&&!e.disabled&&!e.readOnly&&(e.isContentEditable||e instanceof HTMLTextAreaElement))
  const el=candidates[0]
  if(!el)return false
  if(job.name==='Qwen'&&candidates.length!==1)return false
  if(read(el).trim()){issue('已有草稿，未覆盖。请清空后重试填入。');job.direct=false;return true}
  el.focus()
  if(el instanceof HTMLTextAreaElement){
   Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype,'value').set.call(el,job.prompt)
   el.dispatchEvent(new InputEvent('input',{bubbles:true,inputType:'insertText',data:job.prompt}))
   if(job.name==='Qwen')el.dispatchEvent(new Event('change',{bubbles:true}))
  }else{
   const selection=getSelection()
   selection.selectAllChildren(el)
   document.execCommand('insertText',false,job.prompt)
  }
  const direct=job.direct
  job.direct=false
  setTimeout(async()=>{
   if(!el.isConnected||clean(read(el))!==clean(job.prompt)){
    say('未能验证完整内容，请核对输入框，必要时改用复制交接。')
    if(direct)send({action:'issue',problem:'无法核对网页输入，请检查目标标签页'}).catch(()=>{})
    return
   }
   const prompt=job.prompt
   job.prompt=null;$('#fill').hidden=true
   const stored=await send({action:'filled',echo:job.echo,direct}).catch(()=>null)
   if(direct){
    const selector={
     'ChatGPT Web':'button[data-testid="send-button"]',
     Gemini:'button.send-button,button[aria-label="Send message"],button[aria-label="发送消息"]',
     Qwen:'button[data-testid="send-button"],button[aria-label="Send"],button[aria-label="发送"],button.send-button'
    }[job.name]
    if(job.name==='Qwen'){
     for(let i=0;i<30&&!Array.from(document.querySelectorAll(selector)).some(b=>visible(b)&&!b.disabled&&b.getAttribute('aria-disabled')!=='true');i++)await new Promise(resolve=>setTimeout(resolve,150))
    }
    const buttons=[...document.querySelectorAll(selector)].filter(b=>visible(b)&&!b.disabled&&b.getAttribute('aria-disabled')!=='true')
    // Chromium contenteditable may render a blank paragraph as two line breaks.
    const normalize=s=>s.replaceAll('\r\n','\n').replaceAll('\u00a0',' ').replace(/\n{2,}/g,'\n\n').trim()
    if(stored?.ok&&buttons.length===1&&el.isConnected&&visible(el)&&normalize(read(el))===normalize(prompt)&&location.pathname===(job.url?new URL(job.url).pathname:path)){
     const originalPath=location.pathname
     const button=buttons[0]
     if(job.name==='Qwen'){
      const rect=button.getBoundingClientRect()
      const opts={bubbles:true,cancelable:true,composed:true,clientX:rect.x+rect.width/2,clientY:rect.y+rect.height/2,button:0,pointerType:'mouse'}
      for(const type of ['pointerdown','mousedown','pointerup','mouseup']){
       if(!button.isConnected||read(el)!==prompt)break
       button.dispatchEvent(new (type.startsWith('pointer')?PointerEvent:MouseEvent)(type,{...opts,buttons:type.endsWith('down')?1:0}))
      }
     }
     if(button.isConnected&&normalize(read(el))===normalize(prompt)&&location.pathname===originalPath)button.click()
     if(job.name==='Qwen')setTimeout(()=>{
      if(location.pathname!==originalPath||!el.isConnected||normalize(read(el))!==normalize(prompt))return
      const problem='Qwen 未确认送达，请检查登录和网页提示。不会自动重发。'
      say(problem)
      send({action:'issue',problem}).catch(()=>{})
     },8000)
     say('已点击发送，等待识别本轮消息并归档。')
    }else{
     say('无法确认唯一发送按钮或输入内容，请检查后手动发送。')
     send({action:'issue',problem:'网页发送未确认，请检查目标标签页'}).catch(()=>{})
    }
    return
   }
   say(job.sync?'已填入，请检查并发送。当前会话将自动归档。':'已填入，请检查并发送。回答完成后点「提取回答」，也可先选中部分文字。')
  },job.name==='Qwen'?900:350)
  return true
 }
 $('#fill').hidden=!job.prompt
 if(job.name==='Gemini'&&job.direct)$('#fill').hidden=true
 $('#fill').onclick=()=>{if(!fill())say('未找到新对话输入框，请确认登录状态。')}
 function latest(){
  const nodes=[...document.querySelectorAll(answers)].filter(visible)
  return nodes.at(-1)?.innerText.trim()||''
 }
 let selected='',previous=latest(),changed=0
 const monitor=setInterval(()=>{
  if(!$('article').hidden||$('#read').hidden){clearInterval(monitor);return}
  if(job.prompt)return
  const text=latest()
  if(text!==previous){changed=Date.now();previous=text;return}
  if(!changed||!text||Date.now()-changed<3500)return
  if(document.querySelector('[data-testid="stop-button"],button[aria-label*="Stop generating"],button[aria-label*="停止生成"]'))return
  $('article').hidden=false
  $('textarea').value=text
  say('检测到新回答，请确认已生成完毕。如有后续内容，点「提取回答」更新。')
  clearInterval(monitor)
 },1000)
 $('#read').onmousedown=e=>{selected=getSelection().toString().trim();e.preventDefault()}
 $('#read').onclick=e=>{
  if(!e.isTrusted)return
  const answer=selected||latest()
  selected=''
  $('article').hidden=false
  $('textarea').value=answer
  say(answer?'请核对回答是否完整，再保存。':'未识别回答，请选中文字再点提取，或直接粘贴。')
 }
 $('#save').onclick=async e=>{
  if(!e.isTrusted)return
  const text=$('textarea').value.trim()
  if(!text)return say('没有可保存的内容')
  $('#save').disabled=true
  try{
   const r=await send({action:'return',text})
   if(!r?.ok)throw Error(r?.error||'无法联系原任务')
   $('article').hidden=true;$('#read').hidden=true;$('#fill').hidden=true
   say('回答已保存到原任务。')
  }catch(err){say(err.message);$('#save').disabled=false}
 }
 if(job.sync){
  clearInterval(monitor)
  $('#read').hidden=true
  if(job.prompt)job.echo=await fingerprint('user',job.prompt)
  watchConversation(job,send,say,visible)
 }
 if(!job.prompt){say(job.sync?'等待关联会话中的新消息…':'回答完成后，点击提取回答。');return}
 say('正在等待新对话输入框…')
 if(job.name==='Gemini'&&job.direct){
  try{await geminiDeliver(job,send,say,visible)}
  catch(e){issue(e.message||'Gemini 发送失败，请核对网页')}
  return
 }
 if(job.name==='Qwen'){
  await new Promise(resolve=>setTimeout(resolve,1400))
  if(job.direct&&job.project&&!job.url&&!Array.from(document.querySelectorAll(editors)).some(e=>visible(e)&&read(e).trim())){
   try{path=await prepareQwenProject(job.project,visible)}
   catch(e){issue(e.message);return}
  }
 }
 for(let i=0;i<40;i++){
  if(fill())return
  await new Promise(resolve=>setTimeout(resolve,500))
 }
 issue('未找到新对话输入框，请登录后重试，或使用复制交接。')
}
start().catch(()=>{})

async function prepareQwenProject(name,visible){
 const sleep=ms=>new Promise(resolve=>setTimeout(resolve,ms))
 const find=(root,selector)=>Array.from(root.querySelectorAll(selector)).filter(visible)
 const label=e=>(e.getAttribute('aria-label')||e.title||e.innerText||'').trim()
 const controls='button,[role=button],a,[role=menuitem]'
 const folders=()=>find(document,'[class*="project-item"],[class*="project-list"] a,[class*="folder-item"],a[href*="/project/"],a[href*="/folder/"]').filter(e=>label(e)===name)
 const create=find(document,controls).filter(e=>/^(新建项目|创建项目|新建文件夹|New project|Create project|New folder)$/i.test(label(e)))
 if(!folders().length&&!create.length){
  if(find(document,'textarea.message-input-textarea').some(e=>e.value.trim()))throw Error('已有草稿，未覆盖。请清空后重试填入。')
  throw Error('未识别 Qwen 项目入口，未发送。请展开侧栏或手动交接。')
 }
 if(find(document,'textarea.message-input-textarea').some(e=>e.value.trim()))throw Error('已有草稿，未覆盖。请清空后重试填入。')
 const active=()=>find(document,'[class*="project-title"],[class*="folder-title"],main h1,main h2,[aria-current=page]').some(e=>label(e)===name)
 if(!folders().length){
  if(create.length!==1)throw Error('无法确认唯一的新建项目按钮，未发送')
  create[0].click()
  await sleep(550)
  const dialogs=find(document,'[role=dialog],.ant-modal').filter(e=>/项目|文件夹|project|folder/i.test(e.innerText))
  if(dialogs.length!==1)throw Error('请核对 Qwen 项目创建窗口，未发送')
  const fields=find(dialogs[0],'input:not([type]),input[type=text]')
  if(fields.length!==1||fields[0].value)throw Error('无法安全填写项目名，未发送')
  const field=fields[0]
  Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set.call(field,name)
  field.dispatchEvent(new Event('input',{bubbles:true}))
  await sleep(350)
  const ok=find(dialogs[0],'button').filter(b=>!b.disabled&&/^(创建|确定|创建项目|Create|Create project)$/i.test(label(b)))
  if(field.value!==name||ok.length!==1)throw Error('请核对项目名称，未发送')
  ok[0].click()
  for(let i=0;i<25&&!active()&&!folders().length;i++)await sleep(200)
 }
 if(!active()){
  const targets=folders()
  if(targets.length!==1)throw Error('未确认唯一的同名项目，未发送')
  targets[0].click()
  for(let i=0;i<25&&!active();i++)await sleep(200)
 }
 if(!active()||document.querySelector('.qwen-chat-message-user,.chat-user-message,[data-role=user]'))throw Error('未核对到项目内的空白对话，未发送')
 return location.pathname
}
