"""Общий каркас практических работ: вариант, стенд, штампы скриншотов, отчёт.

Только стандартная библиотека Python 3.9+. Менять этот файл не нужно:
изменения в нём видны преподавателю при проверке.
"""
import argparse
import base64
import datetime as dt
import hashlib
import hmac
import html
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

from variant import Variant, make_seed

for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except AttributeError:
        pass

ROOT = Path(__file__).resolve().parent
REPORT = ROOT / "report"
SCREENS = REPORT / "screens"
WORK = ROOT / "work"
STUDENT_FILE = REPORT / "student.json"
JOURNAL = REPORT / "journal.jsonl"
ANSWERS = REPORT / "answers.txt"
REPORT_MD = REPORT / "REPORT.md"
PLACEHOLDER = "[ЗАПОЛНИТЬ"
IMAGE_EXT = (".png", ".jpg", ".jpeg")


class LabError(Exception):
    pass


# ---------------------------------------------------------------- процессы и сеть

def run(args, cwd=None, check=True, capture=False, input_text=None, timeout=None, env=None):
    try:
        proc = subprocess.run(
            args, cwd=str(cwd or ROOT), input=input_text, timeout=timeout, env=env,
            stdout=subprocess.PIPE if capture else None,
            stderr=subprocess.PIPE if capture else None,
            encoding="utf-8", errors="replace",
        )
    except FileNotFoundError:
        raise LabError("Не найдена программа: %s. Проверьте, что она установлена и есть в PATH." % args[0])
    if check and proc.returncode != 0:
        detail = (proc.stderr or proc.stdout or "").strip()
        raise LabError("Команда завершилась с кодом %s: %s\n%s" % (proc.returncode, " ".join(args), detail))
    return proc


def compose(*args, **kwargs):
    return run(["docker", "compose"] + list(args), **kwargs)


def http(method, url, body=None, headers=None, timeout=15):
    """Запрос к стенду. Возвращает (статус, заголовки, текст, миллисекунды).

    Статус 0 означает, что соединиться не удалось.
    """
    headers = dict(headers or {})
    data = None
    if body is not None:
        if isinstance(body, (dict, list)):
            data = json.dumps(body).encode("utf-8")
            headers.setdefault("Content-Type", "application/json")
        elif isinstance(body, str):
            data = body.encode("utf-8")
        else:
            data = body
    request = urllib.request.Request(url, data=data, headers=headers, method=method)
    started = time.perf_counter()
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            status, got, text = response.status, dict(response.headers), response.read()
    except urllib.error.HTTPError as error:
        status, got, text = error.code, dict(error.headers), error.read()
    except Exception as error:  # соединение отклонено, тайм-аут, обрыв
        return 0, {}, str(error), (time.perf_counter() - started) * 1000
    return status, got, text.decode("utf-8", "replace"), (time.perf_counter() - started) * 1000


# ---------------------------------------------------------------- студент и журнал

class Context:
    def __init__(self, spec, student):
        self.spec = spec
        self.student = student
        self.variant = Variant(student["seed"])
        self.root = ROOT
        self.work = WORK
        self.report = REPORT
        self.env = read_env()

    @property
    def base_url(self):
        return "http://127.0.0.1:%s" % self.env.get("PORT", "8000")

    def log(self, event, data=None):
        journal_add(self.student["seed"], event, data)


def read_env():
    path = ROOT / ".env"
    result = {}
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            if "=" in line and not line.startswith("#"):
                key, value = line.split("=", 1)
                result[key.strip()] = value.strip().strip("'\"")
    return result


def load_student(spec):
    if not STUDENT_FILE.exists():
        raise LabError('Вариант ещё не создан. Выполните: python lab.py init --name "Фамилия Имя Отчество" --group "ГРУППА"')
    student = json.loads(STUDENT_FILE.read_text(encoding="utf-8"))
    expected = make_seed(spec.LAB, student["name"], student["group"])
    if student.get("seed") != expected:
        raise LabError("report/student.json изменён вручную: вариант не соответствует ФИО и группе.")
    return student


def entry_hash(seed, entry):
    body = {key: value for key, value in entry.items() if key != "hash"}
    text = json.dumps(body, ensure_ascii=False, sort_keys=True)
    return hmac.new(seed.encode(), text.encode("utf-8"), hashlib.sha256).hexdigest()


