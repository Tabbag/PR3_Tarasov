"""Индивидуальный вариант: все числа и настройки стенда выводятся из ФИО и группы.

Один и тот же студент на любой машине получает один и тот же вариант.
"""
import hashlib


def _norm(text):
    return " ".join(str(text).lower().replace("ё", "е").split())


def make_seed(lab, name, group):
    raw = "%s|%s|%s" % (lab, _norm(group), _norm(name))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


class Variant:
    def __init__(self, seed):
        self.seed = seed
        self.code = seed[:6].upper()

    def raw(self, key):
        data = ("%s|%s" % (self.seed, key)).encode("utf-8")
        return int.from_bytes(hashlib.sha256(data).digest()[:8], "big")

    def num(self, key, low, high, step=1):
        count = (high - low) // step + 1
        return low + step * (self.raw(key) % count)

    def choice(self, key, items):
        items = list(items)
        return items[self.raw(key) % len(items)]

    def shuffled(self, key, items):
        items = list(items)
        return sorted(items, key=lambda item: self.raw("%s|%r" % (key, item)))

    def sample(self, key, items, count):
        picked = self.shuffled(key, items)[:count]
        return [item for item in items if item in picked]

    def hexcode(self, key, length=8):
        data = ("%s|%s" % (self.seed, key)).encode("utf-8")
        return hashlib.sha256(data).hexdigest()[:length].upper()

    def port(self, key="port", offset=0):
        # диапазон 18000-18999, разные ключи разнесены по сотням
        return 18000 + offset * 100 + self.raw(key) % 90
