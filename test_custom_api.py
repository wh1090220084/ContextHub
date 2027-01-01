"""Offline integration test using a temporary workspace and a loopback gateway."""
import json
import tempfile
import threading
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from playwright.sync_api import sync_playwright, expect
import app


class Gateway(BaseHTTPRequestHandler):
    calls = []

    def respond(self, data):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(json.dumps(data).encode())

    def do_GET(self):
        self.calls.append(self.path)
        assert self.headers["Authorization"] == "Bearer fake-secret"
        if self.path == "/redirect/models":
            self.send_response(302)
            self.send_header("Location", "/unexpected")
            self.end_headers()
            return
        self.respond(dict(data=[dict(id="test-x"),dict(id="test-y")]))

    def do_POST(self):
        self.calls.append(self.path)
        assert self.headers["Authorization"] == "Bearer fake-secret"
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        assert body["model"] == "test-y" and "test question" in str(body["messages"])
        self.respond(dict(choices=[dict(message=dict(content="gateway answer"))]))


def reject(fn):
    try:
        fn()
    except ValueError:
        return
    raise AssertionError("expected rejection")


with tempfile.TemporaryDirectory() as temp, ThreadingHTTPServer(("127.0.0.1",0),Gateway) as gateway, \
        ThreadingHTTPServer(("127.0.0.1",0),app.Handler) as hub:
    app.DATA = Path(temp)/"data"
    for server in (gateway,hub):
        threading.Thread(target=server.serve_forever,daemon=True).start()
    root = f"http://127.0.0.1:{gateway.server_port}"
    base = root+"/team/v1"
    assert app.custom_base(root) == root+"/v1"
    for invalid in ("http://example.org","https://token@example.org",base+"?token=x",base+"#x"):
        reject(lambda: app.custom_base(invalid))
    reject(lambda: app.custom_api(dict(action="list",baseUrl=root+"/redirect",token="fake-secret")))
    app.workspace.TICKETS[app.custom_scope(base)] = "vault:test"
    reject(lambda: app.custom_api(dict(action="list",baseUrl=root+"/other",token="vault:test")))
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome")
        page = browser.new_page()
        page.set_default_timeout(6000)
        page.goto(f"http://127.0.0.1:{hub.server_port}/")
        page.wait_for_selector(".task")
        page.click("#settings")
        page.select_option("#service","自定义")
        page.fill("#baseUrl",base+"/chat/completions/")
        page.fill("#key","Bearer fake-secret")
        page.click("#discover button")
        page.select_option("#modelChoices","test-y")
        page.click("#ok")
        expect(page.locator("#platform")).to_have_value("自定义 API")
        expect(page.locator("#channelStatus")).to_contain_text("test-y · "+base)
        page.fill("#input","test question")
        page.click("#send")
        expect(page.locator("article.assistant")).to_contain_text("gateway answer")
        page.click("#settings")
        page.fill("#baseUrl",root+"/other")
        page.click("#ok")
        expect(page.locator("#error")).to_contain_text("请填写密钥")
        page.click("#cancel")
        page.reload()
        page.click("#settings")
        expect(page.locator("#baseUrl")).to_have_value(base)
        expect(page.locator("#model")).to_have_value("test-y")
        expect(page.locator("#key")).to_have_value("")
        page.click("#ok")
        expect(page.locator("#error")).to_contain_text("请填写密钥")
        browser.close()
    state = app.route("/state",{})["state"]
    assert "fake-secret" not in json.dumps(state) and state["customBaseUrl"] == base
    assert Gateway.calls == ["/redirect/models","/team/v1/models","/team/v1/chat/completions"]
    hub.shutdown()
    gateway.shutdown()
    print("PASS custom gateway, chat, model discovery, scoped credentials and redirect protection")
