"""Маленький HTTP-сервер и клиент для сервисов стенда (без внешних библиотек)."""
import datetime as dt
import html
import json
import os
import sys
import threading
import time
import traceback
import urllib.error
import urllib.parse
import urllib.request
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

SERVICE = os.environ.get("SERVICE", "service")
_log_lock = threading.Lock()


def log(level, message, **fields):
    record = "%s %-5s %s %s" % (dt.datetime.now().isoformat(timespec="milliseconds"), level, SERVICE, message)
    if fields:
        record += " " + " ".join("%s=%s" % (k, v) for k, v in fields.items())
    with _log_lock:
        print(record, flush=True)
        path = os.environ.get("LOG_FILE")
        if path:
            with open(path, "a", encoding="utf-8") as handle:
                handle.write(record + "\n")


class Request:
    def __init__(self, handler):
        parsed = urllib.parse.urlsplit(handler.path)
        self.method = handler.command
        self.path = parsed.path
        self.raw_path = handler.path
        self.query = {k: v[0] for k, v in urllib.parse.parse_qs(parsed.query, keep_blank_values=True).items()}
        self.headers = handler.headers
        length = int(handler.headers.get("Content-Length") or 0)
        self.body = handler.rfile.read(min(length, 1_000_000)) if length else b""
        self.client = handler.client_address[0]
        self.id = handler.headers.get("X-Request-Id") or uuid.uuid4().hex[:12]

    def json(self):
        if not self.body:
            return {}
        value = json.loads(self.body.decode("utf-8"))
        if not isinstance(value, dict):
            raise ValueError("ожидается объект JSON")
        return value

    def form(self):
        return {k: v[0] for k, v in urllib.parse.parse_qs(self.body.decode("utf-8", "replace")).items()}


class Response:
    def __init__(self, body=b"", status=200, content_type="application/json; charset=utf-8", headers=None):
        self.body = body.encode("utf-8") if isinstance(body, str) else body
        self.status = status
        self.headers = {"Content-Type": content_type}
        self.headers.update(headers or {})


def reply(value, status=200, headers=None):
    return Response(json.dumps(value, ensure_ascii=False), status, headers=headers)


def page(title, body, status=200):
    mark = "%s | %s | вариант %s" % (os.environ.get("STUDENT", "?"), os.environ.get("GROUP", "?"),
                                     os.environ.get("VCODE", "?"))
    now = dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    text = ('<!doctype html><html lang="ru"><meta charset="utf-8"><title>%s</title><style>'
            "body{font:15px/1.5 system-ui,sans-serif;margin:0;color:#182026}header{background:#17324d;color:#fff;padding:10px 20px}"
            "main{padding:16px 20px;max-width:1000px}table{border-collapse:collapse}td,th{border:1px solid #bcc6cf;padding:4px 10px}"
            "input,button,textarea{font:inherit;padding:4px 8px;margin:2px}pre{background:#f1f4f6;padding:8px;overflow:auto}"
            ".bad{color:#b3261e}.ok{color:#1b6e3c}</style><header><b>%s</b><div>%s | %s</div></header><main>%s</main></html>"
            % (html.escape(title), html.escape(title), html.escape(mark), now, body))
    return Response(text, status, "text/html; charset=utf-8")


class Server(ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 128  # иначе при 20 одновременных запросах соединения ждут повторной отправки


class App:
    def __init__(self, on_error=None):
        self.routes = []
        self.fallback = None
        self.on_error = on_error
        self.quiet = {"/health"}

    def route(self, method, path):
        def register(function):
            self.routes.append((method, path, function))
            return function
        return register

    def dispatch(self, request):
        for method, path, function in self.routes:
            if path == request.path and method == request.method:
                return function(request)
        if self.fallback:
            return self.fallback(request)
        return reply({"error": "не найдено"}, 404)

    def handler(self):
        app = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.0"
            server_version = "lab"
            sys_version = ""

            def log_message(self, *args):
                pass

            def serve(self):
                started = time.perf_counter()
                request = None
                try:
                    request = Request(self)
                    response = app.dispatch(request)
                except Exception as error:
                    log("ERROR", "unhandled", error=repr(error))
                    traceback.print_exc(file=sys.stderr)
                    if app.on_error:
                        response = app.on_error(request, error)
                    else:
                        response = reply({"error": "внутренняя ошибка"}, 500)
                if response is None:  # намеренный обрыв соединения
                    return
                try:
                    self.send_response(response.status)
                    for key, value in response.headers.items():
                        self.send_header(key, value)
                    self.send_header("Content-Length", str(len(response.body)))
                    if request is not None:
                        self.send_header("X-Request-Id", request.id)
                    self.end_headers()
                    if self.command != "HEAD":
                        self.wfile.write(response.body)
                except (BrokenPipeError, ConnectionResetError):
                    return
                if request is not None and request.path not in app.quiet:
                    log("INFO", "request", id=request.id, method=request.method, path=request.path,
                        status=response.status, ms=round((time.perf_counter() - started) * 1000, 1))

            do_GET = do_POST = do_PUT = do_DELETE = do_HEAD = serve

        return Handler

    def make_server(self, port, host="0.0.0.0"):
        return Server((host, port), self.handler())

    def run(self, port=8000):
        log("INFO", "started", port=port)
        self.make_server(port).serve_forever()


def call(method, url, body=None, headers=None, timeout=5):
    """Запрос к соседнему сервису: (статус, байты, заголовки). Статус 0 - нет связи."""
    data = json.dumps(body).encode("utf-8") if isinstance(body, (dict, list)) else body
    request = urllib.request.Request(url, data=data or None, headers=dict(headers or {}), method=method)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.status, response.read(), dict(response.headers)
    except urllib.error.HTTPError as error:
        return error.code, error.read(), dict(error.headers)
    except Exception as error:
        return 0, str(error).encode("utf-8"), {}


def proxy(request, upstream, timeout=10):
    headers = {"X-Request-Id": request.id}
    for name in ("Content-Type", "Authorization", "Cookie", "Idempotency-Key"):
        if request.headers.get(name):
            headers[name] = request.headers[name]
    status, body, got = call(request.method, upstream + request.raw_path, request.body, headers, timeout)
    if status == 0:
        log("ERROR", "upstream_unavailable", id=request.id, upstream=upstream, reason=body.decode("utf-8", "replace"))
        return reply({"error": "сервис недоступен"}, 502)
    extra = {k: v for k, v in got.items() if k.lower() in ("set-cookie", "x-served-by", "location")}
    return Response(body, status, got.get("Content-Type", "application/json"), extra)
