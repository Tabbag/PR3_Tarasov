"""Настройки практической работы 3. Менять этот файл не нужно."""
import hashlib
import json
import os
import subprocess
import sys

import exchange
import incident
import labkit as kit
import shoprepo

LAB = "pr3"
NUMBER = 3
TITLE = "Расследование инцидента: журналы, первичные и вторичные ошибки, модули адаптации, анализ рисков"
MIN_COMMITS = 8
HEALTH = "/api/health"
THEORY_COUNT = 7
THEORY_QUESTIONS = [
    "Чем дефект отличается от ошибки и от отказа? Приведите цепочку из вашего инцидента.",
    "Что такое первичная и вторичные ошибки? Почему исправление только вторичных не решает проблему?",
    "Что такое вторичные ошибки второго порядка? Найдите такую в своих журналах.",
    "Что такое перемежающиеся и латентные ошибки? Почему их трудно найти?",
    "Зачем применяют математические модели надёжности ПО и каковы их допущения?",
    "Чем экспоненциальная модель отличается от модели Джелинского-Моранды? Когда какую применять?",
    "Каковы допущения метода посева ошибок? Что произойдёт, если искусственные ошибки окажутся слишком простыми?",
    "Что такое риск и как он рассчитывается? Опишите этапы управления рисками.",
    "Назовите четыре стратегии реагирования на риск и пример каждой для вашего инцидента.",
    "Что показывает RPN в FMEA? Почему редкий отказ может получить высший приоритет?",
    "Что такое модуль адаптации и какому шаблону проектирования он соответствует?",
    "Какие риски добавляет модуль адаптации? Как вы их закрыли?",
    "Чем остаточный риск отличается от исходного? Почему его нужно считать?",
    "Чем изоляция отличается от устранения? Почему нельзя пропускать диагностику?",
]


def params(v):
    mills_s_total = v.choice("mills-S", [10, 20, 25])
    found = mills_s_total * 4 // 5
    jm_n = v.num("jm-N", 12, 30)
    return {
        "T": v.num("rel-T", 400, 2400, 100), "n": v.num("rel-n", 3, 12),
        "jm_n": jm_n, "jm_f": v.choice("jm-F", [0.001, 0.002, 0.004, 0.005]), "jm_k": v.num("jm-k", 3, jm_n - 2),
        "go_a": v.num("go-a", 80, 250, 10), "go_b": v.choice("go-b", [0.01, 0.02, 0.03, 0.05]),
        "go_t": v.num("go-t", 30, 90, 10),
        "mills_S": mills_s_total, "mills_s": found, "mills_n": found * v.num("mills-k", 2, 6),
        "emv_p": v.choice("emv-p", [0.05, 0.1, 0.15, 0.2]), "emv_loss": v.num("emv-l", 200, 900, 50) * 1000,
        "emv_cost": v.num("emv-c", 5, 30) * 1000, "emv_p2": v.choice("emv-p2", [0.005, 0.01, 0.02]),
        "emv_loss2": v.num("emv-l2", 20, 90, 10) * 1000,
        "fmea": [(v.num("s%d" % i, 3, 10), v.num("o%d" % i, 2, 7), v.num("d%d" % i, 2, 10)) for i in range(3)],
        "c1": v.num("c1", 24, 60, 2), "c0": v.num("c0", 90, 200, 10), "c2": v.num("c2", 3, 8),
        "envs": v.num("envs", 9, 18),
    }


def env(v):
    return {"PORT": v.port("port", 0)}


# ------------------------------------------------------------ файлы студента

ADAPTER = '''"""Модуль адаптации филиала %(upper)s. Приведите выгрузку work/inbox/%(file)s к единому формату.

Единый формат записи (ровно эти поля и типы):
  {"date": "ГГГГ-ММ-ДД", "receipt": str, "sku": str, "qty": int, "sum_kop": int, "branch": "%(branch)s"}
sum_kop - сумма строки (цена x количество) в копейках; без вычислений в float.
Испорченная строка (неверная дата, нечисловое количество, отрицательная цена или сумма) не должна
останавливать разбор: добавьте в errors строку с номером чека и причиной.
"""
FILE = "%(file)s"


def convert(text):
    records, errors = [], []
    raise NotImplementedError("модуль адаптации %(upper)s ещё не написан")
    return records, errors
'''

