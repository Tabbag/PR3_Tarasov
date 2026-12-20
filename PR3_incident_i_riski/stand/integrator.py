"""Интегратор: находит модули адаптации adapter_*.py и передаёт их результат ядру.

Модуль называется adapter_<филиал>.py и содержит:
    FILE = "имя файла выгрузки"
    def convert(text): return records, errors
"""
import importlib
import json
import sys
from pathlib import Path

from httpkit import App, Response, call, log, reply

ADAPTERS, INBOX = Path("/srv/adapters"), Path("/srv/inbox")
CORE = "http://core:8000"
FIELDS = {"date": str, "receipt": str, "sku": str, "qty": int, "sum_kop": int, "branch": str}
sys.path.insert(0, str(ADAPTERS))
app = App()


def run_adapter(name):
    module = importlib.reload(importlib.import_module(name))
    text = (INBOX / module.FILE).read_text(encoding="utf-8")
    records, errors = module.convert(text)
    for record in records:
        if set(record) != set(FIELDS) or any(type(record[k]) is not t for k, t in FIELDS.items()):
            raise ValueError("запись не в едином формате: %r" % record)
    return records, [str(e) for e in errors]


@app.route("GET", "/api/health")
def health(request):
    status = call("GET", CORE + "/health", timeout=2)[0]
    return reply({"integrator": "ok", "core": "ok" if status == 200 else "fail"}, 200 if status == 200 else 503)


@app.route("POST", "/api/import")
def do_import(request):
    result = {}
    call("POST", CORE + "/reset")
    for path in sorted(ADAPTERS.glob("adapter_*.py")):
        name = path.stem
        try:
            records, errors = run_adapter(name)
        except Exception as error:  # сбой одного адаптера не должен останавливать остальные
            log("ERROR", "adapter_failed", id=request.id, adapter=name, error=repr(error))
            result[name] = {"state": "ошибка адаптера", "error": repr(error)}
            continue
        for line in errors:
            log("WARN", "rejected_row", id=request.id, adapter=name, reason=line)
        status, body, _ = call("POST", CORE + "/sales", {"records": records}, {"X-Request-Id": request.id})
        log("INFO", "imported", id=request.id, adapter=name, rows=len(records), rejected=len(errors))
        result[name] = {"state": "ок" if status == 200 else "ядро не приняло", "rows": len(records),
                        "rejected": len(errors), "errors": errors[:5]}
    return reply({"adapters": result or "в work/adapters нет файлов adapter_*.py"})


@app.route("GET", "/api/report")
def report(request):
    status, body, _ = call("GET", CORE + "/report", headers={"X-Request-Id": request.id})
    if status == 0:
        return reply({"error": "ядро недоступно"}, 502)
    return Response(json.dumps(json.loads(body), ensure_ascii=False), status)


if __name__ == "__main__":
    app.run()
