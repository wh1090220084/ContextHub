;(()=>{
 const desk=$('#trees'),body=$('#wtBody'),list=$('#wtList'),notice=$('#wtError')
 const error=e=>{notice.textContent=e.message}
 const short=id=>id.slice(0,9)
 let project,info,selected,epoch=0,view=0,poll,locked=false
 const checked=new Set()
 const request=(action,data={})=>api('worktrees',{owner:project.kbId,action,...data})
 const chosen=()=>info.rows.filter(r=>checked.has(r.id))
 function header(){
  $('#wtBase').textContent=project.name+'　/　'+info.target+' · '+short(info.head)+'　/　'+project.root
 }
 function side(){
  header()
  list.innerHTML=info.rows.map(r=>`<div class="wtItem ${selected===r.id?'chosen':''}">
   <input type="checkbox" aria-label="选择 ${esc(r.title)}" data-id="${esc(r.id)}" ${checked.has(r.id)?'checked':''}>
   <button data-id="${esc(r.id)}"><strong>${esc(r.title)}</strong><small>${esc(r.route)} · ${esc(r.status)}</small></button>
  </div>`).join('')
  const count=chosen().length
  $('#wtRun').textContent='并行执行所选 ('+count+')'
  $('#wtRun').disabled=!count||count>4
  $('#wtCompare').disabled=count!==2
 }
 function show(row){
  ++view
  selected=row.id;side()
  const running=row.status==='运行中'
  body.innerHTML=`<small>${esc(row.route)} ${esc(row.model)}　/　${esc(row.status)}</small><h3>${esc(row.title)}</h3>
   <p>${esc(row.goal||'可用外部编辑器完成开发，在独立分支提交后回到这里审核。')}</p>
   <pre>${esc(row.files||'未指定自动编辑文件')}</pre>
   <small>基准 ${esc(row.target)} · ${short(row.base)}</small><code>${esc(row.branch)}</code><code>${esc(row.path)}</code>
   <div class="wtBar"><button id="wtFolder">打开目录</button><button id="wtDiff">查看分支差异</button>
   <button id="wtPreview">审核合并</button><button id="wtRemove">移除目录</button>
   <button class="primary" id="wtOne">执行任务</button></div>
   <p>自动执行会在独立分支生成提交。手动编辑后请先自行提交，再查看差异。移除仅适用于干净且已合入主目录的工作区，保留分支。</p>
   <div id="wtReview"></div>`
  body.querySelectorAll('button').forEach(b=>b.disabled=running)
  $('#wtOne').disabled=running||!row.goal||!row.files||row.status==='已合并'
 }
 function createForm(){
  ++view
  selected=null;side()
  body.innerHTML=`<h3>从当前提交创建独立分支</h3>
   <p>基准 ${esc(info.target)} · ${short(info.head)}。未提交改动不会复制。请仅使用可信仓库，工作区之间共享 Git 数据和本机环境。</p>
   <label>工作区名称<input id="wtTitle" maxlength="80" placeholder="例如：融合模块对照实验"></label>
   <label>智能体<select id="wtRoute"></select></label>
   <label id="wtModelLabel">模型 ID（可选）<input id="wtModel" maxlength="160" placeholder="留空使用执行时的 API 设置"></label>
   <label>开发目标<textarea id="wtGoal" rows="3" maxlength="6000" placeholder="描述预期改动和验收条件"></textarea></label>
   <label>允许编辑的文件<textarea id="wtFiles" rows="3" placeholder="src/fusion.py"></textarea></label>
   <small>每行一个仓库相对路径，使用 / 分隔。最多 8 个已提交的 UTF-8 文本文件。只创建目录供外部开发时，目标和文件可留空。</small>
   <div class="wtBar"><button class="primary" id="wtCreate">创建工作区</button></div>`
  for(const option of platform.options)if(option.value.endsWith(' API')||option.value==='Codex CLI')$('#wtRoute').add(new Option(option.text,option.value))
  if([...$('#wtRoute').options].some(o=>o.value===t.platform))$('#wtRoute').value=t.platform
  $('#wtRoute').onchange=()=>{$('#wtModelLabel').hidden=$('#wtRoute').value==='Codex CLI';$('#wtModel').value=''}
  $('#wtRoute').onchange()
  $('#wtTitle').focus()
 }
 async function refresh(id,initial=false){
  const token=epoch
  const next=await request('list')
  if(token!==epoch||!desk.open)return
  info=next
  const row=info.rows.find(r=>r.id===id)
  if(row)show(row)
  else if(initial&&info.rows.length)show(info.rows[0])
  else if(initial||id)createForm()
  else side()
 }
 async function execute(items){
  const plans=items.map(r=>{
   if(!r.files||!r.goal||['运行中','已合并'].includes(r.status))throw Error('请勾选有目标和文件的未合并工作区')
   const provider=r.route.split(' ')[0],key=keys[provider],model=r.model||state.models[provider]
   if(provider!=='Codex'&&(!key||!model))throw Error('请先在 API 设置启用 '+provider+' 的模型和凭据')
   return {r,key,model}
  })
  const summary=plans.map(({r,key,model})=>[r.title+' → '+r.route+' '+(model||'')+' '+(key?.baseUrl||''),r.goal,r.files].join('\n')).join('\n\n')
  if(!confirm('将按以下目标发送指定文件完整内容，可能产生费用。Codex CLI 使用本机只读会话，可读取工作区其他资料。结果仅提交到独立分支，不运行生成代码。\n\n'+summary))return
  const token=epoch
  items.forEach(r=>r.status='运行中')
  side()
  const result=await Promise.allSettled(plans.map(({r,key,model})=>request('run',{id:r.id,version:r.updated,key,model})))
  if(token!==epoch)return
  await refresh(selected)
  notice.textContent=result.map((x,i)=>x.status==='rejected'?items[i].title+' · '+x.reason.message:'').filter(Boolean).join('　')
 }
 function diff(r,result){
  const node=document.createElement('div')
  node.className='wtPatch'
  node.innerHTML='<strong>'+esc(r.title)+' · '+short(result.tip)+'</strong><pre></pre>'
  const pre=node.querySelector('pre')
  for(const line of (result.diff||'没有变化').split('\n')){
   const span=document.createElement('span')
   span.className=line.startsWith('+')?'wtAdd':line.startsWith('-')?'wtDel':''
   span.textContent=line+'\n'
   pre.append(span)
  }
  if(result.truncated)node.append('仅显示前 25 万字符')
  return node
 }
 async function act(key){
  const row=info?.rows.find(r=>r.id===selected),id=row?.id
  const token=epoch,current=view
  if(key==='wtRefresh')return refresh(selected)
  if(key==='wtNew')return createForm()
  if(key==='wtCreate'){
   const value=s=>$(s).value.trim()
   const created=await request('create',{base:info.head,target:info.target,title:value('#wtTitle'),task:t.uid,route:value('#wtRoute'),model:value('#wtModel'),goal:value('#wtGoal'),files:value('#wtFiles')})
   if(token===epoch)await refresh(created)
  }
  if(key==='wtFolder')return request('open',{id})
  if(key==='wtOne'||key==='wtRun')return execute(key==='wtOne'?[row]:chosen())
  if(key==='wtRemove'&&confirm('移除独立目录 '+row.path+'？分支会保留。')){
   await request('remove',{id})
   if(token===epoch){checked.delete(id);await refresh(null,true)}
  }
  if(key==='wtCompare'){
   const items=chosen()
   const results=await Promise.all(items.map(r=>request('diff',{id:r.id})))
   if(epoch!==token)return
   ++view;selected=null;side()
   body.innerHTML='<h3>分支差异对比</h3><p>各自相对创建基准的修改。'+(items[0].base===items[1].base?'基准一致。':'注意，两边的基准提交不同。')+'</p><div class="wtPair"></div>'
   results.forEach((res,i)=>$('.wtPair').append(diff(items[i],res)))
  }
  if(key==='wtDiff'||key==='wtPreview'){
   const merge=key==='wtPreview'
   const result=await request(merge?'preview':'diff',{id})
   if(epoch!==token||current!==view)return
   const area=$('#wtReview')
   area.replaceChildren(merge?'合入 '+row.target+' · '+short(result.current)+' 的实际差异':'相对创建基准 '+short(row.base),diff(row,result))
   if(merge&&result.diff){
    const apply=document.createElement('button')
    apply.className='primary';apply.textContent='确认合并到 '+row.target
    apply.onclick=()=>guard(async()=>{
     if(!confirm('将审核过的改动合并到 '+row.target+' 并生成本地合并提交，不会推送。继续吗？'))return
     const {current,tip,tree}=result
     await request('merge',{id,current,tip,tree})
     if(epoch===token)await refresh(id)
    })
    area.append(apply)
   }
   area.scrollIntoView({block:'nearest'})
  }
 }
 async function guard(fn){
  if(locked)return
  const token=epoch
  locked=true;notice.textContent='';desk.setAttribute('aria-busy','true')
  try{await fn()}catch(e){if(epoch===token)error(e)}
  finally{if(epoch===token){locked=false;desk.removeAttribute('aria-busy')}}
 }
 desk.onclick=e=>{
  const b=e.target.closest('button')
  if(!b||b.id==='wtClose'||locked)return
  if(b.dataset.id)return show(info.rows.find(r=>r.id===b.dataset.id))
  if(b.id&&info)guard(()=>act(b.id))
 }
 list.onchange=e=>{
  const id=e.target.dataset.id
  if(e.target.checked)checked.add(id);else checked.delete(id)
  side()
 }
 $('#wtClose').onclick=()=>desk.close()
 desk.onclose=()=>{++epoch;clearInterval(poll);locked=false;desk.removeAttribute('aria-busy')}
 $('#treesOpen').onclick=()=>openTrees()
 window.openWorktree=id=>openTrees(id)
 function openTrees(id){
  if(!p.root){toast('请先关联 Git 仓库根目录');return $('#library').click()}
  t.uid??=crypto.randomUUID()
  project=p;project.kbId??=crypto.randomUUID()
  ++epoch;checked.clear();info=null;selected=null
  body.replaceChildren();list.replaceChildren();$('#wtBase').textContent=project.root
  desk.showModal()
  guard(async()=>{const token=epoch;await save();if(token===epoch)await refresh(id,true)})
  poll=setInterval(()=>{if(!locked&&info?.rows.some(r=>r.status==='运行中'))guard(()=>refresh(selected))},5000)
 }
})()
