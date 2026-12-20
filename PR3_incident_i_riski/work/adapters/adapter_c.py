import xml.etree.ElementTree as ET
from datetime import datetime
from decimal import Decimal

FILE = "branch_c.xml"


def convert(text):
    records, errors = [], []

    root = ET.fromstring(text)

    for row in root.findall("sale"):
        receipt = row.get("no", "?")

        try:
            date = datetime.strptime(
                row.attrib["date"], "%Y%m%d"
            ).date().isoformat()

            good = row.find("good")
            qty = int(good.attrib["amount"])
            price = Decimal(good.attrib["price"])

            if price < 0:
                raise ValueError("Отрицательная цена")

            if qty <= 0:
                raise ValueError("Неверное количество")

            records.append({
                "date": date,
                "receipt": receipt,
                "sku": good.attrib["art"],
                "qty": qty,
                "sum_kop": int(price * qty * 100),
                "branch": "c"
            })

        except Exception as error:
            errors.append(f"{receipt}: {error}")

    return records, errors
