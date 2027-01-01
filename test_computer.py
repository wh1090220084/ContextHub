"""Exercise only a disposable WPF window. No external API calls."""
import json
import subprocess
import time
import uuid
import computer
import tempfile
import threading
from pathlib import Path
from unittest.mock import patch
from playwright.sync_api import sync_playwright,expect
import app


def reject(request):
    try:
        computer.handle(request)
    except ValueError:
        return
    raise AssertionError("unexpected operation")


title = "Hub-test-"+uuid.uuid4().hex
code = r"""
Add-Type -AssemblyName PresentationFramework
$form = New-Object Windows.Window
$form.Title = 'TITLE'
$form.SizeToContent = 'WidthAndHeight'
$form.Width = 220
$form.ShowActivated = $false
$form.ShowInTaskbar = $false
$panel = New-Object Windows.Controls.StackPanel
$panel.Width = 220
$box = New-Object Windows.Controls.TextBox
$secret = New-Object Windows.Controls.PasswordBox
[Windows.Automation.AutomationProperties]::SetName($secret,'DoNotRead')
$button = New-Object Windows.Controls.Button
$button.Content = 'Apply'
$button.Add_Click({ $button.Content = 'Done' + $box.Text })
$panel.Children.Add($box) | Out-Null
$panel.Children.Add($secret) | Out-Null
$panel.Children.Add($button) | Out-Null
$form.Content = $panel
$form.ShowDialog() | Out-Null
"""
proc = subprocess.Popen(["powershell.exe","-NoProfile","-NonInteractive","-Command",code.replace("TITLE",title)],
                        creationflags=subprocess.CREATE_NO_WINDOW)
try:
    for _ in range(60):
        target = next((w for w in computer.windows() if w["pid"]==proc.pid and w["title"]==title),None)
        if target:
            break
        time.sleep(.15)
    assert target
    def read():
        return computer.handle(dict(action="inspect",target=target))

    def step(view,op):
        row = next(r for r in view["rows"] if r["op"]==op)
        return dict(action="execute",ticket=view["ticket"],id=row["id"],confirmed=True)

    time.sleep(.3)
    first = read()
    assert "DoNotRead" not in json.dumps(first)
    fill = dict(step(first,"fill"),value="测试")
    reject(dict(fill,confirmed=False))
    assert computer.handle(fill)["submitted"]
    reject(fill)
    stale = step(read(),"click")
    assert computer.handle(step(read(),"click"))["submitted"]
    time.sleep(.2)
    assert any(r["name"]=="Done测试" for r in read()["rows"])
    reject(stale)
    pending = step(read(),"click")
    generation = computer.handle(dict(action="status"))["epoch"]
    computer.stop()
    reject(pending)
    reject(dict(action="inspect",target=target,epoch=generation))
    print("PASS isolated Windows UI automation and preview checks")

    modes = []
    def suggest(d):
        content = d["messages"][-1]["content"]
        modes.append(isinstance(content,list))
        if modes[-1]:
            assert content[1]["image_url"]["url"].startswith("data:image/jpeg;base64,/9j/")
            content = content[0]["text"]
        body = json.loads(content)
        assert body["goal"]=="测试操作" and "DoNotRead" not in str(body)
        choice = next(x for x in body["controls"] if x["op"]=="fill")
        return json.dumps(dict(id=choice["id"],value="复核",reason="填写测试内容"))

    with tempfile.TemporaryDirectory() as temp, sync_playwright() as pw, patch.object(app,"generate",suggest), \
            app.ThreadingHTTPServer(("127.0.0.1",0),app.Handler) as hub:
        app.DATA = Path(temp)
        threading.Thread(target=hub.serve_forever,daemon=True).start()
        browser = pw.chromium.launch(channel="chrome")
        page = browser.new_page()
        page.set_default_timeout(8000)
        page.goto(f"http://127.0.0.1:{hub.server_port}/")
        page.wait_for_selector(".task")
        page.click("#settings")
        page.fill("#key","fake")
        page.fill("#model","dummy")
        page.click("#ok")
        page.click("#advanced summary")
        page.click("#computer")
        page.select_option("#pcWindow",label=title+" · PID "+str(proc.pid))
        page.click("#pcRead")
        page.click("#pcLive")
        page.wait_for_selector("#pcCanvas")
        page.wait_for_function("document.querySelector('#pcCanvas').width>100")
        page.fill("#pcGoal","测试操作")
        page.click("#pcAsk")
        expect(page.locator("#pcValue")).to_have_value("复核")
        page.wait_for_selector("#pcMarker")
        marker = page.locator("#pcMarker").bounding_box()
        page.mouse.click(marker["x"]+marker["width"]/2,marker["y"]+marker["height"]/2)
        expect(page.locator("#pcAction")).to_have_value("0")
        page.check("#pcShare")
        page.click("#pcAsk")
        expect(page.locator("#pcValue")).to_have_value("复核")
        assert modes == [False,True]
        expect(page.locator("#pcShare")).not_to_be_checked()
        page.once("dialog",lambda d:d.dismiss())
        page.click("#pcRun")
        expect(page.locator("#pcHistory li")).to_have_count(0)
        page.on("dialog",lambda d:d.accept("输入检查") if d.type=="prompt" else d.accept())
        page.click("#pcRun")
        expect(page.locator("#pcHistory li")).to_have_count(1)
        page.select_option("#pcAction",label="#1 点击 · Button · Done测试")
        page.click("#pcRun")
        expect(page.locator("#pcTree")).to_contain_text("Done复核")
        page.click("#pcSkills summary")
        page.click("#pcLearn")
        expect(page.locator("#pcRecipe")).to_contain_text("Done测试")
        page.click("#pcReplay")
        expect(page.locator("#pcAction")).to_have_value("0")
        expect(page.locator("#pcValue")).to_have_value("")
        page.fill("#pcValue","新内容")
        page.click("#pcRun")
        expect(page.locator("#pcStatus")).to_contain_text("技能暂停")
        expect(page.locator("#pcRun")).to_be_disabled()
        page.wait_for_selector("#pcCanvas")
        page.keyboard.press("Escape")
        expect(page.locator("#computerDesk")).to_have_count(0)
        stored=app.route("/state",{})["state"]
        assert "复核" not in str(stored) and "新内容" not in str(stored)
        assert len(stored["projects"][0]["computerSkills"][0]["steps"])==2
        browser.close()
        hub.shutdown()
        print("PASS Chrome suggestion, cancel, confirm, refresh and close")
finally:
    proc.terminate()
    proc.wait()
