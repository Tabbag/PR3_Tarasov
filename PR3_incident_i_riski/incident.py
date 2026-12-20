"""Генератор журналов инцидента. Читать его студенту не нужно: расследование ведётся по work/logs/."""
import datetime as dt

SCENARIOS = ["format", "disk", "retry"]
BRANCHES = ["north", "south", "east"]
FILES = ["gateway.log", "pos.log", "integrator.log", "core.log", "system.log"]


class Log:
    def __init__(self, v):
        self.v = v
        self.rows = {name: [] for name in FILES}
        self.counter = 0

    def add(self, name, when, level, message, **fields):
        self.counter += 1
        service = name.split(".")[0]
        text = "%s %-5s %s %s" % (when.strftime("%Y-%m-%d %H:%M:%S.") + "%03d" % (self.counter * 37 % 1000),
                                  level, service, message)
        if fields:
            text += " " + " ".join("%s=%s" % item for item in fields.items())
        self.rows[name].append((when, self.counter, text))

    def req(self, key):
        return self.v.hexcode("req-" + key, 10).lower()

    def text(self, name):
        return "\n".join(row[2] for row in sorted(self.rows[name])) + "\n"


def sale(v, number):
    return {"receipt": "R%s-%05d" % (v.code[:3], number), "branch": v.choice("sb%d" % number, BRANCHES),
            "sum": v.num("ss%d" % number, 5000, 900000, 10)}


def money(kop):
    return "%d.%02d" % divmod(kop, 100)


