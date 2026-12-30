"""Сравнение независимых сценариев одной услуги. Python 3.10+."""
import argparse
import json
import sys
from decimal import Decimal
from fractions import Fraction
from math import ceil
from pathlib import Path


def required(obj, key):
    if not isinstance(obj, dict) or not isinstance(obj.get(key), str) or not obj[key].strip():
        raise ValueError("Нужно непустое поле " + key)
    return obj[key].strip()


def calculate(row):
    name = required(row, "name")
    def number(key):
        raw = row.get(key)
        if type(raw) not in (int, float, Decimal):
            raise ValueError(f"{name}: нужно число {key}")
        value = Decimal(str(raw))
        if not value.is_finite() or value < 0 or abs(value.adjusted()) > 100:
            raise ValueError(f"{name}: неверная величина {key}")
        return Fraction(value)
    hours, other, reserve, unit, demand, price, cost, fixed, goal = map(
        number, "hours committed reserve hours_per_order demand price variable fixed owner_goal".split())
    if not unit or demand.denominator != 1:
        raise ValueError(f"{name}: нужны положительное время на заказ и целое число заказов")
    available = hours - other - reserve
    capacity = max(0, available // unit)
    volume = min(capacity, int(demand))
    margin = price - cost
    balance = volume * margin - fixed
    minimum = ceil((fixed + goal) / margin) if margin > 0 else None
    return dict(name=name, capacity=capacity, volume=volume, work=volume*unit,
                free=available-volume*unit, margin=margin, per_hour=margin/unit,
                balance=balance, minimum=minimum, gap=balance-goal,
                viable=balance >= goal and available >= 0 and margin > 0)


def fmt(value):
    return format(Decimal(value.numerator) / Decimal(value.denominator), ".2f")


def report(data):
    period, currency = required(data, "period"), required(data, "currency")
    rows = data.get("scenarios")
    if not isinstance(rows, list) or not rows:
        raise ValueError("Нужен непустой список scenarios")
    results = [calculate(row) for row in rows]
    if len({r["name"] for r in results}) != len(results):
        raise ValueError("Названия вариантов должны различаться")
    lines = [f"{period} · {currency}. Независимые варианты, не суммировать."]
    for r in results:
        lines += [r["name"],
                  f"  Мощность: {r['capacity']}; объём: {r['volume']}; занято ч: {fmt(r['work'])}; свободно сверх резерва ч: {fmt(r['free'])}",
                  f"  Вклад заказа: {fmt(r['margin'])}; на час: {fmt(r['per_hour'])}",
                  f"  Остаток до выплаты владельцу: {fmt(r['balance'])}; разница с целью: {fmt(r['gap'])}"]
        if r["free"] < 0:
            lines.append("  Уже принятые обязательства и резерв превышают фонд времени.")
        if r["minimum"] is None:
            lines.append("  Неположительный вклад. Рост объёма не создаёт покрытия.")
        else:
            verdict = "да" if r["viable"] else "нет"
            lines.append(f"  Нужно заказов: {r['minimum']}; денежная цель при данном объёме и фонде: {verdict}.")
    return "\n".join(lines)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path)
    try:
        print(report(json.loads(parser.parse_args().file.read_text(encoding="utf-8"), parse_float=Decimal)))
    except (ValueError, OSError, ArithmeticError) as error:
        sys.exit("Ошибка: " + str(error))
