"""
Banana Batch local helper.

Serves the page and forwards a small allowlist of calls to the OpenCode desktop
app's local server. The OpenCode password is read from
~/.config/opencode/service.json here, so it never reaches the browser.

Run:  python server.py        (or double-click start.bat)
"""
import base64
import json
import os
import re
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
PAGE = next((HERE / n for n in ("index.html", "index (1).html") if (HERE / n).exists()), None)
HOST, PORT = "127.0.0.1", int(os.environ.get("BANANA_PORT", "8787"))
HOME = Path.home()
SERVICE_JSON = HOME / ".config" / "opencode" / "service.json"
OC_LOG = HOME / ".local" / "share" / "opencode" / "log" / "opencode.log"

# Only these OpenCode routes can be reached through the helper.
ALLOWED = [
    ("GET", re.compile(r"^/api/info$")),
    ("GET", re.compile(r"^/api/model$")),
    ("POST", re.compile(r"^/api/session$")),
    ("POST", re.compile(r"^/api/session/ses_[A-Za-z0-9]+/generate$")),
    ("POST", re.compile(r"^/api/experimental/generate/image$")),
]

CF_CONF = HERE / "cloudflare.json"   # {"url": "...", "key": "..."}; stays on this PC, never sent to the page

_oc_url = None
_lock = threading.Lock()


def cf_load():
    try:
        d = json.loads(CF_CONF.read_text(encoding="utf-8"))
        return (d.get("url") or "").rstrip("/"), d.get("key") or ""
    except Exception:
        return "", ""


def cf_url_ok(url):
    from urllib.parse import urlparse
    u = urlparse(url)
    local = u.hostname in ("127.0.0.1", "localhost")
    return bool(u.hostname) and (u.scheme == "https" or (u.scheme == "http" and local))


