import csv
import io
from datetime import datetime
from decimal import Decimal

FILE = "branch_a.csv"


def convert(text):
    records, errors = [], []

    reader = csv.DictReader(
        io.StringIO(text.lstrip("\ufeff")),
        delimiter=";"
    )

    for row in reader:
        receipt = row.get("чек", "?")

        try:
            date = datetime.strptime(
                row["дата"], "%d.%m.%Y"
            ).date().isoformat()

            qty = int(row["количество"])
            price = Decimal(row["цена"].replace(",", "."))

            if price < 0:
                raise ValueError("Отрицательная цена")

            if qty <= 0:
                raise ValueError("Неверное количество")

            records.append({
                "date": date,
                "receipt": receipt,
                "sku": row["артикул"],
                "qty": qty,
                "sum_kop": int(price * qty * 100),
                "branch": "a"
            })

        except Exception as error:
            errors.append(f"{receipt}: {error}")

    return records, errors
