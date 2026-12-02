"""Sherlock Android entry point.

Serves a mobile-friendly single page that searches a username across
~460 sites, with live progress. Runs sherlock.sherlock() in a background
thread; a QueryNotify subclass collects results progressively and the
page polls /api/status.

Exposes start(files_dir) / stop() with the same shape as
LingxiWorkspace's android_runtime: waitress on 127.0.0.1 port 0, token
auth cookie, returns {"url": ..., "token": ...} as JSON.
"""
import copy
import hmac
import json
import logging
import os
import secrets
import threading
import time
from importlib import resources as importlib_resources

from flask import Flask, jsonify, request
from werkzeug.wrappers import Request as WSGIRequest
from werkzeug.wrappers import Response as WSGIResponse

SEARCH_TIMEOUT = 12
EXCLUSIONS_URL = (
    "https://raw.githubusercontent.com/sherlock-project/sherlock/"
    "refs/heads/exclusions/false_positive_exclusions.txt"
)

log = logging.getLogger(__name__)

_state_lock = threading.Lock()
_state = {
    "username": "",
    "running": False,
    "done": False,
    "total": 0,
    "checked": 0,
    "results": [],
    "error": "",
    "started_at": 0.0,
    "finished_at": 0.0,
}
_site_data_cache = None
_server = None


def load_site_data():
    """Load data.json (bundled with the app), minus NSFW sites."""
    global _site_data_cache
    if _site_data_cache is not None:
        return _site_data_cache
    raw = None
    try:
        raw = importlib_resources.files("sherlock_project").joinpath(
            "resources", "data.json"
        ).read_text(encoding="utf-8")
    except Exception:
        raw = None
    if raw is None:
        import sherlock_project

        path = os.path.join(
            os.path.dirname(sherlock_project.__file__), "resources", "data.json"
        )
        with open(path, "r", encoding="utf-8") as handle:
            raw = handle.read()
    data = json.loads(raw)
    data.pop("$schema", None)
    data = {name: info for name, info in data.items() if not info.get("isNSFW")}
    _site_data_cache = data
    return data


def apply_exclusions(site_data):
    """Best-effort: drop upstream false-positive exclusions (5s timeout)."""
    try:
        import requests

        response = requests.get(EXCLUSIONS_URL, timeout=5)
        if response.status_code == 200:
            for name in response.text.splitlines():
                site_data.pop(name.strip(), None)
    except Exception as exc:  # noqa: BLE001 - exclusions are optional
        log.info("exclusions fetch skipped: %s", exc)


def run_search(username):
    """Background thread: run sherlock and record results progressively."""
    try:
        from sherlock_project.notify import QueryNotify
        from sherlock_project.sherlock import sherlock
    except Exception as exc:  # noqa: BLE001 - surface import errors in UI
        with _state_lock:
            _state["error"] = f"{type(exc).__name__}: {exc}"
            _state["running"] = False
            _state["done"] = True
            _state["finished_at"] = time.time()
        return

    class CollectingNotify(QueryNotify):
        def update(self, result):
            with _state_lock:
                _state["checked"] += 1
                _state["results"].append(
                    {
                        "site": result.site_name,
                        "url": result.site_url_user or "",
                        "status": str(result.status),
                        "context": result.context or "",
                    }
                )

    site_data = copy.deepcopy(load_site_data())
    apply_exclusions(site_data)
    with _state_lock:
        _state["total"] = len(site_data)
    try:
        sherlock(username, site_data, CollectingNotify(), timeout=SEARCH_TIMEOUT)
    except Exception as exc:  # noqa: BLE001 - surface search errors in UI
        with _state_lock:
            _state["error"] = f"{type(exc).__name__}: {exc}"
    finally:
        with _state_lock:
            _state["running"] = False
            _state["done"] = True
            _state["finished_at"] = time.time()


