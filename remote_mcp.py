"""Short-lived Streamable HTTP MCP sessions. No redirects, proxy or cookies."""
import http.client
import ipaddress
import json
import socket
import time
from urllib.parse import urlsplit

LIMIT = 2*1024*1024


def endpoint(url):
    u = urlsplit(url)
    if (u.scheme != "https" or not u.hostname or u.port not in (None,443)
            or u.username is not None or u.query or u.fragment or "\\" in url or "%" in u.hostname
            or not url.isascii() or any(ord(c)<=32 or ord(c)==127 for c in url)):
        raise ValueError("请使用无凭据、无查询参数的公网 HTTPS 地址（443 端口）")
    return u


def connect(host, timeout):
    records = socket.getaddrinfo(host,443,type=socket.SOCK_STREAM)
    for family,kind,proto,_,address in records:
        ip = ipaddress.ip_address(address[0])
        if not ip.is_global or ip.is_multicast or ip.is_reserved or getattr(ip,"ipv4_mapped",None):
            raise ValueError("远程 MCP 仅支持公网地址")
    if not records:
        raise ValueError("找不到远程主机")
    # Pin the validated numeric address while retaining hostname verification and SNI.
    conn = http.client.HTTPSConnection(host,443,timeout=timeout)
    conn._create_connection = lambda *a, **kw: socket.create_connection(records[0][4][:2],timeout)
    return conn


def response(res, number, deadline):
    kind = res.headers.get_content_type()
    if kind == "application/json":
        raw = res.read(LIMIT+1)
        if len(raw)>LIMIT:
            raise ValueError("远程响应超过 2 MB")
        return json.loads(raw)
    if kind != "text/event-stream":
        raise ValueError("远程服务未返回 JSON 或事件流")
    remaining, lines = LIMIT, []
    while remaining>0 and time.monotonic()<deadline:
        raw = res.readline(remaining+1)
        if not raw or len(raw)>remaining:
            break
        remaining -= len(raw)
        line = raw.decode("utf8").rstrip("\r\n")
        if line.startswith("data:"):
            lines.append(line[5:].lstrip())
        if not line and lines:
            text = "\n".join(lines)
            lines = []
            if text:
                item = json.loads(text)
                if item.get("id")==number and "method" not in item:
                    return item
    raise ValueError("未在限制内收到远程 MCP 结果")


class Session:
    def __init__(self, url, timeout, token=""):
        self.url = endpoint(url)
        self.headers = {"Content-Type":"application/json","Accept":"application/json, text/event-stream"}
        self.deadline = time.monotonic()+timeout
        if token:
            if len(token)>4096 or not all(33<=ord(c)<=126 for c in token):
                raise ValueError("请检查 Bearer Token 格式")
            self.headers["Authorization"]="Bearer "+token

    def request(self, number, method, params):
        remaining = self.deadline-time.monotonic()
        if remaining<=0:
            raise ValueError("远程 MCP 超时")
        conn = connect(self.url.hostname, remaining)
        try:
            payload = dict(jsonrpc="2.0",method=method,params=params)
            if number is not None:
                payload["id"] = number
            conn.request("POST", self.url.path or "/", json.dumps(payload).encode(), self.headers)
            res = conn.getresponse()
            if res.status not in (200,202):
                raise ValueError(f"远程 MCP 返回 HTTP {res.status}")
            if number is None:
                return
            reply = response(res,number,self.deadline)
            if reply.get("id")!=number or reply.get("jsonrpc")!="2.0" or "result" not in reply:
                raise ValueError("远程 MCP 请求失败或响应不匹配")
            if method=="initialize":
                session = res.getheader("Mcp-Session-Id")
                if session:
                    if len(session)>1024 or not all(33<=ord(c)<=126 for c in session):
                        raise ValueError("无效的 MCP 会话标识")
                    self.headers["Mcp-Session-Id"]=session
                self.headers["MCP-Protocol-Version"]=reply["result"]["protocolVersion"]
            return reply["result"]
        finally:
            conn.close()
