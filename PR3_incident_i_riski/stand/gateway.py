"""Шлюз: страница сводного отчёта и запуск импорта."""
from httpkit import App, page, proxy, reply

app = App()

HOME = """
<p>Сводный отчёт по продажам филиалов. Выгрузки читает сервис <code>integrator</code> через ваши модули адаптации,
ядро <code>core</code> понимает только единый формат.</p>
<button onclick="run()">Импортировать выгрузки</button>
<h3>Итог импорта</h3><pre id="import">-</pre>
<h3>Отчёт ядра</h3><pre id="report">-</pre>
<script>
async function show(id, url, options) {
  const r = await fetch(url, options || {});
  document.getElementById(id).textContent = 'HTTP ' + r.status + '\\n' + JSON.stringify(await r.json(), null, 2);
}
async function run() { await show('import', '/api/import', {method: 'POST'}); await show('report', '/api/report'); }
show('report', '/api/report');
</script>
"""


@app.route("GET", "/")
def index(request):
    return page("Интеграция филиалов", HOME)


@app.route("GET", "/health")
def health(request):
    return reply({"gateway": "ok"})


app.route("GET", "/api/health")(lambda request: proxy(request, "http://integrator:8000"))
app.route("POST", "/api/import")(lambda request: proxy(request, "http://integrator:8000", timeout=60))
app.route("GET", "/api/report")(lambda request: proxy(request, "http://integrator:8000"))

if __name__ == "__main__":
    app.run()