def cf_call(url, key, method, payload=None, timeout=150):
    """Call the user's Cloudflare worker. Returns (status, content_type, bytes)."""
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(url, data=data, method=method, headers={
        "Authorization": f"Bearer {key}", "Content-Type": "application/json", "User-Agent": "BananaBatch/1"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.headers.get("Content-Type", "application/octet-stream"), r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.headers.get("Content-Type", "application/json"), e.read()
    except Exception as e:
        return 502, "application/json", json.dumps({"error": "unreachable", "details": str(e)}).encode()


def _password():
    try:
        return json.loads(SERVICE_JSON.read_text(encoding="utf-8"))["password"]
    except Exception:
        return ""


def _auth_header():
    return "Basic " + base64.b64encode(f"opencode:{_password()}".encode()).decode()


def _run(cmd):
    return subprocess.run(cmd, capture_output=True, text=True, timeout=15, creationflags=0x08000000 if os.name == "nt" else 0).stdout


def _probe(url):
    req = urllib.request.Request(url + "/api/info", headers={"Authorization": _auth_header()})
    with urllib.request.urlopen(req, timeout=3) as r:
        return json.loads(r.read())


def find_opencode():
    """Return (url, info) for the running OpenCode server, or (None, None)."""
    global _oc_url
    with _lock:
        cands = []
        if os.environ.get("OPENCODE_URL"):
            cands.append(os.environ["OPENCODE_URL"].rstrip("/"))
        if _oc_url:
            cands.append(_oc_url)
        for url in cands:
            try:
                return url, _probe(url)
            except Exception:
                pass
        try:  # discover the loopback port owned by opencode-cli
            pids = {row.split('","')[1] for row in _run(["tasklist", "/FI", "IMAGENAME eq opencode-cli.exe", "/FO", "CSV", "/NH"]).splitlines() if row.startswith('"opencode')}
            for line in _run(["netstat", "-ano", "-p", "tcp"]).splitlines():
                parts = line.split()
                if len(parts) >= 5 and parts[3] == "LISTENING" and parts[4] in pids and parts[1].startswith("127.0.0.1:"):
                    url = "http://" + parts[1]
                    try:
                        info = _probe(url)
                        _oc_url = url
                        return url, info
                    except Exception:
                        continue
        except Exception:
            pass
        return None, None


def log_cause(ref):
    """Look up the real error text for an OpenCode 'err_xxx' reference.
    OpenCode writes the log line slightly after it sends the 500, so poll briefly."""
    for _ in range(10):
        try:
            with open(OC_LOG, "rb") as f:
                f.seek(0, os.SEEK_END)
                f.seek(max(0, f.tell() - 400_000))
                tail = f.read().decode("utf-8", "replace")
            for line in reversed(tail.splitlines()):
                if f"ref={ref}" in line:
                    m = re.search(r'cause="(.*?)(?:\\n|")', line)
                    return m.group(1) if m else None
        except Exception:
            pass
        time.sleep(0.25)
    return None


class H(BaseHTTPRequestHandler):
    server_version = "BananaBatch/1"

    def log_message(self, *a):  # keep the console quiet
        pass

    # --- guards against other websites poking the helper -------------------
    def _origin_ok(self):
        ok_hosts = {f"127.0.0.1:{PORT}", f"localhost:{PORT}"}
        if self.headers.get("Host", "") not in ok_hosts:
            return False
        origin = self.headers.get("Origin")
        return origin is None or origin in {f"http://{h}" for h in ok_hosts}

    def _send(self, code, body=b"", ctype="application/json"):
        if isinstance(body, (dict, list)):
            body = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if not self._origin_ok():
            return self._send(403, {"error": "forbidden"})
        path = self.path.split("?")[0]
        if path in ("/", "/index.html"):
            if not PAGE:
                return self._send(500, b"index.html not found next to server.py", "text/plain")
            return self._send(200, PAGE.read_bytes(), "text/html; charset=utf-8")
        if path == "/local/status":
            url, info = find_opencode()
            return self._send(200, {"up": bool(url), "version": (info or {}).get("version"), "url": url})
        if path == "/local/cf":
            from urllib.parse import urlparse
            url, key = cf_load()
            return self._send(200, {"configured": bool(url and key), "host": urlparse(url).hostname if url else None})
        if path.startswith("/oc/"):
            return self._proxy("GET")
        self._send(404, {"error": "not found"})

    def do_POST(self):
        if not self._origin_ok():
            return self._send(403, {"error": "forbidden"})
        if self.path == "/local/cf":
            return self._cf_save()
        if self.path == "/cf/generate":
            return self._cf_generate()
        if self.path.startswith("/oc/"):
            return self._proxy("POST")
        self._send(404, {"error": "not found"})

    def _body(self):
        return self.rfile.read(int(self.headers.get("Content-Length") or 0))

    def _cf_save(self):
        """Test the worker URL + key, and save them only if the worker accepts them."""
        try:
            d = json.loads(self._body() or b"{}")
        except Exception:
            return self._send(400, {"ok": False, "error": "Bad request."})
        url, key = str(d.get("url", "")).strip().rstrip("/"), str(d.get("key", "")).strip()
        if not url and not key:           # clear saved settings
            CF_CONF.unlink(missing_ok=True)
            return self._send(200, {"ok": True, "cleared": True})
        if not cf_url_ok(url):
            return self._send(200, {"ok": False, "error": "The URL must start with https:// (your *.workers.dev address)."})
        if not key:
            return self._send(200, {"ok": False, "error": "Enter the API key you set on the worker."})
        status, _, body = cf_call(url, key, "GET", timeout=20)
        if status == 401:
            return self._send(200, {"ok": False, "error": "The worker rejected that API key. It must match the API_KEY secret exactly."})
        try:
            ok = status == 200 and json.loads(body).get("ok") is True
        except Exception:
            ok = False
        if not ok:
            try:
                detail = json.loads(body).get("details") or json.loads(body).get("error")
            except Exception:
                detail = f"HTTP {status}"
            return self._send(200, {"ok": False, "error": f"The worker didn't answer correctly: {detail}"})
        CF_CONF.write_text(json.dumps({"url": url, "key": key}), encoding="utf-8")
        self._send(200, {"ok": True})

    def _cf_generate(self):
        url, key = cf_load()
        if not (url and key):
            return self._send(503, {"error": "cf_not_configured"})
        try:
            payload = json.loads(self._body())
        except Exception:
            return self._send(400, {"error": "bad_json"})
        status, ctype, body = cf_call(url, key, "POST", payload)
        self._send(status, body, ctype)

    def _proxy(self, method):
        target = self.path[3:]  # strip "/oc"
        bare = target.split("?")[0]
        if not any(m == method and rx.match(bare) for m, rx in ALLOWED):
            return self._send(403, {"error": "route not allowed"})
        url, _ = find_opencode()
        if not url:
            return self._send(502, {"error": "opencode_down", "message": "OpenCode isn't running. Open the OpenCode desktop app, then retry."})
        data = None
        if method == "POST":
            data = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        req = urllib.request.Request(url + target, data=data, method=method,
                                     headers={"Authorization": _auth_header(), "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=300) as r:
                return self._send(r.status, r.read())
        except urllib.error.HTTPError as e:
            body = e.read()
            if e.code >= 500:
                try:
                    j = json.loads(body)
                    if j.get("_tag") == "UnknownError" and j.get("ref"):
                        j["detail"] = log_cause(j["ref"])
                        body = json.dumps(j).encode()
                except Exception:
                    pass
            return self._send(e.code, body)
        except Exception as e:
            return self._send(502, {"error": "upstream", "message": str(e)})


def main():
    srv = ThreadingHTTPServer((HOST, PORT), H)
    url = f"http://localhost:{PORT}/"
    print(f"Banana Batch running at {url}   (Ctrl+C to stop)")
    oc, info = find_opencode()
    print(f"OpenCode: {'v' + str(info.get('version')) + ' at ' + oc if oc else 'NOT FOUND - open the OpenCode desktop app'}")
    if "--no-browser" not in sys.argv:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