PAGE_HTML = """<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Sherlock</title>
<style>
body { font-family: sans-serif; margin: 0; padding: 16px; background: #f4f7fc; color: #17263b; }
h1 { font-size: 20px; margin: 4px 0 12px; }
.row { display: flex; gap: 8px; }
input { flex: 1; font-size: 17px; padding: 12px; border: 1px solid #c4d0e0; border-radius: 8px; min-width: 0; }
button { font-size: 17px; padding: 12px 18px; border: 0; border-radius: 8px; background: #1a73e8; color: #fff; }
button:disabled { background: #9db6d8; }
#progress { margin: 14px 0 4px; font-size: 15px; color: #44536a; }
#bar { height: 8px; background: #d7e0ee; border-radius: 4px; overflow: hidden; }
#barfill { height: 100%; width: 0%; background: #1a73e8; }
#summary { margin: 10px 0; font-size: 15px; font-weight: bold; }
#err { color: #b3261e; margin: 8px 0; }
ul { list-style: none; padding: 0; margin: 8px 0; }
li { background: #fff; border-radius: 8px; padding: 10px 12px; margin-bottom: 8px; display: flex; justify-content: space-between; gap: 8px; align-items: center; }
li a { color: #17263b; text-decoration: none; font-weight: bold; word-break: break-all; }
.badge { flex-shrink: 0; font-size: 13px; padding: 3px 8px; border-radius: 12px; color: #fff; }
.Claimed { background: #188038; }
.Available { background: #5f6368; }
.Unknown { background: #b06000; }
.Illegal { background: #7c4dff; }
.WAF { background: #b3261e; }
.hint { color: #5f6b7d; font-size: 14px; margin-top: 16px; }
</style>
</head>
<body>
<h1>Sherlock 查用户名</h1>
<div class="row">
<input id="u" type="text" placeholder="输入用户名，例如 torvalds" autocomplete="off">
<button id="go" onclick="startSearch()">搜索</button>
</div>
<div id="progress"></div>
<div id="bar"><div id="barfill"></div></div>
<div id="summary"></div>
<div id="err"></div>
<ul id="list"></ul>
<div class="hint">在手机本机运行，搜索约 460 个网站。Claimed 表示该用户名已被占用（点名称打开主页）。</div>
<script>
let timer = null;
function startSearch() {
  const u = document.getElementById('u').value.trim();
  if (!u) { alert('请先输入用户名'); return; }
  document.getElementById('go').disabled = true;
  document.getElementById('list').innerHTML = '';
  document.getElementById('err').textContent = '';
  fetch('/api/search', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({username: u})})
    .then(r => r.json().then(j => ({ok: r.ok, j})))
    .then(({ok, j}) => {
      if (!ok) { document.getElementById('err').textContent = j.error || '搜索启动失败'; document.getElementById('go').disabled = false; return; }
      poll();
    })
    .catch(e => { document.getElementById('err').textContent = '请求失败：' + e; document.getElementById('go').disabled = false; });
}
function poll() {
  fetch('/api/status').then(r => r.json()).then(s => {
    document.getElementById('progress').textContent = s.username ? ('正在查 ' + s.username + '：已查 ' + s.checked + ' / ' + s.total) : '';
    document.getElementById('barfill').style.width = s.total ? Math.round(100 * s.checked / s.total) + '%' : '0%';
    const claimed = s.results.filter(r => r.status === 'Claimed').length;
    document.getElementById('summary').textContent = s.done ? ('查完：' + claimed + ' 个网站已占用（共查 ' + s.checked + ' 个）') : (s.checked ? ('已发现 ' + claimed + ' 个已占用') : '');
    if (s.error) document.getElementById('err').textContent = s.error;
    const order = {'Claimed': 0, 'Available': 1, 'WAF': 2, 'Unknown': 3, 'Illegal': 4};
    const rows = s.results.slice().sort((a, b) => (order[a.status] ?? 9) - (order[b.status] ?? 9));
    document.getElementById('list').innerHTML = rows.map(r => {
      const name = r.status === 'Claimed' && r.url ? '<a href="' + r.url + '" target="_blank">' + r.site + '</a>' : r.site;
      return '<li>' + name + '<span class="badge ' + r.status + '">' + r.status + '</span></li>';
    }).join('');
    if (s.running) { timer = setTimeout(poll, 1000); }
    else { document.getElementById('go').disabled = false; }
  }).catch(() => { timer = setTimeout(poll, 2000); });
}
document.getElementById('u').addEventListener('keydown', e => { if (e.key === 'Enter') startSearch(); });
</script>
</body>
</html>
"""


def create_app():
    app = Flask(__name__)

    @app.get("/")
    def index():
        return PAGE_HTML, 200, {"Content-Type": "text/html; charset=utf-8"}

    @app.post("/api/search")
    def api_search():
        body = request.get_json(silent=True) or {}
        username = str(body.get("username", "")).strip()
        if not username or len(username) > 64:
            return jsonify({"error": "用户名为空或过长"}), 400
        with _state_lock:
            if _state["running"]:
                return jsonify({"error": "已有搜索在进行，请等它查完"}), 409
            _state.update(
                username=username,
                running=True,
                done=False,
                total=0,
                checked=0,
                results=[],
                error="",
                started_at=time.time(),
                finished_at=0.0,
            )
        threading.Thread(
            target=run_search, args=(username,), daemon=True, name="sherlock-search"
        ).start()
        return jsonify({"ok": True})

    @app.get("/api/status")
    def api_status():
        with _state_lock:
            return jsonify(dict(_state))

    return app


class SherlockMobileTokenGate:
    """Outermost WSGI middleware requiring the WebView-bound token cookie."""

    def __init__(self, application, token):
        self.application = application
        self.token = token
        self._token_bytes = token.encode("utf-8") if isinstance(token, str) else b""

    def __call__(self, environ, start_response):
        values = WSGIRequest(environ).cookies.getlist("sherlock_mobile")
        if (
            not self._token_bytes
            or len(values) != 1
            or not hmac.compare_digest(values[0].encode("utf-8"), self._token_bytes)
        ):
            response = WSGIResponse(
                json.dumps({"error": "请从 Sherlock 应用打开页面。"}, ensure_ascii=False),
                status=403,
                mimetype="application/json",
            )
            response.headers["Cache-Control"] = "no-store"
            response.headers["X-Content-Type-Options"] = "nosniff"
            response.headers["X-Frame-Options"] = "DENY"
            return response(environ, start_response)
        return self.application(environ, start_response)


def start(files_dir):
    global _server
    os.environ["SHERLOCK_ANDROID"] = "1"
    os.environ["SHERLOCK_DATA_DIR"] = os.path.join(files_dir, "sherlock")
    app = create_app()
    token = secrets.token_urlsafe(32)
    app.wsgi_app = SherlockMobileTokenGate(app.wsgi_app, token)
    from waitress import create_server

    _server = create_server(app, host="127.0.0.1", port=0, threads=16, channel_timeout=120)
    threading.Thread(target=_server.run, daemon=True, name="sherlock-http").start()
    return json.dumps(
        {"url": f"http://127.0.0.1:{_server.effective_port}/", "token": token}
    )


def stop():
    global _server
    if _server is not None:
        try:
            _server.close()
        except Exception:  # noqa: BLE001 - best effort shutdown
            pass
        _server = None


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    application = create_app()
    application.run(host="127.0.0.1", port=8080, threaded=True)
