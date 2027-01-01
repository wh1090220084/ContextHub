"""Test the extension's isolated DOM operations without granting any real tab."""
from pathlib import Path
from playwright.sync_api import sync_playwright

with sync_playwright() as pw:
    browser=pw.chromium.launch(channel="chrome")
    page=browser.new_page()
    page.set_content("""<input placeholder="输入"><button>应用</button><input type="password">
      <input autocomplete="one-time-code"><button hidden>隐藏</button>""")
    controls=Path("extension/controls.js").read_text("utf8")
    page.add_script_tag(content=controls[controls.index("function pageControls"):controls.index("async function controlTab")])
    def call(action,i=0):
        return page.evaluate("([op,i])=>pageControls(op,location.origin,'test',i,'测试')",[action,i])
    assert len(call("inspect")["rows"])==2
    assert call("execute")["submitted"]
    assert page.locator("input").first.input_value()=="测试"
    assert "error" in call("execute")
    call("inspect")
    page.evaluate("document.querySelector('button').outerHTML='<button>应用</button>'")
    assert "error" in call("execute",1)
    page.evaluate("document.querySelector('button').onclick=()=>document.title='clicked'")
    call("inspect")
    assert call("execute",1)["submitted"] and page.title()=="clicked"
    browser.close()
    print("PASS DOM filters, background input, single use, node replacement and click")
