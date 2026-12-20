"""Модуль адаптации филиала B. Приведите выгрузку work/inbox/branch_b.json к единому формату.

Единый формат записи (ровно эти поля и типы):
  {"date": "ГГГГ-ММ-ДД", "receipt": str, "sku": str, "qty": int, "sum_kop": int, "branch": "b"}
sum_kop - сумма строки (цена x количество) в копейках; без вычислений в float.
Испорченная строка (неверная дата, нечисловое количество, отрицательная цена или сумма) не должна
останавливать разбор: добавьте в errors строку с номером чека и причиной.
"""
FILE = "branch_b.json"


def convert(text):
    records, errors = [], []
    raise NotImplementedError("модуль адаптации B ещё не написан")
    return records, errors
