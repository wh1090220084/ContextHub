const fmt=n=>n.toLocaleString('zh-CN')
function describePlan(plan){
 return (plan.over?'超出预算，请调整设置 · ':'')+modes[plan.mode]+' · 约 '+fmt(plan.tokens)+' / '+fmt(plan.budget)+' tokens · 消息 '+plan.count+'/'+plan.total+(plan.clipped?'（首尾节选）':'')+' · 文件 '+plan.fileCount+'/'+plan.fileTotal+' · 摘录 '+plan.facts
}
function updateBudget(){
 if(!t)return
 const plan=planContext(p,t,input.value.trim(),t.policy)
 renderBudget(plan)
 $('#budget').textContent=modes[plan.mode]+' · ≈ '+fmt(plan.tokens)+' tokens'
 $('#budget').classList.toggle('over',plan.over)
 $('#budget').title=describePlan(plan)
 if(t.platform==='Gemini'&&geminiReady&&!t.web?.Gemini?.delivery){
  $('#hint').textContent=plan.prompt.length>24000?'本轮实际发送超过 24,000 字符时自动上传交接 TXT':'保留本页和目标网页以自动同步'
 }
 $('#facts').textContent='◇　任务记忆 · '+factsFor(t).filter(f=>!f.hidden).length
 if(/API|CLI/.test(t.platform))$('#hint').textContent=plan.over?'超出预算，点击迁移设置调整':plan.clipped?'最近一条消息仅保留首尾 · 点击预算预览':plan.omitted||plan.skipped.length?'将省略 '+plan.omitted+' 条原文、'+plan.skipped.length+' 个文件 · 点击预算预览':'Ctrl + Enter 发送'
}
let delayed
input.addEventListener('input',()=>{clearTimeout(delayed);delayed=setTimeout(updateBudget,250)})
function wideDialog(){
 dialog.classList.add('wide')
 dialog.addEventListener('close',()=>dialog.classList.remove('wide'),{once:true})
}
$('#budget').onclick=()=>{
 const cfg={...defaults,...t.policy}
 const options={memory:'项目记忆',notes:'进度与决策',extract:'任务摘录',files:'项目文件'}
 modal('迁移设置','<div class="modes">'+Object.entries(modes).map(([key,label])=>'<button type="button" data-mode="'+key+'">'+label+'</button>').join('')+'</div><p id="strategy"></p><div id="controls"><label>本任务输入预算（估算 Token）<input type="number" id="limit" required min="128" max="2000000"></label><div id="custom"><label>最近消息条数<input type="number" min="0" max="100000" id="recent" required></label>'+Object.entries(options).map(([key,label])=>'<label><input type="checkbox" id="opt-'+key+'"> '+label+'</label>').join('')+'</div></div><p id="stats"></p><progress></progress><small id="skip"></small><label>新会话预览 · 已关联网页会在交接时单独计算增量</label><textarea rows="8" readonly id="planText"></textarea><small>按文字和符号估算，实际用量取决于模型。预算仅限本次输入，请为输出和网页已有记录预留空间。导出任务始终保留全部原文。</small>','保存设置',async()=>{
  t.policy={...cfg}
  updateBudget()
  await save()
 })
 wideDialog()
 $('#limit').value=cfg.budget
 $('#recent').value=cfg.recent
 for(const key in options)$('#opt-'+key).checked=cfg[key]
 function preview(){
  const custom=cfg.mode==='custom'
  $('#custom').hidden=!custom
  $('#recent').disabled=!custom
  cfg.budget=$('#limit').valueAsNumber||0
  cfg.recent=$('#recent').valueAsNumber||0
  for(const key in options)cfg[key]=$('#opt-'+key).checked
  $('#strategy').textContent={
   smart:'优先保留原文。超出预算时保留锁定记忆、关键摘录和近期消息，剩余空间用于完整文件。',
   full:'保留全部消息和文件，超出预算时阻止发送。可增加预算或切换模式。',
   lean:'仅保留基础资料、锁定记忆、最多 8 条其他摘录和最近 4 条消息，省略文件。',
   custom:'指定资料类型和消息上限。未选择的资料仍可能出现在聊天原文中。'
  }[cfg.mode]
  document.querySelectorAll('[data-mode]').forEach(b=>b.classList.toggle('active',b.dataset.mode===cfg.mode))
  const plan=planContext(p,t,input.value.trim(),cfg)
  $('#planText').value=plan.prompt
  $('#stats').textContent=describePlan(plan)
  $('#stats').classList.toggle('over',plan.over)
  $('#fields progress').max=Math.max(1,cfg.budget)
  $('#fields progress').value=plan.tokens
  $('#skip').textContent=plan.skipped.length?'未包含的文件：'+plan.skipped.join('、'):''
 }
 $('.modes').onclick=e=>{if(e.target.dataset.mode){cfg.mode=e.target.dataset.mode;preview()}}
 $('#controls').oninput=preview
 preview()
}
$('#facts').onclick=()=>{
 const edits=structuredClone(t.factEdits||{})
 const rows=factsFor(t,edits)
 modal('任务记忆','<p>从本任务的历史原文按关键词提取。建议和实验结论可能混在一起，请核对来源。编辑后自动锁定，排除只作用于摘录，不会删除聊天原文。</p><select id="category"><option value="">全部分类</option>'+categories.map(([kind])=>'<option>'+kind+'</option>').join('')+'</select><div id="factList"></div><button type="button" id="more">显示更多</button>','保存记忆',async()=>{
  t.factEdits=edits
  updateBudget()
  await save()
 })
 wideDialog()
 let limit=15
 const overview=document.createElement('details')
 overview.open=true
 overview.className='source'
 $('#category').before(overview)
 function summary(){
  overview.innerHTML='<summary>任务摘要 · 各类优先显示锁定或最近一条</summary>'
  for(const [kind] of categories){
   const candidates=rows.filter(f=>!f.hidden&&f.kind===kind)
   const f=candidates.find(r=>r.pin)||candidates[0]
   if(!f)continue
   const line=document.createElement('p')
   line.textContent=kind+'　'+f.text+'　#'+(f.n+1)
   overview.append(line)
  }
  overview.hidden=overview.children.length===1
 }
 summary()
 function list(){
  const filter=$('#category').value
  const selected=rows.filter(f=>!filter||filter===f.kind)
  const holder=$('#factList')
  holder.replaceChildren()
  for(const f of selected.slice(0,limit)){
   const card=document.createElement('div')
   card.className='source'
   const origin=t.messages[f.n]
   card.innerHTML='<span class="pill">'+f.kind+'</span>　'+esc(f.source)+' · 第 '+(f.n+1)+' 条消息<textarea rows="2" maxlength="600"></textarea><label><input type="checkbox" class="pin"> 锁定</label><label><input type="checkbox" class="hide"> 排除</label><details><summary>查看来源</summary><div></div></details>'
   const text=card.querySelector('textarea'),pin=card.querySelector('.pin'),hide=card.querySelector('.hide')
   text.value=f.text;pin.checked=!!f.pin;hide.checked=!!f.hidden
   card.querySelector('details').ontoggle=e=>{card.querySelector('details div').textContent=e.target.open?origin.text:''}
   function change(){
    if(!text.value.trim())hide.checked=true
    f.text=text.value;f.pin=pin.checked;f.hidden=hide.checked
    edits[f.id]={text:f.text,pin:f.pin,hidden:f.hidden}
    summary()
   }
   text.oninput=()=>{pin.checked=true;hide.checked=false;change()}
   pin.onchange=()=>{if(pin.checked)hide.checked=false;change()}
   hide.onchange=()=>{if(hide.checked)pin.checked=false;change()}
   holder.append(card)
  }
  if(!selected.length)holder.textContent='暂无匹配的摘录。可在共享上下文中手动添加进度与决策。'
  $('#more').hidden=selected.length<=limit
 }
 $('#category').onchange=()=>{limit=15;list()}
 $('#more').onclick=()=>{limit+=15;list()}
 list()
}
