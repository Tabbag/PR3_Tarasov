"""Выгрузки касс четырёх филиалов в разных форматах и эталон единого формата."""
import datetime as dt
import json

BROKEN = 3  # столько испорченных строк в каждой выгрузке


def _rows(v, branch, count):
    base = dt.date(2026, 3, 1)
    for n in range(count):
        key = "%s-%d" % (branch, n)
        yield {"date": base + dt.timedelta(days=v.num("d" + key, 0, 88)),
               "receipt": "%s-%s%04d" % (branch.upper(), v.code[:2], n + 1),
               "sku": "P%03d" % v.num("k" + key, 1, 60), "qty": v.num("q" + key, 1, 12),
               "price": v.num("p" + key, 150, 250000)}


def _comma(kop):
    return "%d,%02d" % divmod(kop, 100)


def _dot(kop):
    return "%d.%02d" % divmod(kop, 100)


def build(v):
    """Возвращает ({имя файла: текст}, {филиал: [эталонные записи]})."""
    files, truth = {}, {}
    for branch in "abcd":
        count = v.num("count-" + branch, 25, 60)
        rows = list(_rows(v, branch, count))
        bad = set(v.shuffled("bad-" + branch, range(count))[:BROKEN])
        kinds = {index: position for position, index in enumerate(sorted(bad))}
        truth[branch] = [
            {"date": r["date"].isoformat(), "receipt": r["receipt"], "sku": r["sku"], "qty": r["qty"],
             "sum_kop": r["qty"] * r["price"], "branch": branch}
            for i, r in enumerate(rows) if i not in bad]
        prepared = []
        for i, r in enumerate(rows):
            r = dict(r, date_text=None, qty_text=r["qty"], price_value=r["price"])
            kind = kinds.get(i)
            r["date_text"] = r["date"].strftime({"a": "%d.%m.%Y", "b": "%Y-%m-%dT12:00:00", "c": "%Y%m%d",
                                                  "d": "%d/%m/%Y"}[branch])
            if kind == 0:
                r["date_text"] = "31.02.2026" if branch == "a" else "нет даты"
            elif kind == 1:
                r["qty_text"] = "много"
            elif kind == 2:
                r["price_value"] = -r["price"]
            prepared.append(r)
        if branch == "a":
            lines = ["дата;чек;артикул;количество;цена"]
            for r in prepared:
                price = _comma(abs(r["price_value"]))
                lines.append("%s;%s;%s;%s;%s%s" % (r["date_text"], r["receipt"], r["sku"], r["qty_text"],
                                                   "-" if r["price_value"] < 0 else "", price))
            files["branch_a.csv"] = "\n".join(lines) + "\n"
        elif branch == "b":
            files["branch_b.json"] = json.dumps({"currency": "RUB-kopeck", "sales": [
                {"closed_at": r["date_text"], "check": r["receipt"], "item": {"code": r["sku"], "count": r["qty_text"]},
                 "price_kop": r["price_value"]} for r in prepared]}, ensure_ascii=False, indent=1) + "\n"
        elif branch == "c":
            lines = ['<?xml version="1.0" encoding="UTF-8"?>', "<sales>"]
            for r in prepared:
                lines.append('  <sale date="%s" no="%s"><good art="%s" amount="%s" price="%s%s"/></sale>' % (
                    r["date_text"], r["receipt"], r["sku"], r["qty_text"], "-" if r["price_value"] < 0 else "",
                    _dot(abs(r["price_value"]))))
            files["branch_c.xml"] = "\n".join(lines + ["</sales>"]) + "\n"
        else:
            files["branch_d.txt"] = "".join(
                "N=%s|D=%s|ART=%s|SUM=%s%s|CNT=%s\n" % (
                    r["receipt"], r["date_text"], r["sku"], "-" if r["price_value"] < 0 else "",
                    _comma(abs(r["price_value"]) * r["qty"]), r["qty_text"]) for r in prepared)
    return files, truth
