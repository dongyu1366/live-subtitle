"""Tiny SSE hub + static overlay server (stdlib only)."""
import json
import queue
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

WEB = Path(__file__).resolve().parent.parent / "web"
_clients: list[queue.Queue] = []
_lock = threading.Lock()
_last: dict | None = None


def publish(msg: dict) -> None:
    global _last
    _last = msg
    data = f"data: {json.dumps(msg, ensure_ascii=False)}\n\n".encode()
    with _lock:
        for q in _clients:
            q.put(data)


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):  # quiet
        pass

    def do_GET(self):
        if self.path.startswith("/events"):
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()
            q: queue.Queue = queue.Queue()
            with _lock:
                _clients.append(q)
            try:
                if _last:
                    q.put(f"data: {json.dumps(_last, ensure_ascii=False)}\n\n".encode())
                while True:
                    try:
                        self.wfile.write(q.get(timeout=15)); self.wfile.flush()
                    except queue.Empty:
                        self.wfile.write(b": ping\n\n"); self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError):
                pass
            finally:
                with _lock:
                    _clients.remove(q)
            return
        name = "overlay.html" if self.path in ("/", "/overlay") else self.path.lstrip("/")
        f = (WEB / name).resolve()
        if WEB not in f.parents or not f.is_file():
            self.send_error(404); return
        body = f.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def start(port: int, host: str = "0.0.0.0") -> None:
    srv = ThreadingHTTPServer((host, port), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
