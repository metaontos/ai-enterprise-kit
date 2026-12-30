"""Локальный профиль модели для частичного анализа EDGY. Python 3.10+."""
import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "vendor/edgy-diagram/scripts"))
from edgy_core_links import CORE_LINKS

TRIPLES = {(a, v["en"], b) for a, b, v, _ in CORE_LINKS}
TYPES = {x for a, _, b in TRIPLES for x in (a, b)} | {"people", "object", "activity", "outcome"}


def need(ok, message):
    if not ok:
        raise ValueError(message)


def load(path):
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if isinstance(data, dict) and data.get("profile") == "edgy-ru/2":
        from enterprise import read_snapshot, project
        data = project(read_snapshot(path))
    return validate_v1(data)


def validate_v1(data):
    need(isinstance(data, dict) and data.get("profile") == "edgy-ru/1", "Нужен профиль edgy-ru/1")
    need(data.get("state") in ("current", "target"), "Укажите current или target")
    need(isinstance(data.get("scope"), str) and data["scope"].strip(), "Нет границы анализа")
    items = {}
    trees = {}
    for key in ("elements", "relations"):
        rows = data.get(key)
        need(isinstance(rows, list) and (key != "elements" or rows), "Проверьте " + key)
        for row in rows:
            need(isinstance(row, dict), "Нужен объект в " + key)
            uid = row.get("id")
            need(isinstance(uid, str) and re.fullmatch("[A-Z][A-Z0-9]*-[0-9]+", uid), f"Неверный ID: {uid}")
            need(uid not in items, "Повтор ID: " + uid)
            need(row.get("status") in ("observed", "reported", "hypothesis", "unknown", "proposed"), uid + ": статус")
            fields = ["basis", "type", "name"] if key == "elements" else ["basis", "source", "target", "kind", "verb"]
            for field in fields:
                need(isinstance(row.get(field), str) and row[field].strip(), f"{uid}: заполните {field}")
            if key == "elements":
                need(row["type"] in TYPES, uid + ": неизвестный тип")
            else:
                need("type" not in row, uid + ": у связи нет поля type")
                x, y, k = row["source"], row["target"], row["kind"]
                need(x != y and all("type" in items.get(i, {}) for i in (x, y)), uid + ": проверьте концы связи")
                triple = items[x]["type"], row["verb"], items[y]["type"]
                need(k in ("core", "link", "flow", "tree"), uid + ": вид связи")
                if k == "core" or row["verb"] in {v for _, v, _ in TRIPLES}:
                    need(k == "core" and triple in TRIPLES, uid + ": неверная опорная связь " + str(triple))
                if k == "tree":
                    trees.setdefault(x, set()).add(y)
            items[uid] = row
    for root in trees:
        stack, seen = [root], set()
        while stack:
            current = stack.pop()
            seen.add(current)
            children = trees.get(current, set())
            need(root not in children, "Цикл включения: " + root)
            stack.extend(children - seen)
    return data, items


def export(data, dest):
    lines = ["facet: all", "language: en", "legend: strip", "", "elements:"]
    order = {"process": 0, "capability": 1, "asset": 2}
    for e in sorted(data["elements"], key=lambda item: order.get(item["type"], 3)):
        name = e["name"]
        need(not any(c in name for c in ('"', "\n", "\r", "\\", " | ", " - ")), e["id"] + ": упростите подпись для TXT")
        tag = {"observed":"наблюдение","reported":"со слов","unknown":"неизвестно","hypothesis":"гипотеза","proposed":"предложение"}[e["status"]]
        lines.append(f'  - {e["type"]}: "{name} | {tag}" {{id: {e["id"]}}}')
    lines += ["", "relationships:"]
    for r in data["relations"]:
        need(r["kind"] == "core", "Автоэкспорт только для core. Подготовьте отдельную проекцию.")
        lines.append(f'  - "{r["source"]}" -> "{r["target"]}": "{r["verb"]}"')
    with Path(dest).open("x", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model")
    parser.add_argument("--compare", metavar="NEXT")
    parser.add_argument("--txt", metavar="NEW_FILE")
    args = parser.parse_args()
    data, items = load(args.model)
    print(f'Проверено. Элементы: {len(data["elements"])}. Связи: {len(data["relations"])}.')
    if args.compare:
        if any(json.loads(Path(p).read_text(encoding="utf-8")).get("profile") == "edgy-ru/2"
               for p in (args.model, args.compare)):
            from enterprise import compare, read_snapshot
            print(compare(read_snapshot(args.model), read_snapshot(args.compare)))
            if args.txt:
                export(data, args.txt)
            return
        other, after = load(args.compare)
        need(other["scope"] == data["scope"], "Разные границы анализа")
        for uid in sorted(items.keys() | after.keys()):
            if uid not in items:
                print("+", uid)
            elif uid not in after:
                print("-", uid)
            elif items[uid] != after[uid]:
                a, b = items[uid], after[uid]
                need(a.get("type") == b.get("type"), uid + ": смена типа требует нового ID")
                print("~", uid, ", ".join(k for k in sorted(a.keys() | b.keys()) if a.get(k) != b.get(k)))
    if args.txt:
        export(data, args.txt)


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError) as error:
        sys.exit("Ошибка: " + str(error))