def journal_read(path=None):
    path = path or JOURNAL
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def journal_verify(seed, entries):
    previous = ""
    for number, entry in enumerate(entries, 1):
        if entry.get("n") != number or entry.get("prev") != previous or entry.get("hash") != entry_hash(seed, entry):
            return False, number
        previous = entry["hash"]
    return True, len(entries)


def journal_add(seed, event, data=None):
    entries = journal_read()
    entry = {
        "n": len(entries) + 1,
        "ts": dt.datetime.now().isoformat(timespec="seconds"),
        "event": event,
        "data": data,
        "prev": entries[-1]["hash"] if entries else "",
    }
    entry["hash"] = entry_hash(seed, entry)
    JOURNAL.parent.mkdir(parents=True, exist_ok=True)
    with JOURNAL.open("a", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(entry, ensure_ascii=False) + "\n")
    return entry


def stamp_code(seed, screen_id, ts):
    digest = hmac.new(seed.encode(), ("%s|%s" % (screen_id, ts)).encode(), hashlib.sha256).hexdigest().upper()
    return digest[:4] + "-" + digest[4:8]


# ---------------------------------------------------------------- файлы отчёта

def write_text(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)


def answers_template(items):
    lines = [
        "# Ответы с числами и короткими значениями. Формат строки: КЛЮЧ = значение",
        "# Дробные числа - с точкой или запятой, без единиц измерения, если в вопросе не сказано иное.",
        "# Строки, начинающиеся с #, не читаются.",
        "",
    ]
    for key, question in items:
        lines += ["# %s. %s" % (key, question), "%s = " % key, ""]
    return "\n".join(lines)


def read_answers(path=None):
    path = path or ANSWERS
    result = {}
    if path.exists():
        for line in path.read_text(encoding="utf-8-sig").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                key, value = line.split("=", 1)
                result[key.strip()] = value.strip()
    return result


def fill(hint):
    return "%s: %s]" % (PLACEHOLDER, hint)


def md_table(header, rows):
    lines = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    lines += ["| " + " | ".join(str(cell) for cell in row) + " |" for row in rows]
    return "\n".join(lines)


def empty_table(header, count, first_column=None):
    rows = []
    for index in range(count):
        row = [fill("...")] * len(header)
        if first_column:
            row[0] = first_column % (index + 1)
        rows.append(row)
    return md_table(header, rows)


def screen_list(spec, variant):
    screens = spec.SCREENS
    return screens(variant) if callable(screens) else screens


def screens_block(spec, variant, ids):
    known = dict(screen_list(spec, variant))
    out = []
    for screen_id in ids:
        out += [
            "**%s. %s**" % (screen_id, known[screen_id]),
            "",
            "![%s](screens/%s.png)" % (screen_id, screen_id),
            "",
            "Что видно на снимке и что это доказывает: " + fill(
                "2-4 предложения со ссылкой на конкретные значения с вашего снимка"),
            "",
        ]
    return "\n".join(out)


def build_report_template(spec, variant, student):
    parts = [
        "# Отчёт по практической работе %s" % spec.NUMBER,
        "",
        "## %s" % spec.TITLE,
        "",
        md_table(["Поле", "Значение"], [
            ["Студент", student["name"]],
            ["Группа", student["group"]],
            ["Код варианта", variant.code],
            ["Дата начала", student["created"][:10]],
            ["Дата сдачи", fill("дата")],
        ]),
        "",
        "## Цель работы",
        "",
        fill("своими словами, 3-5 предложений: что проверяется и на каком стенде"),
        "",
        "## Стенд и архитектура",
        "",
        "Схема стенда, нарисованная от руки (контейнеры, сети, порты, тома, направления запросов):",
        "",
        screens_block(spec, variant, ["H01"]),
        empty_table(["Сервис", "Назначение", "Сеть", "Порт на хосте", "Что будет, если он остановится"], 4),
        "",
    ]
    for section in spec.report_sections(variant):
        parts += ["## %s" % section["title"], ""]
        if section.get("text"):
            parts += [section["text"], ""]
        if section.get("screens"):
            parts += [screens_block(spec, variant, section["screens"])]
    questions = variant.sample("theory", spec.THEORY_QUESTIONS, spec.THEORY_COUNT)
    parts += [
        "## Контрольные вопросы по теории",
        "",
        "Отвечайте своими словами (5-8 предложений). В каждом ответе обязателен пример из вашего стенда: "
        "имя сервиса, строка журнала, число из ваших измерений или фрагмент вашего кода.",
        "",
    ]
    for number, question in enumerate(questions, 1):
        parts += ["### Вопрос %d. %s" % (number, question), "", fill("ответ с примером из своего стенда"), ""]
    parts += [
        "## Затруднения и ошибки",
        "",
        "Опишите минимум две реальные ошибки, на которые вы натолкнулись (текст ошибки, как нашли причину).",
        "",
        empty_table(["№", "Что пошло не так (текст ошибки)", "Причина", "Как исправили"], 2, "%d"),
        "",
        "## Использованные источники и инструменты",
        "",
        "Перечислите источники. Если пользовались нейросетью - укажите, для чего именно и что вы проверили сами. "
        "На защите вы объясняете любую строку своего кода и отчёта.",
        "",
        fill("список"),
        "",
        "## Выводы",
        "",
        fill("не менее 8 предложений: что показали ваши измерения, с числами; что бы вы изменили в реальной системе"),
        "",
    ]
    return "\n".join(parts)