ANALYZE = '''"""Анализ журналов work/logs/. Напишите программу, которая отвечает на вопросы A01-A08:

  - объединяет все журналы в одну хронологию (строка начинается с даты и времени);
  - связывает записи разных сервисов по req=...;
  - считает ERROR по сервисам и сообщениям;
  - находит затронутые чеки и их сумму (поле sum= есть в записи sale_closed кассы);
  - печатает хронологию ключевых событий.
Только стандартная библиотека.
"""
from pathlib import Path

LOGS = Path(__file__).resolve().parent / "logs"
'''


def generate(v, root):
    work = root / "work"
    logs, _ = incident.build(v)
    for name, text in logs.items():
        kit.write_text(work / "logs" / name, text)
    files, _ = exchange.build(v)
    for name, text in files.items():
        kit.write_text(work / "inbox" / name, text)
    for branch, name in zip("abcd", sorted(files)):
        kit.write_text(work / "adapters" / ("adapter_%s.py" % branch),
                       ADAPTER % {"upper": branch.upper(), "branch": branch, "file": name})
    kit.write_text(work / "analyze.py", ANALYZE)
    kit.write_text(work / "reliability.py", '"""Расчёты по моделям надёжности для задания 5."""\n')
    shoprepo.create(v, root / "shop-core")


# ------------------------------------------------------------ вопросы и отчёт

def answer_items(v):
    p = params(v)
    fmea = "; ".join("отказ %d: S=%d, O=%d, D=%d" % ((i + 1,) + values) for i, values in enumerate(p["fmea"]))
    return [
        ("A01", "Время первичного события-причины в журналах (ЧЧ:ММ:СС)"),
        ("A02", "Сервис, в котором лежит первичная ошибка (pos, integrator, core, gateway)"),
        ("A03", "Время первого сбоя при обработке чека (ЧЧ:ММ:СС)"),
        ("A04", "Значение req первого пострадавшего чека"),
        ("A05", "Число пострадавших чеков (непринятых, не записанных или задвоенных автоматически; ручные действия "
                "операторов не считать)"),
        ("A06", "Сумма этих чеков, руб. (по записям кассы)"),
        ("A07", "Всего строк уровня ERROR во всех журналах"),
        ("A08", "Время первого симптома, который заметили на уровне отчётов или пользователей (ЧЧ:ММ:СС)"),
        ("A09", "Короткий хеш (7 знаков) коммита shop-core, внёсшего ошибку"),
        ("A10", "Автор этого коммита"),
        ("A11", "Наработка %d ч, отказов %d: интенсивность L, 1/ч (5 знаков)" % (p["T"], p["n"])),
        ("A12", "Для тех же данных P(8 ч), 3 знака"),
        ("A13", "Джелинский-Моранда, N = %d, F = %s: среднее время до %d-го отказа, ч (1 знак)"
         % (p["jm_n"], p["jm_f"], p["jm_k"])),
        ("A14", "Гоэл-Окумото, a = %d, b = %s: ошибок найдено к t = %d ч (целое)" % (p["go_a"], p["go_b"], p["go_t"])),
        ("A15", "Метод Миллса: внесено %d, найдено внесённых %d и собственных %d. Осталось ненайденных собственных"
         % (p["mills_S"], p["mills_s"], p["mills_n"])),
        ("A16", "FMEA (%s). Номер отказа с наибольшим RPN и само значение через запятую" % fmea),
        ("A17", "Вероятность потери %s в год, ущерб %d руб.; мера за %d руб. в год снижает вероятность до %s и ущерб "
                "до %d руб. Годовая экономия от меры, руб. (может быть отрицательной)"
         % (p["emv_p"], p["emv_loss"], p["emv_cost"], p["emv_p2"], p["emv_loss2"])),
        ("A18", "Доработка ядра %d ч на среду; модуль %d ч + %d ч на среду. С какого числа сред модуль выгоднее "
                "(наименьшее целое)" % (p["c1"], p["c0"], p["c2"])),
        ("A19", "Экономия часов при %d средах" % p["envs"]),
        ("A20", "Общая сумма всех принятых записей после импорта четырёх филиалов, коп. (sum_kop из отчёта)"),
    ]


