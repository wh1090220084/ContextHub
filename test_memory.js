const assert=require('node:assert/strict')
const {planContext,factsFor}=require('./memory.js')
const project={name:'WFUSE',memory:'infrared',files:[{name:'demo.py',text:'x=12345678'}]}
const task={name:'评估',status:'进行中',notes:'review',messages:[]}
const add=(text,role='assistant')=>task.messages.push({role,text,source:'Codex'})
add('目标是评价融合效果。','user')
add('已完成消融实验。方案 A 失败。决定采用方案 B。下一步收集图像。')
add('这是实验失败吗？')
assert.deepEqual(new Set(factsFor(task).map(f=>f.kind)),new Set(['目标与约束','进度','失败与风险','决策','下一步']))
const make=(mode,cfg={})=>planContext(project,task,'current request',{mode,budget:512,...cfg})
const full=make('full')
assert.equal(full.count,3)
assert.ok(full.prompt.includes('x=12345678'))
const custom=make('custom',{recent:0,files:false,memory:false,notes:false,extract:false})
for(const word of ['infrared','review','x=12345678','方案'])assert.ok(!custom.prompt.includes(word))
const id=factsFor(task).find(f=>f.kind==='决策').id
task.factEdits={[id]:{text:'corrected decision',pin:true}}
for(let i=0;i<150;i++)add('history '+i+' long details'.repeat(8))
const original=JSON.stringify(task)
assert.ok(make('full').over)
const smart=make('smart')
assert.ok(smart.prompt.includes('corrected decision'))
assert.ok(!smart.over&&smart.omitted>0)
assert.ok(smart.messages.at(-1).content.includes('current request'))
assert.ok(make('lean').count<=4&&!make('lean').fileCount)
assert.equal(JSON.stringify(task),original)
add('opening'+'长'.repeat(50000)+'end')
const clipped=make('smart')
assert.ok(!clipped.over&&clipped.clipped)
assert.ok(clipped.prompt.includes('opening')&&clipped.prompt.includes('end'))
assert.ok(clipped.messages.some(m=>m.content.includes('中间内容已省略')))
const history={...task,factEdits:{},messages:[
 {role:'assistant',text:'目标是仅留在原会话',source:'Codex',origin:'existing'},
 {role:'assistant',text:'legacy reply',source:'Codex'},
 {role:'assistant',text:'other thread',source:'Codex',origin:'another'},
 {role:'assistant',text:'external reply',source:'Gemini'}
]}
const resume={through:0,url:'existing',includeBackground:true,legacyCodex:true}
const first=planContext(project,history,'next',{mode:'full'},resume)
assert.deepEqual(first.originals,[2,3])
assert.ok(first.prompt.includes('infrared')&&first.prompt.includes('x=12345678'))
assert.ok(!first.prompt.includes('仅留在原会话')&&!first.prompt.includes('legacy reply'))
const follow=planContext(project,history,'next',{mode:'full'},{through:3,url:'existing'})
assert.deepEqual(follow.originals,[3])
assert.ok(!follow.prompt.includes('infrared')&&!follow.prompt.includes('x=12345678'))
console.log('Four modes, extraction, edits, budget and preservation PASS')
