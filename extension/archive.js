async function fingerprint(role,text){
 const bytes=new TextEncoder().encode(role+':'+text.replace(/\s+/g,''))
 const result=await crypto.subtle.digest('SHA-256',bytes)
 return Array.from(new Uint8Array(result),n=>n.toString(16).padStart(2,'0')).join('')
}

function visibleMessages(name,visible){
 if(name==='Gemini'&&!document.querySelector('user-query'))return geminiRows(visible)
 const [users,answers]={
  'ChatGPT Web':['[data-message-author-role="user"]','[data-message-author-role="assistant"]'],
  Gemini:['user-query','model-response'],
  Qwen:['.qwen-chat-message-user,.chat-message-user,.user-message,.user-message-content,[data-message-author-role="user"],.chat-user-message,[data-role="user"],.user-message-body','.qwen-chat-message-assistant,.chat-message-assistant,.assistant-message,.response-message-content,[data-message-author-role="assistant"],.chat-assistant-message,[data-role="assistant"],.response-message-body']
 }[name]
 const selector=users+','+answers
 const result=[]
 for(const node of document.querySelectorAll(selector)){
  if(node.parentElement.closest(selector)||!visible(node))continue
  const role=node.matches(users)?'user':'assistant'
  const el=node.querySelector(role==='user'?'.query-text,.whitespace-pre-wrap,.user-message-body,.chat-user-message-text,.user-message-content':'.markdown,message-content,.response-message-body,.qwen-markdown,.response-message-content')||node
  let text=el.innerText.trim()
  if(name==='Qwen'){
   const body=node.querySelector(role==='user'?'.user-message-content,.chat-user-message-text,.user-message-body':'.response-message-content,.response-message-body,.qwen-markdown')||el
   const clone=body.cloneNode(true)
   clone.querySelectorAll('button,[role=button],.message-actions,.thinking-content,script,style').forEach(x=>x.remove())
   if(role==='user')text=clone.textContent.trim()
   else if(body.querySelector('button,[role=button],.thinking-content'))text=clone.textContent.trim()
   else text=body.innerText.trim()
  }
  if(text)result.push({role,text})
 }
 return result
}

function watchConversation(job,send,say,visible){
 let previous='',since=0,working=false,known=job.url
 const timer=setInterval(async()=>{
  if(working||job.prompt)return
  const url=location.origin+location.pathname
  if(known&&known!==url){
   say('已离开关联会话，停止归档。请从同步管理重新打开。')
   clearInterval(timer);return
  }
  if(!known&&!/^\/(app|chat|c)\/[A-Za-z0-9_-]+\/?$/.test(location.pathname))return
  const streaming=[...document.querySelectorAll('[data-testid="stop-button"],button[aria-label*="Stop generating"],button[aria-label*="停止生成"],.result-streaming,[data-is-streaming="true"],.chat-prompt-stop-button,button[aria-label="停止"]')].find(visible)
  if(streaming&&visible(streaming)){since=Date.now();return}
  if(job.name==='Gemini'&&geminiControls(/停止回答|Stop response|Stop generating/i,visible).length){since=Date.now();return}
  const rows=visibleMessages(job.name,visible)
  if(job.name==='Gemini'&&job.echo&&rows.at(-1)?.role!=='assistant'){
   say('等待 Gemini 完整回答 · 已识别 '+rows.length+' 条消息')
   return
  }
  if(!rows.length)return
  const signature=JSON.stringify(rows)
  if(previous!==signature){previous=signature;since=Date.now();return}
  if(!since||Date.now()-since<3500)return
  working=true
  try{
   const hashes=await Promise.all(rows.map(m=>fingerprint(m.role,m.text)))
   // Anchor the transcript to the submitted prompt. Never import pre-existing turns.
   let start=0
   if(job.anchor){
    const [index,hash]=job.anchor.split(':')
    const matches=hashes.flatMap((h,i)=>h===hash?[i]:[])
    const prior=rows[+index]
    if(hashes[+index]===hash||prior?.originalText&&await fingerprint(prior.role,prior.originalText)===hash)start=+index+1
    else if(matches.length===1)start=matches[0]+1
    else {say('未能确认上次同步的位置，请加载历史记录后重试。');return}
   }
   if(job.echo){
    const echo=hashes.indexOf(job.echo,start)
    if(echo===-1){say('等待识别发送的原文。若网页折叠或改写了内容，请展开或手动录入。');return}
    if(['Qwen','Gemini'].includes(job.name)&&hashes.indexOf(job.echo,echo+1)!==-1){say('多条提问相同，无法确定本轮。');return}
    if(job.name==='Gemini'&&rows[echo+1]?.role!=='assistant'){say('等待本轮回答完成…');return}
    if(!known||job.recover)start=echo
    rows[echo]={echo:true}
   }else if(!job.anchor)return
   if(start>=rows.length){since=0;return}
   if(location.origin+location.pathname!==url)return
   const anchor=(rows.length-1)+':'+hashes.at(-1)
   const result=await send({action:'archive',url,events:rows.slice(start),prior:job.anchor,anchor})
   if(!result?.ok){
    say(result?.error||'工作空间暂未连接')
    if(result?.stop)clearInterval(timer)
    since=Date.now();return
   }
   known=url;job.anchor=anchor;job.echo=null;since=0
   say('已同步至原任务 · '+new Date().toLocaleTimeString()+'。继续在本对话中聊天即可。')
  }catch{say('无法联系原任务，请检查工作空间。');since=Date.now()}
  finally{working=false}
 },1000)
}