def report_sections(v):
    return [
        {"title": "1. Описание инцидента и хронология", "screens": ["S01", "S02", "S03"],
         "text": "Ваш код analyze.py и его вывод:\n\n```\n[ЗАПОЛНИТЬ: код и вывод]\n```\n\nХронология (не меньше "
                 "10 событий, каждое - с цитатой строки журнала):\n\n"
                 + kit.empty_table(["Время", "Сервис", "Событие", "Строка журнала", "Первичная / вторичная / шум"], 10)
                 + "\n\nКакие записи журналов оказались ложным следом и как вы это доказали?\n\n" + kit.fill("разбор")},
        {"title": "2. Объекты, характеристики качества, цепочка ошибок", "screens": ["H02"],
         "text": kit.md_table(["Шаг анализа", "Результат"], [[s, kit.fill("...")] for s in [
             "Объект уязвимости и нарушенное свойство (К/Ц/Д)", "Характеристика и подхарактеристика качества",
             "Фактор (внутренний/внешний) и угроза", "Дефект - ошибка - отказ", "Первичные ошибки",
             "Вторичные ошибки 1-го порядка", "Вторичные ошибки 2-го порядка"]])
                 + "\n\n\"Пять почему\":\n\n" + kit.empty_table(["Почему?", "Ответ", "Чем подтверждается"], 5)},
        {"title": "3. План устранения",
         "text": kit.md_table(["Этап", "Что делаем (команды, файлы)", "Чего не делаем", "Ответственный", "Срок"], [
             [s] + [kit.fill("...")] * 4 for s in ["Изоляция", "Диагностика", "Устранение", "Восстановление",
                                                    "Проверка", "Закрепление"]])},
        {"title": "4. Бинарный поиск ошибки в истории: git bisect", "screens": ["S04", "S05", "S06"],
         "text": "Вывод `git bisect log` и объяснение: сколько шагов понадобилось и сколько было бы при переборе "
                 "подряд (докажите формулой).\n\n```\n[ЗАПОЛНИТЬ: bisect log]\n```\n\n`git show` плохого коммита, "
                 "ваше исправление и почему проверка check.py не защитила от попадания ошибки в историю (что "
                 "настроить: ревью, CI, хуки).\n\n```\n[ЗАПОЛНИТЬ: diff]\n```\n\n" + kit.fill("анализ")},
        {"title": "5. Модули адаптации", "screens": ["S07", "S08", "S09"],
         "text": kit.empty_table(["Филиал", "Формат и особенности", "Принято строк", "Отклонено", "Причины",
                                  "Время разработки, мин"], 4)
                 + "\n\nСхема \"ядро - единый формат - адаптеры\", код одного адаптера с объяснением; что "
                   "пришлось менять в ядре при добавлении филиала D.\n\n```\n[ЗАПОЛНИТЬ: код]\n```\n\n"
                 "Экономическое обоснование (A18-A19) и факторы кроме часов разработки.\n\n" + kit.fill("расчёт")},
        {"title": "6. Модели надёжности", "screens": ["H03", "S10"],
         "text": kit.empty_table(["Модель", "Формула", "Подстановка", "Результат", "Что означает для проекта"], 5)
                 + "\n\nПостройте программой таблицу M(t) модели Гоэла-Окумото для t от 10 до 200 и решите, когда "
                   "прекращать тестирование.\n\n" + kit.fill("вывод")},
        {"title": "7. Реестр рисков, матрица, FMEA, EMV", "screens": ["H04"],
         "text": kit.empty_table(["№", "Риск (событие)", "Уязвимость", "P", "Y", "R", "Зона",
                                  "Стратегия и конкретная мера", "Ответственный, срок", "Остаточный R"], 7, "%d")
                 + "\n\nОбоснование каждой оценки P и Y одной фразой со ссылкой на ваши журналы.\n\n"
                 + kit.fill("обоснования")},
        {"title": "8. Отчёт об инциденте для руководителя",
         "text": "Без технического жаргона, 10-15 предложений: что произошло, ущерб, что сделано, что будет сделано.\n\n"
                 + kit.fill("отчёт")},
    ]


