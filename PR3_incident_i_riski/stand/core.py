"""Ядро: принимает только единый формат и считает сводный отчёт."""
from httpkit import App, log, reply

app = App()
sales = []


@app.route("GET", "/health")
def health(request):
    return reply({"core": "ok"})


@app.route("POST", "/reset")
def reset(request):
    sales.clear()
    return reply({"reset": True})


@app.route("POST", "/sales")
def add(request):
    records = request.json()["records"]
    sales.extend(records)
    log("INFO", "saved", id=request.id, rows=len(records), total_rows=len(sales))
    return reply({"saved": len(records)})


@app.route("GET", "/report")
def report(request):
    branches = {}
    for row in sales:
        item = branches.setdefault(row["branch"], {"rows": 0, "qty": 0, "sum_kop": 0})
        item["rows"] += 1
        item["qty"] += row["qty"]
        item["sum_kop"] += row["sum_kop"]
    return reply({"rows": len(sales), "sum_kop": sum(r["sum_kop"] for r in sales), "branches": branches})


if __name__ == "__main__":
    app.run()
