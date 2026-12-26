import tempfile, threading, subprocess
from pathlib import Path
import re
from playwright.sync_api import sync_playwright,expect
import app

with tempfile.TemporaryDirectory() as tmp,sync_playwright() as pw:
    app.DATA=Path(tmp)/'data'
    root=Path(tmp)/'project'
    root.mkdir()
    def git(*args):
        subprocess.run(['git','-C',str(root),*args],check=True,capture_output=True)
    git('init')
    file=root/'wfuse.py'
    file.write_text('original',encoding='utf8')
    git('add','wfuse.py')
    git('-c','user.name=Test','-c','user.email=test@example.com','-c','commit.gpgsign=false','commit','-m','base')
    file.write_text('双模态可见光融合 test',encoding='utf8')
    (root/'.gitignore').write_text('ignored.py\n')
    for name in ['credentials.json','ignored.py','private.txt','.env','large.py']:
        (root/name).write_text('secret' if name!='large.py' else 'a'*600000)
    server=app.ThreadingHTTPServer(('127.0.0.1',0),app.Handler)
    threading.Thread(target=server.serve_forever,daemon=True).start()
    b=pw.chromium.launch(channel='chrome')
    page=b.new_page()
    page.set_default_timeout(5000)
    page.on('pageerror',lambda e:print('ERROR',e))
    page.on('dialog',lambda d:d.accept())
    page.goto(f'http://127.0.0.1:{server.server_port}/')
    page.wait_for_selector('#startContext')
    click=page.click
    def close():
        click('#close')
        page.wait_for_selector('dialog',state='hidden')
    def choose(text):
        page.get_by_text(text,exact=True).click()
    click('#library')
    page.fill('#rootPath',str(root))
    page.fill('#exclude','private*')
    choose('关联并索引')
    page.wait_for_selector('#results .hit')
    assert page.locator('#results .hit').count()==1
    assert page.evaluate('p.files.length')==0
    choose('Git 变更')
    click('#panel .hit')
    expect(page.locator('#code')).to_have_value(re.compile('original'))
    assert '双模态' in page.input_value('#code')
    close()
    click('#searchAll')
    page.fill('#globalQuery','可见光融合')
    click('#hits .hit')
    expect(page.locator('#code')).to_have_value(re.compile('test'))
    click('#ok')
    page.wait_for_selector('dialog',state='hidden')
    assert page.evaluate('p.files[0].name')=='wfuse.py'
    root=Path(page.evaluate('p.root'))
    file.write_text('new 融合',encoding='utf8')
    click('#library')
    choose('立即刷新')
    page.wait_for_selector('#results .hit')
    close()
    assert 'new' in app.route('/index',dict(roots=[str(root)],action='search',q='融合'))[0]['snippet']
    assert 'new' not in page.evaluate('p.files[0].text')
    def reply(text):
        click('#record')
        page.fill('#reply',text)
        click('#ok')
        page.wait_for_selector('dialog',state='hidden')
    reply('alpha')
    click('#snapshots')
    page.fill('#snapName','first')
    click('#ok')
    page.wait_for_selector('#history b')
    close()
    reply('beta')
    click('#snapshots')
    choose('分叉为新任务')
    page.wait_for_selector('dialog',state='hidden')
    assert page.locator('article').count()==1
    click('.task[data-j="1"]')
    assert page.locator('article').count()==2
    click('#snapshots')
    choose('恢复此版本')
    page.wait_for_selector('dialog',state='hidden')
    assert page.locator('article').count()==1
    assert page.locator('.task').count()==2
    page.reload()
    page.wait_for_selector('article')
    click('#snapshots')
    page.wait_for_selector('#history b')
    assert page.locator('#history b').count()==2
    page.locator('#history .source').first.get_by_text('恢复此版本').click()
    page.wait_for_selector('dialog',state='hidden')
    assert 'beta' in page.inner_text('section')
    click('#searchAll')
    page.fill('#globalQuery','alpha')
    page.locator('#hits .hit').first.click()
    page.wait_for_selector('dialog',state='hidden')
    assert page.locator('article').count()==1
    click('#library')
    choose('目录设置')
    choose('解除目录关联')
    page.wait_for_selector('#rootPath:enabled')
    assert file.exists()
    assert not app.route('/index',dict(roots=[str(root)],action='search',q='融合'))
    b.close()
    server.shutdown()
    print('Project index, filtering, Git diff, search, snapshot fork, restore and undo PASS')
