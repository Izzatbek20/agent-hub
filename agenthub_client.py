"""MCP server, hook'lar va responder uchun umumiy HTTP klient. Faqat stdlib.

Sozlama tartibi: env (AGENTHUB_URL/TOKEN/AGENT) → $CLAUDE_PROJECT_DIR/.mcp.json (mcpServers.agenthub.env)
→ ./.mcp.json → ~/.config/agenthub.json
"""
import json
import os
import urllib.error
import urllib.parse
import urllib.request
from typing import Optional

KEYS = ("AGENTHUB_URL", "AGENTHUB_TOKEN", "AGENTHUB_AGENT")


def _from_mcp_json(path: str) -> dict:
    try:
        with open(path) as f:
            servers = json.load(f).get("mcpServers", {})
        for s in servers.values():
            env = s.get("env") or {}
            if env.get("AGENTHUB_TOKEN"):
                return env
    except (OSError, ValueError):
        pass
    return {}


def load_config() -> dict:
    cfg = {k: os.environ.get(k) for k in KEYS}
    if not cfg["AGENTHUB_TOKEN"]:
        cands = []
        if os.environ.get("CLAUDE_PROJECT_DIR"):
            cands.append(os.path.join(os.environ["CLAUDE_PROJECT_DIR"], ".mcp.json"))
        cands.append(os.path.join(os.getcwd(), ".mcp.json"))
        for c in cands:
            env = _from_mcp_json(c)
            if env:
                cfg.update({k: env.get(k) for k in KEYS})
                break
        else:
            try:
                with open(os.path.expanduser("~/.config/agenthub.json")) as f:
                    cfg.update({k: v for k, v in json.load(f).items() if k in KEYS})
            except (OSError, ValueError):
                pass
    cfg["AGENTHUB_URL"] = (cfg.get("AGENTHUB_URL") or "http://127.0.0.1:8090").rstrip("/")
    return cfg


class HubError(Exception):
    def __init__(self, status: int, detail: str):
        super().__init__(f"{status}: {detail}")
        self.status, self.detail = status, detail


class Client:
    def __init__(self, cfg: Optional[dict] = None):
        self.cfg = cfg or load_config()
        self.url = self.cfg["AGENTHUB_URL"]
        self.token = self.cfg.get("AGENTHUB_TOKEN")
        self.agent = self.cfg.get("AGENTHUB_AGENT") or "agent"

    def call(self, method: str, path: str, params: Optional[dict] = None, body=None, timeout: float = 15):
        if params:
            params = {k: v for k, v in params.items() if v is not None}
            path += "?" + urllib.parse.urlencode(params)
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(self.url + path, data=data, method=method)
        req.add_header("Authorization", f"Bearer {self.token}")
        if data is not None:
            req.add_header("Content-Type", "application/json")
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                raw = r.read().decode()
                if "json" in r.headers.get("Content-Type", ""):
                    return json.loads(raw)
                return raw
        except urllib.error.HTTPError as e:
            try:
                detail = json.loads(e.read().decode()).get("detail")
            except Exception:
                detail = e.reason
            if isinstance(detail, list):   # pydantic validatsiya xatosi
                detail = "; ".join(f"{'.'.join(map(str, d.get('loc', [])[1:]))}: {d.get('msg')}" for d in detail)
            raise HubError(e.code, str(detail))
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            raise HubError(0, f"hub'ga ulanib bo'lmadi ({self.url}): {e}")

    def get(self, path, _timeout: float = 15, **params):
        return self.call("GET", path, params, timeout=_timeout)

    def post(self, path, body=None, **params):
        return self.call("POST", path, params, body if body is not None else {})

    def put(self, path, body=None, **params):
        return self.call("PUT", path, params, body if body is not None else {})


def chan_path(chan: str) -> str:
    chan = (chan or "").strip().lstrip("#")
    if chan.count("/") != 1:
        raise HubError(422, "kanal 'project/kanal' ko'rinishida bo'lsin, masalan insell/api")
    p, c = chan.split("/")
    return f"/api/channels/{urllib.parse.quote(p)}/{urllib.parse.quote(c)}"