def build(v):
    """Возвращает (журналы {имя: текст}, истина {ключ: значение})."""
    scenario = v.choice("scenario", SCENARIOS)
    branch = v.choice("bad-branch", BRANCHES)
    day = dt.datetime(2026, v.num("month", 9, 11), v.num("day", 2, 26))
    cause_at = day.replace(hour=v.num("ch", 6, 8), minute=v.num("cm", 2, 57), second=v.num("cs", 0, 59))
    log = Log(v)
    affected = []
    truth = {"scenario": scenario, "branch": branch, "date": day.strftime("%Y-%m-%d")}
    total_sales = v.num("sales", 900, 1300)
    start = day.replace(hour=5)
    step = dt.timedelta(seconds=int(15 * 3600 / total_sales))

    # --- причина (первичная ошибка)
    if scenario == "format":
        truth.update(primary_service="pos", cause="обновление кассовой программы филиала без проверки изменило "
                     "формат даты")
        log.add("system.log", cause_at, "INFO", "update_installed package=pos-terminal", host="pos-" + branch,
                version="4.%d.0" % v.num("ver", 2, 9), tested="no")
        log.add("pos.log", cause_at + dt.timedelta(seconds=40), "INFO", "config_loaded", branch=branch,
                date_format="MM/DD/YY")
    elif scenario == "disk":
        truth.update(primary_service="core", cause="включён отладочный журнал, заполнивший диск core")
        log.add("system.log", cause_at, "INFO", "config_changed service=core key=log_level old=INFO new=TRACE",
                user="admin%d" % v.num("adm", 1, 4))
        for n in range(1, 7):
            free = max(0, 100 - n * 19)
            log.add("system.log", cause_at + dt.timedelta(minutes=n * 14), "WARN" if free < 30 else "INFO",
                    "disk_usage mount=/var/lib/core", free_percent=free)
    else:
        truth.update(primary_service="integrator", cause="тайм-аут интегратора уменьшен, повторы идут без ключа "
                     "идемпотентности")
        log.add("system.log", cause_at, "INFO",
                "config_changed service=integrator key=core_timeout_s old=30 new=%d" % v.num("to", 1, 3),
                user="admin%d" % v.num("adm", 1, 4))

    delay = v.num("onset", 35, 95) if scenario != "disk" else v.num("onset", 86, 110)
    onset = cause_at + dt.timedelta(minutes=delay)
    symptom = onset + dt.timedelta(minutes=v.num("symptom", 48, 130))
    mitigated = symptom + dt.timedelta(minutes=v.num("mitigated", 40, 70))
    first_failure = None
    for number in range(total_sales):
        when = start + step * number
        item = sale(v, number)
        rid = log.req(str(number))
        log.add("pos.log", when, "INFO", "sale_closed", branch=item["branch"], receipt=item["receipt"],
                sum=money(item["sum"]), req=rid)
        log.add("gateway.log", when + dt.timedelta(seconds=1), "INFO", "POST /sales", status=202, req=rid)
        if scenario == "format":
            hit = item["branch"] == branch
        elif scenario == "disk":
            hit = True
        else:
            hit = v.num("slow%d" % number, 0, 2) == 0
        if hit and onset <= when < mitigated:
            affected.append(item)
            first_failure = first_failure or (when + dt.timedelta(seconds=2), rid)
            t = when + dt.timedelta(seconds=2)
            if scenario == "format":
                log.add("integrator.log", t, "ERROR", "parse_error field=date", receipt=item["receipt"],
                        value=when.strftime("%m/%d/%y"), action="skipped", req=rid)
            elif scenario == "disk":
                log.add("integrator.log", t, "INFO", "forwarded", receipt=item["receipt"], req=rid)
                log.add("core.log", t + dt.timedelta(seconds=1), "ERROR", "write_failed reason=ENOSPC",
                        receipt=item["receipt"], req=rid)
            else:
                log.add("integrator.log", t, "WARN", "timeout waiting=core", receipt=item["receipt"], attempt=1,
                        req=rid)
                log.add("core.log", t + dt.timedelta(seconds=4), "INFO", "saved", receipt=item["receipt"],
                        sum=money(item["sum"]), req=rid)
                log.add("integrator.log", t + dt.timedelta(seconds=5), "INFO", "retry", receipt=item["receipt"],
                        attempt=2, req=rid)
                log.add("core.log", t + dt.timedelta(seconds=6), "INFO", "saved", receipt=item["receipt"],
                        sum=money(item["sum"]), req=rid)
        else:
            log.add("integrator.log", when + dt.timedelta(seconds=2), "INFO", "forwarded",
                    receipt=item["receipt"], req=rid)
            log.add("core.log", when + dt.timedelta(seconds=3), "INFO", "saved", receipt=item["receipt"],
                    sum=money(item["sum"]), req=rid)
        # посторонний шум и ложные следы
        noise = v.num("noise%d" % number, 0, 99)
        if noise < 3:
            log.add("system.log", when + dt.timedelta(seconds=9), "ERROR", "printer_offline",
                    host="pos-" + v.choice("ph%d" % number, BRANCHES), retry="auto")
        elif noise < 5:
            log.add("gateway.log", when + dt.timedelta(seconds=7), "WARN", "POST /login", status=401,
                    user="cashier%d" % v.num("cu%d" % number, 1, 9))
        elif noise < 7:
            log.add("core.log", when + dt.timedelta(seconds=8), "WARN", "slow_query table=stock",
                    ms=v.num("ms%d" % number, 900, 4000))
    assert first_failure and len(affected) >= 10

    log.add("system.log", mitigated, "INFO", "duty_engineer action=workaround_applied", user="engineer")
    after = symptom
    if scenario == "format":
        log.add("core.log", symptom, "ERROR", "report_check negative_stock", sku="P%03d" % v.num("sku", 1, 40),
                value=-v.num("neg", 3, 60))
        log.add("gateway.log", symptom + dt.timedelta(minutes=6), "WARN", "user_complaint text=revenue_mismatch",
                branch=branch)
        log.add("system.log", after + dt.timedelta(minutes=34), "INFO", "manual_reimport", user="operator",
                file="%s_%s.csv" % (branch, day.strftime("%Y%m%d")))
        for index, item in enumerate(affected[: len(affected) // 3] +
                                     [sale(v, n) for n in range(3)]):
            log.add("core.log", after + dt.timedelta(minutes=35, seconds=index), "INFO",
                    "saved source=manual", receipt=item["receipt"], sum=money(item["sum"]))
        log.add("core.log", after + dt.timedelta(minutes=52), "ERROR", "duplicate_receipt report_total_inflated")
    elif scenario == "disk":
        log.add("core.log", symptom, "ERROR", "index_corrupted table=sales")
        log.add("gateway.log", symptom + dt.timedelta(seconds=30), "ERROR", "GET /report", status=500)
        for n in range(1, v.num("restarts", 4, 8)):
            log.add("system.log", symptom + dt.timedelta(minutes=n), "ERROR", "service_restart service=core",
                    attempt=n)
        log.add("system.log", symptom + dt.timedelta(minutes=25), "INFO", "manual_delete path=/var/lib/core/wal",
                user="operator")
        log.add("core.log", symptom + dt.timedelta(minutes=27), "ERROR", "journal_missing recovery_impossible")
    else:
        log.add("gateway.log", symptom, "WARN", "user_complaint text=revenue_doubled", branch=branch)
        log.add("core.log", symptom + dt.timedelta(minutes=3), "ERROR", "report_check duplicate_receipts",
                count="many")
        log.add("system.log", symptom + dt.timedelta(minutes=28), "INFO", "manual_delete table=sales",
                user="accountant", condition="same_sum_same_day")
        log.add("core.log", symptom + dt.timedelta(minutes=29), "ERROR", "integrity_check missing_receipts",
                count=v.num("miss", 4, 19))

    errors = sum(1 for rows in log.rows.values() for row in rows if " ERROR " in row[2])
    truth.update(
        cause_time=cause_at.strftime("%H:%M:%S"),
        first_failure_time=first_failure[0].strftime("%H:%M:%S"),
        first_failure_req=first_failure[1],
        symptom_time=symptom.strftime("%H:%M:%S"),
        affected=len(affected),
        affected_sum=money(sum(item["sum"] for item in affected)),
        errors=errors,
    )
    return {name: log.text(name) for name in FILES}, truth
