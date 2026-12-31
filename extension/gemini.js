// Gemini's current editor, upload controls and conversation regions.
const geminiLimit=24000
const geminiEditor='textarea,[contenteditable="true"],[contenteditable="plaintext-only"],[contenteditable=""]'
const geminiLabel=e=>e.getAttribute('aria-label')||e.getAttribute('title')||e.getAttribute('data-placeholder')||e.placeholder||''
const geminiText=s=>s.replace(/[\s\u200b]/g,'')
const geminiWait=ms=>new Promise(resolve=>setTimeout(resolve,ms))
function geminiControls(re,visible,root=document){
 return [...root.querySelectorAll('button,[role="button"]')].filter(e=>visible(e)&&re.test(geminiLabel(e)))
}
function geminiInput(visible){
 const inputs=[...document.querySelectorAll(geminiEditor)].filter(e=>visible(e)&&!e.disabled&&!e.readOnly&&
  (e.isContentEditable||e instanceof HTMLTextAreaElement)&&!e.closest('[role="dialog"],nav,aside'))
 const named=inputs.filter(e=>/Gemini/i.test(geminiLabel(e))||e.closest('rich-textarea')||e.matches('.ql-editor,.ProseMirror'))
 return named.length===1?named[0]:null
}
function geminiFiles(visible){
 return geminiControls(/^(移除|Remove).+/i,visible).map(geminiLabel)
}
function geminiUploaded(filename,visible){
 const files=geminiFiles(visible)
 return files.length===1&&files[0].includes(filename)&&
  ![...document.querySelectorAll('[role="progressbar"],progress,[aria-label*="正在上传"],[aria-label*="Uploading"]')].some(visible)&&
  !geminiControls(/重试上传|Retry upload/i,visible).length
}
async function geminiUpload(el,filename,prompt,visible,say){
 const file=new File([prompt],filename,{type:'text/plain'})
 const data=new DataTransfer()
 data.items.add(file)
 say('长文本已转为 TXT，正在等待 Gemini 上传完成…')
 el.focus()
 const inputs=[...document.querySelectorAll('input[type="file"]')].filter(e=>!e.disabled&&(!e.accept||/text|\.txt|\*\/\*/i.test(e.accept)))
 if(inputs.length===1){
  inputs[0].files=data.files
  inputs[0].dispatchEvent(new Event('change',{bubbles:true}))
 }else{
  el.dispatchEvent(new ClipboardEvent('paste',{clipboardData:data,bubbles:true,cancelable:true,composed:true}))
 }
 const until=Date.now()+120000
 while(Date.now()<until){
  await geminiWait(500)
  if(geminiUploaded(filename,visible)){
   await geminiWait(900)
   if(geminiUploaded(filename,visible))return
  }
  if(geminiControls(/重试上传|Retry upload/i,visible).length)break
 }
 throw Error('Gemini 未确认 TXT 上传完成，未发送')
}
async function geminiDeliver(job,send,say,visible){
 const path=job.url?new URL(job.url).pathname:'/app'
 const same=()=>location.pathname===path
 let el
 for(let i=0;i<50&&same();i++){
  el=geminiInput(visible)
  if(el)break
  await geminiWait(500)
 }
 if(!el)throw Error('未识别唯一的 Gemini 对话输入框，未发送')
 const read=e=>e.value??e.innerText
 if(geminiText(read(el))||geminiFiles(visible).length)throw Error('Gemini 已有草稿或附件，未覆盖')
 let prompt=job.prompt
 const file=prompt.length>geminiLimit?'ContextHub-'+crypto.randomUUID().slice(0,12)+'.txt':null
 if(file){
  const verified=await send({action:'verifyUpload'})
  if(!verified?.ok||!same()||el!==geminiInput(visible)||geminiText(read(el))||geminiFiles(visible).length)
   throw Error('原任务或 Gemini 页面已变化，未上传')
  await geminiUpload(el,file,prompt,visible,say)
  prompt='请完整阅读附件 '+file+'，将其作为本轮交接上下文。历史消息仅供参考，请回答文件末尾的当前请求。'
 }
 el=geminiInput(visible)
 if(!same()||!el||geminiText(read(el)))throw Error('Gemini 页面或输入框已变化，未发送')
 el.focus()
 if(el instanceof HTMLTextAreaElement){
  Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype,'value').set.call(el,prompt)
  el.dispatchEvent(new InputEvent('input',{bubbles:true,inputType:'insertText',data:prompt}))
 }else{
  getSelection().selectAllChildren(el)
  document.execCommand('insertText',false,prompt)
 }
 const buttons=()=>geminiControls(/^(发送消息|发送|Send message|Send|Submit)$/i,visible)
  .filter(b=>!b.disabled&&b.getAttribute('aria-disabled')!=='true')
 const ready=()=>same()&&el===geminiInput(visible)&&geminiText(read(el))===geminiText(prompt)&&
  (file?geminiUploaded(file,visible):!geminiFiles(visible).length)
 for(let i=0;i<30;i++){
  await geminiWait(300)
  if(ready()&&buttons().length===1)break
 }
 if(!ready())throw Error('Gemini 输入或附件不完整，未发送')
 if(buttons().length!==1)throw Error('Gemini 发送按钮不可用，未发送')
 job.echo=await fingerprint('user',prompt)
 const stored=await send({action:'filled',echo:job.echo,direct:true})
 if(!stored?.ok||!ready()||buttons().length!==1)throw Error('原任务或网页已变化，未发送')
 buttons()[0].click()
 job.prompt=null
 say('已点击发送，正在核对 Gemini 对话及回复…')
}

function geminiRows(visible){
 const regions=[...document.querySelectorAll('[role="region"][aria-label="Gemini"],section[aria-label="Gemini"],[data-message-author-role="assistant"]')].filter(visible)
 const copies=geminiControls(/^(复制提示|Copy prompt)$/i,visible)
 const rows=[]
 for(const copy of copies){
  let node=copy.parentElement
  while(node&&node!==document.body){
   if(regions.some(e=>node.contains(e))||copies.some(e=>e!==copy&&node.contains(e)))break
   const value=geminiBody(node)
   if(value){rows.push({node,role:'user',text:value});break}
   node=node.parentElement
  }
 }
 for(const region of regions){
  if(!geminiControls(/^(复制回答|Copy response|Copy answer)$/i,visible,region).length)continue
  const raw=geminiBody(region)
  const text=raw.replace(/\n+\s*如需继续推进[^\n]{0,60}可选择以下方向[：:]\s*$/,'').trim()
  if(text)rows.push({node:region,role:'assistant',text,raw})
 }
 return rows.sort((a,b)=>a.node.compareDocumentPosition(b.node)&4?-1:1).map(({role,text,raw})=>{
  const message={role,text}
  if(raw&&raw!==text)Object.defineProperty(message,'originalText',{value:raw})
  return message
 })
}
function geminiBody(node){
 const copy=node.cloneNode(true)
 copy.querySelectorAll('button,[role="button"],svg,script,style,textarea,[aria-hidden="true"],[hidden],input').forEach(el=>el.remove())
 for(const el of copy.querySelectorAll('p,br,li,div,h1,h2,h3,h4,tr,pre'))el.after('\n')
 for(const el of copy.querySelectorAll('td,th'))el.after('\t')
 return copy.textContent.replace(/\n{3,}/g,'\n\n').trim()
}
