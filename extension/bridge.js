if(location.origin==='http://127.0.0.1:8765' && location.pathname==='/'){
 const emit=(action,value)=>document.dispatchEvent(new CustomEvent('hub:'+action,{detail:JSON.stringify(value)}))
 document.addEventListener('hub:ping',()=>emit('ready',chrome.runtime.getManifest().version))
 document.addEventListener('hub:browser',async e=>{
  const {nonce,data}=JSON.parse(e.detail)
  try{emit('browser:'+nonce,await chrome.runtime.sendMessage({action:'browser',data}))}
  catch{emit('browser:'+nonce,{error:'请重新加载扩展和当前页面'})}
 })
 document.addEventListener('hub:open',async e=>{
  const job=JSON.parse(e.detail)
  try{emit('opened',{id:job.id,...await chrome.runtime.sendMessage({action:'open',job})})}
  catch{emit('opened',{id:job.id,error:'请刷新页面重新连接扩展'})}
 })
 chrome.runtime.onMessage.addListener((msg,sender,reply)=>{
  if(!['return','archive','verifyDelivery','deliveryIssue'].includes(msg.action))return
  const key='hub:saved:'+(msg.request||msg.id)
  const done=e=>{clearTimeout(timer);reply(JSON.parse(e.detail))}
  const timer=setTimeout(()=>{document.removeEventListener(key,done);reply({error:'请打开原工作空间再重试'})},8000)
  document.addEventListener(key,done,{once:true})
  emit(msg.action,msg)
  return true
 })
}
