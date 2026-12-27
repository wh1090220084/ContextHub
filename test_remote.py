"""Exercise both MCP response formats without sending user data to a network."""
import asyncio
import io
import json
from email.message import Message
from unittest.mock import patch
import hub_tools
import remote_mcp


class Response(io.BytesIO):
    def __init__(self, data, kind="application/json", status=200):
        super().__init__(data.encode())
        self.status=status
        self.headers=Message()
        self.headers["Content-Type"]=kind

    def getheader(self, key):
        return "example-id"


class Connection:
    def __init__(self,token=None):
        self.token=token

    def request(self, method,path,data,headers):
        assert method=="POST" and path=="/mcp" and headers.get("Authorization")==self.token
        self.payload=json.loads(data)
        if self.payload["method"]!="initialize":
            assert headers["Mcp-Session-Id"]=="example-id"
            assert headers["MCP-Protocol-Version"]==hub_tools.VERSION

    def getresponse(self):
        name=self.payload["method"]
        if name=="notifications/initialized":
            return Response("",status=202)
        if name=="initialize":
            value=dict(protocolVersion=hub_tools.VERSION,capabilities={"tools":{}})
        elif name=="tools/list":
            value=dict(tools=[dict(name="demo")])
        else:
            value=dict(content=[dict(type="text",text="ok")])
        data=json.dumps(dict(jsonrpc="2.0",id=self.payload["id"],result=value))
        if name=="tools/call":
            return Response(': ping\n\ndata: {"method":"notice"}\n\ndata: '+data+'\n\n',"text/event-stream")
        return Response(data)

    def close(self):
        pass


def denied(fn):
    try:
        fn()
    except ValueError:
        return
    raise AssertionError("expected rejection")


for url in ("https://user:pass@example.com/", "http://example.com","https://example.com/?key=x","https://example.com:9000"):
    denied(lambda:hub_tools.command(dict(url=url)))
for host in ("127.0.0.1","::1","192.168.1.1","169.254.169.254","::ffff:127.0.0.1"):
    denied(lambda:remote_mcp.connect(host,2))
with patch("remote_mcp.connect",side_effect=lambda *args:Connection()):
    argv=hub_tools.command(dict(url="https://example.com/mcp"))
    assert asyncio.run(hub_tools.exchange(argv,"tools/list",{}))==[{"name":"demo"}]
    assert asyncio.run(hub_tools.exchange(argv,"tools/call",{}))=="ok"
with patch("remote_mcp.connect",side_effect=lambda *args:Connection("Bearer offline")):
    assert asyncio.run(hub_tools.exchange(argv,"tools/call",{},token="offline"))=="ok"
denied(lambda:remote_mcp.Session(argv[0],5,"bad\r\nheader"))
print("PASS remote MCP JSON, SSE, bearer, session headers and endpoint restrictions")
