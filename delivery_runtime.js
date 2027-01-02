// Delivery lifecycle for direct chat and transfers. Adapters retain native recovery logic.
const deliveryRuntime=(()=>{
 const labels={sending:'正在发送',waiting:'等待回复',unknown:'送达待核对',attention:'回传待核对',permission:'等待授权',done:'已收到回复',unsent:'未发送',stopped:'停止等待'}
 const terminal=new Set(['done','unsent','stopped'])
 const transitions={
  sending:['waiting','unknown','done','unsent','stopped','permission','attention'],
  waiting:['permission','attention','done','stopped'],
  permission:['waiting','attention','done','stopped'],
  unknown:['waiting','permission','attention','done','stopped','unsent'],
  attention:['waiting','permission','done','stopped']
 }
 const adapters=[
  {kind:'网页',match:is=>['Gemini','Qwen','ChatGPT Web'].includes(is),send:(a,q,plan,entry)=>deliverWeb(a,a.platform,q,plan,entry)},
  {kind:'桌面',match:n=>n==='Qwen 桌面版',send:(...args)=>sendQwen(...args)},
  {kind:'桌面',match:n=>buddy(n),send:(...args)=>sendBuddy(...args)},
  {kind:'CLI',match:n=>isCodexChat(n),send:(...args)=>sendCodexChat(...args)},
  {kind:'API',match:n=>n.endsWith(' API'),send:(...args)=>generate(...args)}
 ]
 const adapter=name=>adapters.find(a=>a.match(name))
 const page=crypto.randomUUID()
 function status(run){
  if(run.page!==page&&run.state==='waiting'&&run.kind==='CLI')return 'attention'
  return run.state==='sending'&&run.page!==page?'unknown':run.state
 }
 function draw(){
  const latest=t?.deliveries?.[0],button=$('#deliveryHistory')
  button.hidden=!latest
  if(latest)button.textContent=latest.name+' · '+labels[status(latest)]+' ›'
 }
 function publish(task,run){
  if(task===t)draw()
  document.dispatchEvent(new CustomEvent('hub:run',{detail:{id:run.id,platform:run.name,state:run.state,at:run.events.at(-1).at}}))
 }
 function begin(task,name,id=crypto.randomUUID()){
  const runs=task.deliveries??=[]
  if(runs.some(r=>r.id===id))throw Error('本轮已登记，请核对原会话')
  const run={name,id,kind:adapter(name).kind,page,state:'sending',events:[{state:'sending',at:Date.now()}]}
  runs.unshift(run)
  task.deliveries=runs.filter((r,i)=>i<30||(!terminal.has(r.state)&&i<45))
  publish(task,run)
  return id
 }
 function mark(task,id,next){
  const run=task.deliveries?.find(r=>r.id===id)
  if(!run||!transitions[run.state]?.includes(next))return false
  run.state=next
  run.events.push({state:next,at:Date.now()})
  if(run.events.length>24)run.events.splice(1,1)
  publish(task,run)
  return true
 }
 async function generate(task,name,payload){
  const id=begin(task,name,payload.request)
  await save()
  try{
   const result=await api('generate',{...payload,deliveryId:id})
   mark(task,id,'done')
   return result
  }catch(e){
   mark(task,id,task.deliveries.find(r=>r.id===id)?.state==='waiting'?'attention':'unknown')
   await save()
   throw Error(e.message+'。请先核对本轮结果，系统不会自动重发')
  }
 }
 function allow(task,name){
  const last=task.deliveries?.find(r=>r.name===name)
  return !last||!['unknown','attention','permission','stopped'].includes(status(last))||
   confirm(name+' 上次发送或回传未核实。请先检查原会话和用量。确定要发起新请求吗？')
 }
 function history(id){
  const html=t.deliveries.filter(r=>!id||r.id===id).map(r=>'<div class="railGroup"><strong>'+esc(r.name)+' · '+esc(labels[status(r)])+'</strong><small>'+esc(r.kind)+' · '+esc(r.id)+'</small>'+
   r.events.map(e=>new Date(e.at).toLocaleString()+'　'+esc(labels[e.state])).join('<br>')+
   (status(r)!==r.state?'<br>页面已重新打开，请检查原会话。':'')+'</div>').join('')
  modal('本任务收发记录','<p>仅记录直接发送与迁移直发。停止等待不撤回消息。送达或回传待核对时，请先查看原平台，避免重复计费。</p>'+html,'关闭',()=>{})
 }
 return {status,labels,adapter,generate,allow,begin,mark,draw,history}
})()
document.querySelector('#deliveryHistory').onclick=()=>deliveryRuntime.history()