def SCREENS(v):
    return [
        ("H01", "От руки: схема конвейера gateway - integrator - core и мест возникновения ошибок инцидента"),
        ("H02", "От руки: диаграмма Исикавы (\"рыбья кость\") для вашего инцидента"),
        ("H03", "От руки: расчёты A11-A15"),
        ("H04", "От руки: матрица рисков 5x5 с вашими рисками и расчёты A16-A19"),
        ("S01", "analyze.py: сводка по уровням и сервисам"),
        ("S02", "analyze.py или поиск: все записи с req первого пострадавшего чека"),
        ("S03", "Строки журналов с первичным событием и первым симптомом"),
        ("S04", "git bisect run: найденный плохой коммит"),
        ("S05", "git show плохого коммита"),
        ("S06", "python check.py до исправления и после него, git log с вашим коммитом"),
        ("S07", "Браузер: отчёт ядра после импорта четырёх филиалов"),
        ("S08", "docker compose logs integrator: отклонённые строки"),
        ("S09", "python lab.py check: все четыре адаптера прошли"),
        ("S10", "reliability.py: таблица M(t)"),
    ]


# ------------------------------------------------------------ команды

def cmd_import(ctx, args):
    status, _, text, _ = kit.http("POST", ctx.base_url + "/api/import", {}, timeout=90)
    print("HTTP", status)
    print(json.dumps(json.loads(text), ensure_ascii=False, indent=2) if status == 200 else text)
    status, _, report, _ = kit.http("GET", ctx.base_url + "/api/report")
    print("Отчёт ядра:", report)
    ctx.log("import", {"report": report if status == 200 else None})


COMMANDS = {"import": (cmd_import, "импортировать выгрузки через ваши адаптеры", [])}


def before_pack(ctx):
    repo = ctx.root / "shop-core"
    if (repo / ".git").exists():
        kit.run(["git", "-C", str(repo), "bundle", "create", str(ctx.work / "shop-core.bundle"), "--all"],
                capture=True, check=False)


def canonical(records):
    return hashlib.sha256(json.dumps(sorted(records, key=lambda r: r["receipt"]), sort_keys=True,
                                     ensure_ascii=False).encode("utf-8")).hexdigest()


def check(ctx):
    results = []
    results.append((kit.http("GET", ctx.base_url + "/api/health")[0] == 200, "стенд отвечает"))
    _, truth = exchange.build(ctx.variant)
    for branch in "abcd":
        code = ("import sys, json; sys.path.insert(0, 'work/adapters'); import adapter_%s as m; "
                "r, e = m.convert(open('work/inbox/' + m.FILE, encoding='utf-8').read()); "
                "print(json.dumps([r, len(e)]))" % branch)
        proc = kit.run([sys.executable, "-c", code], check=False, capture=True, timeout=60,
                       env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1", PYTHONIOENCODING="utf-8"))
        message = ""
        if proc.returncode != 0:
            ok, message = False, proc.stderr.strip().splitlines()[-1]
        else:
            try:
                records, errors = json.loads(proc.stdout.strip().splitlines()[-1])
                ok = canonical(records) == canonical(truth[branch]) and errors == exchange.BROKEN
                if not ok:
                    message = "принято %d записей, ошибок %d; ожидалось %d и %d, значения должны совпасть" % (
                        len(records), errors, len(truth[branch]), exchange.BROKEN)
            except (ValueError, KeyError, TypeError) as error:
                ok, message = False, "неверный формат результата: %r" % error
        results.append((ok, "adapter_%s.py %s" % (branch, message and "- " + message)))
    results.append((any(e["event"] == "import" for e in kit.journal_read()), "выполнялся python lab.py import"))
    log = ctx.work / "bisect.log"
    text = log.read_text(encoding="utf-8", errors="replace") if log.exists() else ""
    if not text:
        text = ""
    results.append(("git bisect" in text, "work/bisect.log сохранён (git bisect log > ../work/bisect.log)"))
    repo = ctx.root / "shop-core"
    proc = kit.run([sys.executable, "-B", "check.py"], cwd=repo, check=False, capture=True, timeout=60,
                   env=dict(os.environ, PYTHONIOENCODING="utf-8"))
    results.append((proc.returncode == 0, "shop-core: check.py проходит на текущей версии"))
    commits = kit.git_log(repo) or []
    total = shoprepo.plan(ctx.variant)["count"]
    results.append((len(commits) > total, "shop-core: есть ваш коммит с исправлением"))
    return results
