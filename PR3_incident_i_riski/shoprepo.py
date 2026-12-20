"""Создаёт учебный репозиторий shop-core с историей, в одном из коммитов которой появилась ошибка."""
import os
import shutil
import stat
import subprocess

MUTATIONS = {
    "date": ('    return dt.datetime.strptime(text, "%d.%m.%Y").date()',
             '    pattern = "%m.%d.%Y" if int(text[:2]) <= 12 else "%d.%m.%Y"\n'
             '    return dt.datetime.strptime(text, pattern).date()'),
    "last": ("    for row in rows:\n        total += line_total(row)",
             "    for row in rows[:max(1, len(rows) - 1)]:\n        total += line_total(row)"),
    "discount": ("    if total >= DISCOUNT_FROM:", "    if total > DISCOUNT_FROM:"),
    "vat": ("    return (total * VAT_PERCENT + 50) // 100", "    return total * VAT_PERCENT // 100"),
    "dedupe": ('        unique[row["receipt"], row["sku"]] = row',
               '        unique[row["receipt"], row["sku"], len(unique)] = row'),
}

PRICING = '''"""Расчёты ядра магазина. Все суммы - целые копейки."""
import datetime as dt

DISCOUNT_FROM = %(limit)d
DISCOUNT_PERCENT = %(percent)d
VAT_PERCENT = 20


def parse_date(text):
    return dt.datetime.strptime(text, "%%d.%%m.%%Y").date()


def unique_rows(rows):
    unique = {}
    for row in rows:
        unique[row["receipt"], row["sku"]] = row
    return list(unique.values())


def line_total(row):
    return row["qty"] * row["price"]


def invoice_total(rows):
    total = 0
    for row in rows:
        total += line_total(row)
    return total


def discount(total):
    if total >= DISCOUNT_FROM:
        return total * DISCOUNT_PERCENT // 100
    return 0


def vat(total):
    return (total * VAT_PERCENT + 50) // 100
'''

CHECK = '''"""Приёмочная проверка расчётов. Код выхода 0 - всё верно, 1 - есть ошибка."""
import datetime as dt
import sys

sys.dont_write_bytecode = True
from shopcalc import pricing as p

rows = [{"receipt": "A1", "sku": "X", "qty": 2, "price": 15000},
        {"receipt": "A1", "sku": "Y", "qty": 1, "price": 9999},
        {"receipt": "A2", "sku": "X", "qty": 3, "price": 15000}]
checks = [
    ("дата 07.03.2026", lambda: p.parse_date("07.03.2026") == dt.date(2026, 3, 7)),
    ("дата 25.12.2026", lambda: p.parse_date("25.12.2026") == dt.date(2026, 12, 25)),
    ("повтор строки чека", lambda: len(p.unique_rows(rows + [dict(rows[0])])) == 3),
    ("сумма накладной", lambda: p.invoice_total(rows) == 84999),
    ("скидка на пороге", lambda: p.discount(p.DISCOUNT_FROM) == p.DISCOUNT_FROM * p.DISCOUNT_PERCENT // 100),
    ("скидка ниже порога", lambda: p.discount(p.DISCOUNT_FROM - 1) == 0),
    ("округление НДС", lambda: p.vat(10003) == 2001),
]
failed = 0
for name, check in checks:
    try:
        ok = check()
    except Exception as error:
        ok, name = False, "%s (%r)" % (name, error)
    print("ok  " if ok else "FAIL", name)
    failed += not ok
sys.exit(1 if failed else 0)
'''

SUBJECTS = ["Документация: уточнено описание модуля", "Добавлена функция формата суммы",
            "Рефакторинг: порядок функций", "Отчёты: заголовки столбцов", "Мелкие правки стиля",
            "Добавлен список филиалов", "Журналирование расчётов", "Обновлён комментарий к расчёту",
            "Поддержка пустой накладной в отчёте", "Настройки выгрузки"]
AUTHORS = [("Орлова А.", "orlova@shop.local"), ("Ким Д.", "kim@shop.local"), ("Белов С.", "belov@shop.local")]


def plan(v):
    count = v.num("repo-count", 44, 70)
    return {"count": count, "bad": v.num("repo-bad", 9, count - 9),
            "mutation": v.choice("repo-mutation", sorted(MUTATIONS)),
            "limit": v.num("repo-limit", 50000, 90000, 5000), "percent": v.num("repo-percent", 3, 12)}


def _remove(function, path, _):
    os.chmod(path, stat.S_IWRITE)
    function(path)


def create(v, folder):
    """Создаёт репозиторий и возвращает описание плохого коммита."""
    p = plan(v)
    if folder.exists():
        shutil.rmtree(folder, onerror=_remove)
    (folder / "shopcalc").mkdir(parents=True)
    base_env = dict(os.environ, GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull)

    def git(*args, extra=None):
        proc = subprocess.run(["git", "-c", "core.autocrlf=false", "-c", "commit.gpgsign=false",
                               "-c", "core.hooksPath=" + os.devnull, "-C", str(folder)] + list(args),
                              env=dict(base_env, **(extra or {})), capture_output=True, encoding="utf-8",
                              errors="replace")
        if proc.returncode != 0:
            raise RuntimeError("git %s: %s" % (args[0], proc.stderr))
        return proc.stdout.strip()

    def write(name, text):
        (folder / name).write_bytes(text.encode("utf-8"))

    git("init", "-q", "-b", "main")
    source = PRICING % p
    notes, extras = [], []
    info = {}
    for number in range(1, p["count"] + 1):
        author = AUTHORS[v.raw("author%d" % number) % len(AUTHORS)]
        subject = SUBJECTS[v.raw("subject%d" % number) % len(SUBJECTS)]
        if number == 1:
            subject = "Первая версия расчётов"
            write("shopcalc/__init__.py", "")
            write("check.py", CHECK)
            write(".gitignore", "__pycache__/\n")
        elif number == p["bad"]:
            old, new = MUTATIONS[p["mutation"]]
            assert old in source, p["mutation"]
            source = source.replace(old, new)
        else:
            kind = v.raw("kind%d" % number) % 3
            if kind == 0:
                notes.append("- сборка %d: %s (%s)" % (number, subject.lower(), v.hexcode("note%d" % number, 5)))
            elif kind == 1:
                extras.append("\n\ndef report_helper_%d(value):\n    return \"%%s-%d\" %% value\n" % (number, number))
            else:
                write("settings.ini", "[export]\nbatch = %d\n" % v.num("batch%d" % number, 10, 999))
        notes.append("- v2.%d" % number)
        write("shopcalc/pricing.py", source + "".join(extras))
        write("CHANGELOG.md", "# История\n\n" + "\n".join(notes) + "\n")
        stamp = "%d +0300" % (1767225600 + number * 86400 + v.raw("time%d" % number) % 30000)
        git("add", "-A")
        git("commit", "-q", "-m", subject, extra={
            "GIT_AUTHOR_NAME": author[0], "GIT_AUTHOR_EMAIL": author[1], "GIT_AUTHOR_DATE": stamp,
            "GIT_COMMITTER_NAME": author[0], "GIT_COMMITTER_EMAIL": author[1], "GIT_COMMITTER_DATE": stamp})
        if number == p["bad"]:
            info = {"hash": git("rev-parse", "HEAD"), "subject": subject, "author": author[0],
                    "mutation": p["mutation"], "number": number}
    git("config", "core.autocrlf", "false")
    git("tag", "v2.0", git("rev-list", "--max-parents=0", "HEAD"))
    return info