# ---------------------------------------------------------------- команды

def cmd_init(spec, args):
    if STUDENT_FILE.exists() and not args.force:
        raise LabError("Вариант уже создан. Повторный запуск с --force перезапишет work/, answers.txt и REPORT.md!")
    name = (args.name or input("ФИО полностью: ")).strip()
    group = (args.group or input("Группа: ")).strip()
    if len(name.split()) < 2 or not group:
        raise LabError("Укажите фамилию и имя (лучше с отчеством) и номер группы.")
    seed = make_seed(spec.LAB, name, group)
    variant = Variant(seed)
    student = {"lab": spec.LAB, "name": name, "group": group, "seed": seed, "code": variant.code,
               "created": dt.datetime.now().isoformat(timespec="seconds")}
    if args.force and JOURNAL.exists():
        JOURNAL.unlink()
    SCREENS.mkdir(parents=True, exist_ok=True)
    write_text(STUDENT_FILE, json.dumps(student, ensure_ascii=False, indent=2))
    offset = int(dt.datetime.now().astimezone().utcoffset().total_seconds() // 3600)
    # POSIX-запись часового пояса: знак обратный. Журналы контейнеров идут по вашим часам.
    env = {"SEED": seed, "VCODE": variant.code, "STUDENT": name, "GROUP": group, "TZ": "LOC%+d" % -offset}
    env.update(spec.env(variant))
    write_text(ROOT / ".env", "".join("%s='%s'\n" % (k, str(v).replace("'", "")) for k, v in env.items()))
    spec.generate(variant, ROOT)
    write_text(ANSWERS, answers_template(spec.answer_items(variant)))
    write_text(REPORT_MD, build_report_template(spec, variant, student))
    journal_add(seed, "init", {"code": variant.code})
    print("Вариант создан: %s (%s, %s)" % (variant.code, name, group))
    print("Порт стенда: %s" % env.get("PORT", "-"))
    print("Созданы: .env, work/, report/REPORT.md, report/answers.txt")
    print("Дальше: git init, первый коммит, затем python lab.py up")


def cmd_up(ctx, args):
    compose("up", "-d", "--build", "--remove-orphans")
    ctx.log("up")
    if ctx.env.get("PORT"):
        deadline = time.time() + 60
        while time.time() < deadline and http("GET", ctx.base_url + ctx.spec.HEALTH, timeout=3)[0] != 200:
            time.sleep(1)
        if time.time() < deadline:
            print("Стенд готов: %s/" % ctx.base_url)
        else:
            print("Стенд не отвечает 60 с. Смотрите: python lab.py ps и docker compose logs")
    hook = getattr(ctx.spec, "after_up", None)
    if hook:
        hook(ctx)


def cmd_down(ctx, args):
    extra = ["-v"] if args.volumes else []
    compose("down", "--remove-orphans", *extra)
    ctx.log("down", {"volumes": args.volumes})


def cmd_ps(ctx, args):
    compose("ps", "-a")


def container_summary():
    try:
        proc = compose("ps", "-a", "--format", "{{.Service}}={{.State}}", capture=True, check=False, timeout=20)
    except (LabError, subprocess.TimeoutExpired):
        return "docker недоступен"
    items = sorted(line.strip() for line in (proc.stdout or "").splitlines() if "=" in line)
    return " ".join(items) or "стенд не запущен"


def wrap(text, width=70):
    words, line, out = text.split(), "", []
    for word in words:
        if line and len(line) + len(word) + 1 > width:
            out.append(line)
            line = word
        else:
            line = (line + " " + word).strip()
    return out + [line]


def cmd_stamp(ctx, args):
    screens = dict(screen_list(ctx.spec, ctx.variant))
    screen_id = args.id.upper()
    if screen_id not in screens:
        raise LabError("Нет такого снимка. Доступные: %s" % ", ".join(screens))
    ts = dt.datetime.now().isoformat(timespec="seconds")
    code = stamp_code(ctx.student["seed"], screen_id, ts)
    containers = container_summary()
    ctx.log("stamp", {"id": screen_id, "ts": ts, "code": code, "containers": containers})
    bar = "=" * 72
    print(bar)
    print(" ПР-%s | вариант %s | %s | %s" % (ctx.spec.NUMBER, ctx.variant.code, ctx.student["name"], ctx.student["group"]))
    for line in wrap("Снимок %s: %s" % (screen_id, screens[screen_id])):
        print(" " + line)
    print(" %s | КОД ШТАМПА: %s" % (ts.replace("T", " "), code))
    for line in wrap("Контейнеры: " + containers):
        print(" " + line)
    print(bar)
    if screen_id.startswith("H"):
        print("Это рукописный лист: напишите на нём ФИО, код варианта %s и код штампа %s," % (ctx.variant.code, code))
        print("сфотографируйте и сохраните как report/screens/%s.jpg" % screen_id)
    else:
        print("Выполните нужную команду ниже и снимите экран так, чтобы штамп и результат были видны вместе.")
        print("Файл: report/screens/%s.png" % screen_id)


def find_screen(screen_id, folder=None):
    folder = folder or SCREENS
    if folder.exists():
        for path in sorted(folder.iterdir()):
            if path.stem.upper() == screen_id and path.suffix.lower() in IMAGE_EXT:
                return path
    return None


def image_size(path):
    data = path.read_bytes()
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return struct.unpack(">II", data[16:24])
    if data[:2] == b"\xff\xd8":
        pos = 2
        while pos + 9 < len(data):
            if data[pos] != 0xFF:
                pos += 1
                continue
            marker = data[pos + 1]
            if marker == 0xFF:
                pos += 1
                continue
            if marker in (0xD8, 0x01) or 0xD0 <= marker <= 0xD7:
                pos += 2
                continue
            size = struct.unpack(">H", data[pos + 2:pos + 4])[0]
            if 0xC0 <= marker <= 0xCF and marker not in (0xC4, 0xC8, 0xCC):
                height, width = struct.unpack(">HH", data[pos + 5:pos + 9])
                return width, height
            pos += 2 + size
    return None


def git_log(repo):
    proc = run(["git", "-C", str(repo), "log", "--all", "--pretty=%h%x09%at%x09%an%x09%s"],
               capture=True, check=False)
    if proc.returncode != 0:
        return None
    commits = []
    for line in proc.stdout.splitlines():
        parts = line.split("\t", 3)
        if len(parts) == 4:
            commits.append({"hash": parts[0], "time": int(parts[1]), "author": parts[2], "subject": parts[3]})
    return commits


def report_checks(spec, variant, seed):
    results = []
    answers = read_answers()
    missing = [key for key, _ in spec.answer_items(variant) if not answers.get(key)]
    results.append((not missing, "answers.txt заполнен" if not missing else
                    "answers.txt: нет ответов %s" % ", ".join(missing)))
    text = REPORT_MD.read_text(encoding="utf-8") if REPORT_MD.exists() else ""
    left = text.count(PLACEHOLDER)
    results.append((bool(text) and left == 0, "REPORT.md заполнен" if left == 0 else
                    "REPORT.md: осталось незаполненных мест: %d" % left))
    entries = journal_read()
    stamped = {entry["data"]["id"] for entry in entries if entry["event"] == "stamp"}
    absent, small, nostamp, hashes, same = [], [], [], {}, []
    for screen_id, _ in screen_list(spec, variant):
        path = find_screen(screen_id)
        if not path:
            absent.append(screen_id)
            continue
        size = image_size(path)
        if not size or size[0] < 500 or size[1] < 200:
            small.append(screen_id)
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        if digest in hashes:
            same.append("%s=%s" % (screen_id, hashes[digest]))
        hashes[digest] = screen_id
        if screen_id not in stamped:
            nostamp.append(screen_id)
    results.append((not absent, "все снимки на месте" if not absent else "нет снимков: " + ", ".join(absent)))
    if small:
        results.append((False, "слишком маленькие или повреждённые снимки (нужно от 500x200): " + ", ".join(small)))
    if same:
        results.append((False, "одинаковые файлы снимков: " + ", ".join(same)))
    if nostamp:
        results.append((False, "для снимков не выполнялся stamp: " + ", ".join(nostamp)))
    ok, number = journal_verify(seed, entries)
    results.append((ok, "журнал действий цел" if ok else "журнал действий повреждён на записи %d" % number))
    commits = git_log(ROOT)
    if commits is None:
        results.append((False, "в папке работы нет git-репозитория (git init и коммиты)"))
    else:
        results.append((len(commits) >= spec.MIN_COMMITS,
                        "коммитов: %d (нужно не меньше %d)" % (len(commits), spec.MIN_COMMITS)))
        dirty = run(["git", "status", "--porcelain", "--", "work"], capture=True, check=False).stdout.strip()
        results.append((not dirty, "изменения в work/ зафиксированы" if not dirty else
                        "в work/ есть незакоммиченные изменения"))
    return results


def print_results(results):
    for ok, message in results:
        print("%s %s" % ("[ OK ]" if ok else "[ -- ]", message))
    done = sum(1 for ok, _ in results if ok)
    print("Выполнено проверок: %d из %d" % (done, len(results)))
    return done == len(results)


def cmd_check(ctx, args):
    print("Проверка стенда и заданий")
    practical = ctx.spec.check(ctx)
    print_results(practical)
    print("\nПроверка комплектности отчёта")
    paper = report_checks(ctx.spec, ctx.variant, ctx.student["seed"])
    print_results(paper)
    ctx.log("check", {"practical": sum(ok for ok, _ in practical), "practical_total": len(practical),
                      "report": sum(ok for ok, _ in paper), "report_total": len(paper)})


def cmd_req(ctx, args):
    """Запрос к стенду без проблем с кавычками: ключ=строка, ключ:=число/true/JSON."""
    body, headers = {}, {}
    for item in args.fields:
        header = re.match(r"^([A-Za-z][A-Za-z-]*):(?!=)(.*)$", item)
        if header:
            headers[header.group(1)] = header.group(2).strip()
        elif "=" in item:
            key, value = item.split("=", 1)
            if key.endswith(":"):
                try:
                    body[key[:-1]] = json.loads(value)
                except ValueError:
                    raise LabError("После := нужно число, true/false или JSON: %s" % item)
            else:
                body[key] = value
        else:
            raise LabError("Не понял аргумент %r. Формат: ключ=строка, ключ:=число, Заголовок:значение" % item)
    path = args.path
    # Git Bash превращает "/api" в "C:/Program Files/Git/api"
    path = re.sub(r"^[A-Za-z]:.*?/Git(?=/)", "", path)
    url = path if path.startswith("http") else ctx.base_url + "/" + path.lstrip("/")
    if not re.match(r"^http://(127\.0\.0\.1|localhost)[:/]", url):
        raise LabError("Запросы разрешены только к вашему локальному стенду.")
    method = args.method.upper()
    status, got, text, ms = http(method, url, body if body or method in ("POST", "PUT") else None, headers)
    print("> %s %s %s" % (method, url, json.dumps(body, ensure_ascii=False) if body else ""))
    print("< %s  %.0f мс  X-Request-Id: %s" % (status or "нет соединения", ms, got.get("X-Request-Id", "-")))
    if args.headers:
        for key, value in got.items():
            print("< %s: %s" % (key, value))
    try:
        print(json.dumps(json.loads(text), ensure_ascii=False, indent=2))
    except ValueError:
        print(text[:3000])


REQ_ARGS = [(("method",), {"help": "GET, POST..."}), (("path",), {"help": "путь, например /api/health"}),
            (("fields",), {"nargs": "*", "help": "ключ=строка ключ:=число Заголовок:значение"}),
            (("--headers",), {"action": "store_true", "help": "показать заголовки ответа"})]


# ---------------------------------------------------------------- сборка HTML

def inline_md(text):
    text = html.escape(text, quote=False)
    text = re.sub(r"`([^`]+)`", r"<code>\1</code>", text)
    text = re.sub(r"\*\*([^*]+)\*\*", r"<b>\1</b>", text)
    return re.sub(r"(\[ЗАПОЛНИТЬ[^\]]*\])", r"<mark>\1</mark>", text)


def image_html(alt, target, base):
    path = base / target
    if not path.exists():
        path = find_screen(Path(target).stem.upper(), base / "screens") or path
    if not path.exists():
        return '<p class="missing">Нет снимка: %s</p>' % html.escape(target)
    kind = "png" if path.suffix.lower() == ".png" else "jpeg"
    data = base64.b64encode(path.read_bytes()).decode()
    return '<figure><img alt="%s" src="data:image/%s;base64,%s"></figure>' % (html.escape(alt), kind, data)


def markdown_to_html(text, base):
    lines, out, index = text.splitlines(), [], 0
    while index < len(lines):
        line = lines[index]
        if line.startswith("```"):
            block = []
            index += 1
            while index < len(lines) and not lines[index].startswith("```"):
                block.append(lines[index])
                index += 1
            out.append("<pre>%s</pre>" % html.escape("\n".join(block)))
        elif re.match(r"^#{1,4} ", line):
            level = len(line) - len(line.lstrip("#"))
            out.append("<h%d>%s</h%d>" % (level, inline_md(line[level + 1:]), level))
        elif line.startswith("|"):
            rows = []
            while index < len(lines) and lines[index].startswith("|"):
                cells = [c.strip() for c in lines[index].strip().strip("|").split("|")]
                if not all(re.match(r"^:?-+:?$", c) for c in cells):
                    rows.append(cells)
                index += 1
            body = "".join("<tr>%s</tr>" % "".join(
                "<%s>%s</%s>" % ("th" if n == 0 else "td", inline_md(c), "th" if n == 0 else "td") for c in row)
                for n, row in enumerate(rows))
            out.append("<table>%s</table>" % body)
            continue
        elif re.match(r"^!\[([^\]]*)\]\(([^)]+)\)\s*$", line):
            match = re.match(r"^!\[([^\]]*)\]\(([^)]+)\)", line)
            out.append(image_html(match.group(1), match.group(2), base))
        elif re.match(r"^(-|\d+\.) ", line):
            tag = "ul" if line.startswith("-") else "ol"
            items = []
            while index < len(lines) and re.match(r"^(-|\d+\.) ", lines[index]):
                items.append("<li>%s</li>" % inline_md(lines[index].split(" ", 1)[1]))
                index += 1
            out.append("<%s>%s</%s>" % (tag, "".join(items), tag))
            continue
        elif line.startswith(">"):
            out.append("<blockquote>%s</blockquote>" % inline_md(line.lstrip("> ")))
        elif line.strip():
            out.append("<p>%s</p>" % inline_md(line))
        index += 1
    return "\n".join(out)


STYLE = """body{font:14px/1.5 'Times New Roman',serif;max-width:900px;margin:24px auto;padding:0 16px;color:#111}
h1,h2,h3{line-height:1.25}table{border-collapse:collapse;width:100%;margin:8px 0}td,th{border:1px solid #555;padding:4px 6px;vertical-align:top}
th{background:#eee;text-align:left}pre{background:#f3f3f3;padding:8px;white-space:pre-wrap;font-size:12px}img{max-width:100%;border:1px solid #999}
figure{margin:8px 0}.missing{color:#b00;border:1px dashed #b00;padding:8px}mark{background:#ffe08a}@media print{figure{break-inside:avoid}}"""


def cmd_pack(ctx, args):
    if not REPORT_MD.exists():
        raise LabError("Нет report/REPORT.md")
    hook = getattr(ctx.spec, "before_pack", None)
    if hook:
        hook(ctx)
    results = ctx.spec.check(ctx) + report_checks(ctx.spec, ctx.variant, ctx.student["seed"])
    ok = print_results(results)
    ctx.log("pack", {"passed": sum(o for o, _ in results), "total": len(results)})
    body = markdown_to_html(REPORT_MD.read_text(encoding="utf-8"), REPORT)
    appendix = ["# Приложение. Ответы", "", "```", ANSWERS.read_text(encoding="utf-8-sig"), "```", "",
                "# Приложение. Журнал штампов", "",
                md_table(["Снимок", "Время", "Код"], [
                    [e["data"]["id"], e["data"]["ts"], e["data"]["code"]]
                    for e in journal_read() if e["event"] == "stamp"])]
    commits = git_log(ROOT) or []
    appendix += ["", "# Приложение. История git", "", md_table(["Коммит", "Время", "Автор", "Сообщение"], [
        [c["hash"], dt.datetime.fromtimestamp(c["time"]).strftime("%Y-%m-%d %H:%M"), c["author"], c["subject"]]
        for c in commits])]
    body += markdown_to_html("\n".join(appendix), REPORT)
    page = '<!doctype html><html lang="ru"><meta charset="utf-8"><title>Отчёт ПР-%s %s</title><style>%s</style><body>%s</body></html>' % (
        ctx.spec.NUMBER, html.escape(ctx.student["name"]), STYLE, body)
    surname = re.sub(r"\W+", "", ctx.student["name"].split()[0])
    group = re.sub(r"[^\w-]+", "", ctx.student["group"])
    stem = "PR%s_%s_%s" % (ctx.spec.NUMBER, group, surname)
    page_path = REPORT / (stem + ".html")
    write_text(page_path, page)
    if commits:
        run(["git", "bundle", "create", str(REPORT / "repo.bundle"), "--all"], capture=True)
    target = ROOT / (stem + ".zip")
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
        for folder in (REPORT, WORK):
            for path in sorted(folder.rglob("*")):
                relative = path.relative_to(ROOT)
                skip = {"__pycache__", ".git"} | set(getattr(ctx.spec, "PACK_SKIP", ()))
                if path.is_file() and path.suffix != ".key" and not skip.intersection(relative.parts):
                    archive.write(path, relative.as_posix())
    print("\nОтчёт:  %s (откройте в браузере, при необходимости напечатайте в PDF)" % page_path.relative_to(ROOT))
    print("Архив для сдачи: %s" % target.name)
    if not ok:
        print("ВНИМАНИЕ: не все проверки пройдены, архив неполный.")


def main(spec):
    parser = argparse.ArgumentParser(prog="python lab.py", description="ПР-%s. %s" % (spec.NUMBER, spec.TITLE))
    sub = parser.add_subparsers(dest="command", metavar="команда")
    init = sub.add_parser("init", help="создать индивидуальный вариант")
    init.add_argument("--name", help="ФИО")
    init.add_argument("--group", help="группа")
    init.add_argument("--force", action="store_true", help="пересоздать (перезапишет вашу работу)")
    sub.add_parser("up", help="собрать и запустить стенд")
    down = sub.add_parser("down", help="остановить стенд")
    down.add_argument("-v", "--volumes", action="store_true", help="вместе с данными")
    sub.add_parser("ps", help="состояние контейнеров")
    stamp = sub.add_parser("stamp", help="штамп перед снимком экрана")
    stamp.add_argument("id", help="номер снимка, например S01")
    sub.add_parser("screens", help="список обязательных снимков")
    sub.add_parser("check", help="проверить задания и комплектность отчёта")
    sub.add_parser("pack", help="собрать HTML-отчёт и архив для сдачи")
    handlers = {"up": cmd_up, "down": cmd_down, "ps": cmd_ps, "stamp": cmd_stamp, "check": cmd_check,
                "pack": cmd_pack, "req": cmd_req}
    req = sub.add_parser("req", help="HTTP-запрос к стенду")
    for flags, options in REQ_ARGS:
        req.add_argument(*flags, **options)
    for name, (handler, help_text, arguments) in spec.COMMANDS.items():
        extra = sub.add_parser(name, help=help_text)
        for flags, options in arguments:
            extra.add_argument(*flags, **options)
        handlers[name] = handler
    args = parser.parse_args()
    if not args.command:
        parser.print_help()
        return
    try:
        if args.command == "init":
            cmd_init(spec, args)
            return
        ctx = Context(spec, load_student(spec))
        if args.command == "screens":
            done = {e["data"]["id"] for e in journal_read() if e["event"] == "stamp"}
            for screen_id, text in screen_list(spec, ctx.variant):
                state = "готов" if find_screen(screen_id) else ("штамп" if screen_id in done else "  -  ")
                print("%s [%s] %s" % (screen_id, state, text))
            return
        handlers[args.command](ctx, args)
    except LabError as error:
        print("ОШИБКА: %s" % error, file=sys.stderr)
        sys.exit(1)
    except KeyboardInterrupt:
        print("\nПрервано.")
