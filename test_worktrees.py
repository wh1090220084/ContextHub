"""Exercise real local worktrees and concurrent offline agents, without touching user projects."""
import json
import tempfile
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

import app
import worktrees as wt


def setup(tmp):
    app.DATA=tmp/'hub'
    root=tmp/'示例 项目'
    root.mkdir()
    wt.git(root,'init','-b','main')
    wt.git(root,'config','user.name','Test')
    wt.git(root,'config','user.email','test@example.org')
    for name in ('a.py','b.py'):
        (root/name).write_text('before\n',encoding='utf8')
    wt.git(root,'add','.')
    wt.git(root,'commit','-m','initial')
    project=dict(name='demo',root=str(root),kbId='owner',memory='',files=[],tasks=[
        dict(name='demo',uid='task',status='进行中',notes='',platform='Gemini',messages=[])])
    app.route('/save',dict(rev=0,state=dict(i=0,j=0,models={},projects=[project])))
    return root


def call(action,ident=None,**args):
    return app.route('/worktrees',dict(owner='owner',task='task',action=action,id=ident,**args))


def denied(action,*args,**kwargs):
    try:
        call(action,*args,**kwargs)
    except ValueError:
        return
    raise AssertionError('expected rejection '+action)


def create(name,base):
    return call('create',title=name,target='main',base=base,route='OpenAI API',files=name,goal='change')


def version(ident):
    return next(r['updated'] for r in call('list')['rows'] if r['id']==ident)


def run(ident):
    return call('run',ident,version=version(ident),key='test-only',model='test')


def test():
    with tempfile.TemporaryDirectory() as folder:
        root=setup(Path(folder))
        start=wt.head(root)
        a,b,c=[create(n,start) for n in ('a.py','b.py','a.py')]
        denied('create',title='bad',base=start,target='main',route='OpenAI API',files='../a.py',goal='x')
        initial=version(a)
        barrier=threading.Barrier(2)
        def answer(d):
            barrier.wait(10)
            name=next(iter(json.loads(d['prompt'].splitlines()[-1])['files']))
            return json.dumps(dict(files={name:'new '+name+'\n'}))
        with patch.object(app,'generate',answer),ThreadPoolExecutor(2) as pool:
            assert len(set(pool.map(run,[a,b])))==2
        denied('run',a,version=initial,key='demo',model='test')
        assert wt.head(root)==start
        assert 'new a.py' in call('diff',a)['diff'] and 'new b.py' not in call('diff',a)['diff']
        denied('remove',a)
        with patch.object(app,'generate',return_value='{"files":{"b.py":"no"}}'):
            denied('run',c,version=version(c),key='fake',model='test')
        assert not call('diff',c)['diff']
        with patch.object(app,'generate',return_value='{"files":{"a.py":"conflict"}}'):
            run(c)
        previews=[call('preview',ident) for ident in [a,b]]
        (root/'untracked').write_text('keep')
        denied('merge',a,**previews[0])
        (root/'untracked').unlink()
        call('merge',a,**previews[0])
        denied('merge',b,**previews[1])
        call('merge',b,**call('preview',b))
        before=wt.head(root)
        denied('preview',c)
        assert wt.head(root)==before
        assert all((root/n).read_text().strip()=='new '+n for n in ['a.py','b.py'])
        path=wt.location(app.DATA,{'root':str(root),'id':a})
        wt.git(path,'switch','-c','other')
        denied('remove',a)
        wt.git(path,'switch','contexthub/'+a)
        call('remove',a)
        assert len(call('list')['rows'])==2
        print('PASS parallel execution, isolation, scope, stale merge, conflict, cleanup')


if __name__=='__main__':
    test()
