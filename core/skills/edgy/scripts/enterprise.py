"""EDGY RU 0.3. Локальные снимки, проверка и трассировка без внешних зависимостей."""
import argparse
from collections import defaultdict, deque
from datetime import date
import json
import math
from pathlib import Path
import re
import sys

from model import ROOT, need, validate_v1, export

SCHEMA = json.loads((ROOT / "schemas/enterprise.schema.json").read_text(encoding="utf-8"))
LAYERS = ("enterprise", "knowledge", "decisions")
BASE = ("elements", "relations")


def shape(value, spec, path="$"):
    """Только подмножество JSON Schema, используемое локальным контрактом."""
    if "$ref" in spec:
        spec = SCHEMA["$defs"][spec["$ref"].split("/")[-1]]
    if "const" in spec:
        need(value == spec["const"], path + ": неверный профиль")
        return
    kind = {dict:"object", list:"array", str:"string", int:"number", float:"number", bool:"boolean"}.get(type(value))
    expected = spec["type"]
    need(kind in (expected if isinstance(expected, list) else [expected]), f"{path}: ожидается {expected}")
    if "enum" in spec:
        need(value in spec["enum"], f"{path}: недопустимо {value}")
    if kind == "string":
        if "pattern" in spec:
            match = re.fullmatch if spec["pattern"].startswith("^") else re.search
            need(match(spec["pattern"], value), path + ": неверный формат или пустая строка")
        if spec.get("format") == "date":
            try:
                date.fromisoformat(value)
            except ValueError:
                raise ValueError(path + ": неверная дата") from None
    elif kind == "array":
        need(len(value) >= spec.get("minItems", 0), path + ": мало записей")
        seen = set()
        for i, item in enumerate(value):
            shape(item, spec["items"], f"{path}[{i}]")
            if spec.get("uniqueItems"):
                key = json.dumps(item, sort_keys=True)
                need(key not in seen, path + ": повтор записи")
                seen.add(key)
    elif kind == "object":
        for key in spec.get("required", []):
            need(key in value, f"{path}: нет {key}")
        for key, item in value.items():
            child = spec.get("properties", {}).get(key, spec.get("additionalProperties", True))
            need(child is not False, f"{path}: неизвестное поле {key}")
            if isinstance(child, dict):
                shape(item, child, path + "." + key)


def index(data):
    rows, kinds = {}, {}
    for layer in LAYERS:
        for group, records in data[layer].items():
            for obj in records:
                uid = obj["id"]
                need(uid not in rows, "Повтор ID: " + uid)
                rows[uid], kinds[uid] = obj, group
    return rows, kinds


def project(data, view=None):
    """Проекция для совместимости с инструментами 0.1/0.2, не источник истины."""
    rows, groups = index(data)
    if view:
        need(groups.get(view) == "views", "Нет представления " + view)
    old = dict(profile="edgy-ru/1", scope=data["scope"], state=data["state"])
    for group in BASE:
        old[group] = []
        for obj in data["enterprise"][group]:
            if view and obj["id"] not in rows[view][group]:
                continue
            c = rows[obj["claim"]]
            fields = ("type", "name") if group == "elements" else ("source", "target", "verb", "kind")
            old[group].append(dict(id=obj["id"], status=c["kind"], basis=c["basis"],
                                   **{k: obj[k] for k in fields}))
    return old


def validate(data):
    shape(data, SCHEMA)
    rows, groups = index(data)
    e, k, d = (data[x] for x in LAYERS)
    def link(obj, field, *allowed):
        val = obj[field]
        for uid in val if isinstance(val, list) else [val]:
            need(groups.get(uid) in allowed, f"{obj['id']}.{field}: неверная ссылка {uid} ({', '.join(allowed)})")
    for obj in e["elements"] + e["relations"]:
        link(obj, "claim", "claims")
        need(rows[obj["claim"]]["subject"] == obj["id"], obj["id"] + ": чужое основное утверждение")
    validate_v1(project(data))
    for v in e["views"]:
        link(v, "elements", "elements")
        link(v, "relations", "relations")
        for uid in v["relations"]:
            rel = rows[uid]
            need({rel["source"], rel["target"]} <= set(v["elements"]), v["id"] + ": нет концов " + uid)
    support = defaultdict(set)
    for ev in k["evidence"]:
        link(ev, "source", "sources")
        link(ev, "claim", "claims")
        support[ev["claim"]].add(ev["stance"])
    for c in k["claims"]:
        link(c, "subject", *BASE)
        if c["confidence"] != "unrated":
            need("confidenceReason" in c, c["id"] + ": поясните степень уверенности")
        if c["kind"] == "observed" and c.get("review") != "pending":
            need("supports" in support[c["id"]], c["id"] + ": наблюдению нужно свидетельство")
    for q in d["questions"]:
        link(q, "subjects", *BASE)
    for op in d["options"]:
        link(op, "question", "questions")
        link(op, "claims", "claims")
    for ex in d["experiments"]:
        link(ex, "claim", "claims")
        if ex["status"] in ("completed", "stopped"):
            need("result" in ex, ex["id"] + ": отсутствует итог")
        if ex["status"] == "completed":
            need("evidence" in ex, ex["id"] + ": завершённой проверке нужны данные")
        if "evidence" in ex:
            link(ex, "evidence", "evidence")
            need(all(rows[x]["claim"] == ex["claim"] for x in ex["evidence"]), ex["id"] + ": чужие результаты")
    accepted = set()
    for dec in d["decisions"]:
        link(dec, "question", "questions")
        link(dec, "option", "options")
        link(dec, "claims", "claims")
        q = dec["question"]
        need(rows[dec["option"]]["question"] == q, dec["id"] + ": вариант от другого вопроса")
        need(("confirmation" in dec) == (dec["status"] != "proposed"), dec["id"] + ": проверьте подтверждение владельца")
        if dec["status"] == "accepted":
            need(q not in accepted, q + ": два принятых решения")
            accepted.add(q)
    return data


def migrate(old):
    _, items = validate_v1(old)
    data = {"profile":"edgy-ru/2", "scope":old["scope"], "state":old["state"]}
    for layer in LAYERS:
        data[layer] = {k: [] for k in SCHEMA["properties"][layer]["properties"]}
    extra = {k:v for k,v in old.items() if k not in (*BASE, "profile", "scope", "state")}
    if extra:
        data["legacy"] = extra
    reserved = set(items)
    for group in BASE:
        for r in old[group]:
            uid = r["id"]
            cid = "K" + uid
            while cid in reserved:
                cid = "K" + cid
            reserved.add(cid)
            fields = ("id","name","type") if group == "elements" else ("id","source","target","kind","verb")
            obj = {k:r[k] for k in fields}
            extra = {k:v for k,v in r.items() if k not in (*fields,"status","basis")}
            if extra:
                obj["legacy"] = extra
            obj["claim"] = cid
            data["enterprise"][group].append(obj)
            statement = r.get("name") if group == "elements" else f"{r['source']} {r['verb']} {r['target']}"
            data["knowledge"]["claims"].append(dict(id=cid, subject=uid, statement=statement,
                kind=r["status"], basis=r["basis"], confidence="unrated", review="pending"))
    return validate(data)


def unique(pairs):
    record = {}
    for k, v in pairs:
        need(k not in record, "Повтор ключа: " + k)
        record[k] = v
    return record


def finite(s):
    v = float(s)
    need(math.isfinite(v), "Нечисловое значение: " + s)
    return v


def read_json(path):
    data = json.loads(Path(path).read_text(encoding="utf-8"), object_pairs_hook=unique,
                      parse_constant=finite, parse_float=finite)
    need(isinstance(data, dict), "Нужен объект JSON")
    return data


def read_snapshot(path):
    data = read_json(path)
    return migrate(data) if data.get("profile") == "edgy-ru/1" else validate(data)


def compare(a, b):
    need(a["scope"] == b["scope"], "Разные границы анализа")
    left, lg = index(a)
    right, rg = index(b)
    changes = []
    for k in ("state", "asOf", "legacy"):
        if a.get(k) != b.get(k):
            changes.append(f"~ {k}: {a.get(k)} → {b.get(k)}")
    for uid in sorted(left.keys() | right.keys()):
        if uid not in left:
            changes.append("+ " + uid)
        elif uid not in right:
            changes.append("- " + uid)
        else:
            x, y = left[uid], right[uid]
            need(lg[uid] == rg[uid] and x.get("type") == y.get("type"), uid + ": смена типа требует нового ID")
            fields = sorted(k for k in x.keys() | y.keys() if x.get(k) != y.get(k))
            if fields:
                changes.append("~ " + uid + ": " + ", ".join(fields))
    return "\n".join(changes) or "Изменений нет"


def findings(data):
    signs = defaultdict(set)
    for ev in data["knowledge"]["evidence"]:
        signs[ev["claim"]].add(ev["stance"])
    for c in data["knowledge"]["claims"]:
        key = c["id"]
        if c.get("review") == "pending":
            yield key, "требуется проверка основания"
        if "contradicts" in signs[key]:
            yield key, "противоречивые свидетельства" if "supports" in signs[key] else "есть опровержение"
        if not signs[key] and c["kind"] in ("hypothesis", "unknown"):
            yield key, "нет свидетельств"


def label(obj):
    for k in ("name", "statement", "title", "excerpt", "rationale", "plan", "verb", "question"):
        if k in obj:
            return obj[k]
    return obj["id"]


def paths(data, start, depth):
    """Типизированные пути проверки, не причинно-следственные выводы."""
    rows, groups = index(data)
    need(start in rows, "Нет ID: " + start)
    need(1 <= depth <= 12, "Глубина от 1 до 12")
    adj = defaultdict(set)
    def edge(x, y):
        adj[x].add(y)
    for uid, obj in rows.items():
        g = groups[uid]
        if g == "relations":
            for key in ("source","target"):
                edge(obj[key], uid)
                edge(uid, obj[key])
        elif g == "views":
            for x in obj["elements"] + obj["relations"]:
                edge(x, uid)
        elif g == "claims":
            edge(obj["subject"], uid)
        elif g == "evidence":
            edge(obj["source"], uid)
            edge(uid, obj["claim"])
            edge(obj["claim"], uid)
        elif g == "questions":
            for x in obj["subjects"]:
                edge(x, uid)
        elif g == "experiments":
            edge(obj["claim"], uid)
            edge(uid, obj["claim"])
        elif g in ("options","decisions"):
            for x in obj["claims"] + [obj["question"]]:
                edge(x, uid)
            if g == "decisions":
                edge(obj["option"], uid)
    queue = deque([[start]])
    seen = {start}
    while queue:
        path = queue.popleft()
        yield path
        if len(path) <= depth:
            for nxt in sorted(adj[path[-1]] - seen):
                seen.add(nxt)
                queue.append(path + [nxt])


def trace(data, uid, depth):
    rows, groups = index(data)
    lines = ["Связанные записи для проверки. Путь не доказывает причинность."]
    for path in paths(data, uid, depth):
        key = path[-1]
        obj = rows[key]
        value = label(obj)
        if groups[key] == "evidence":
            sign = "за" if obj["stance"] == "supports" else "против"
            value = f"{sign}: {value} ({rows[obj['source']]['locator']})"
        if groups[key] == "claims":
            value = f"{obj['subject']}: {value} [{obj['kind']}]"
        if groups[key] == "decisions":
            value = f"{rows[obj['option']]['name']} [{obj['status']}]. {value}"
        if groups[key] == "relations":
            value = f"{obj['source']} {obj['verb']} {obj['target']}"
        lines.append(" → ".join(path) + " · " + value)
    return "\n".join(lines)


def why(data, uid):
    rows, groups = index(data)
    need(groups.get(uid) == "decisions", "Ожидается ID решения: " + uid)
    dec = rows[uid]
    q = rows[dec["question"]]
    options = [v for v in data["decisions"]["options"] if v["question"] == q["id"]]
    choice = rows[dec["option"]]
    lines = [f"{q['id']}: {q['question']}", f"{uid} [{dec['status']}]: {choice['name']}",
             dec["rationale"], "Пересмотр: " + dec["revisit"], "", "Варианты:"]
    for op in options:
        lines.append(f"- {op['id']}: {op['name']}. {op['tradeoff']} ({', '.join(op['claims'])})")
    lines += ["", "Основания решения и выбранного варианта:"]
    remarks = defaultdict(list)
    for cid, flag in findings(data):
        remarks[cid].append(flag)
    for cid in dict.fromkeys(dec["claims"] + choice["claims"]):
        c = rows[cid]
        lines.append(f"- {cid} → {c['subject']} [{c['kind']}, {c['confidence']}]: {c['statement']}. {c['basis']}")
        for flag in remarks[cid]:
            lines.append("  - Внимание: " + flag)
        for ev in data["knowledge"]["evidence"]:
            if ev["claim"] == cid:
                src = rows[ev["source"]]
                sign = "За" if ev["stance"] == "supports" else "Против"
                lines.append(f"  - {sign}: {ev['id']} → {src['id']} ({src['locator']}): {ev['excerpt']}")
        for ex in data["decisions"]["experiments"]:
            if ex["claim"] == cid:
                lines.append(f"  - {ex['id']} [{ex['status']}]: {ex['plan']} Итог: {ex.get('result','не зафиксирован')}")
    return "\n".join(lines)


def report(data):
    rows, groups = index(data)
    lines = ["# " + data["scope"], "", "Состояние: " + data["state"], "", "## Требует проверки"]
    flags = list(findings(data))
    for cid, issue in flags:
        affected = [p[-1] for p in paths(data, cid, 3) if groups[p[-1]] == "decisions"]
        lines.append(f"- {cid} ({rows[cid]['subject']}): {issue}. Решения: {', '.join(affected) or 'не связаны'}.")
    if not flags:
        lines.append("Автоматических замечаний нет. Содержание не проверялось.")
    e, k, d = (data[x] for x in LAYERS)
    lines += ["", "## Управленческие вопросы"]
    for q in d["questions"]:
        lines += ["", "### " + q["id"] + " · " + q["question"], ""]
        for op in d["options"]:
            if op["question"] == q["id"]:
                lines.append(f"- {op['id']}: {op['name']}. Цена выбора: {op['tradeoff']}. Основания: {', '.join(op['claims'])}.")
        for dec in d["decisions"]:
            if dec["question"] != q["id"]:
                continue
            status = {"proposed":"предложено", "accepted":"принято", "rejected":"отклонено"}[dec["status"]]
            lines += ["", f"{dec['id']} ({status}): {rows[dec['option']]['name']}. {dec['rationale']}",
                      f"Основания: {', '.join(dec['claims'])}. Пересмотр: {dec['revisit']}"]
            if "confirmation" in dec:
                a = dec["confirmation"]
                lines.append(f"Владелец: {a['owner']}, {a['date']}. Запись: {a['record']}")
    if not d["questions"]:
        lines.append("Вопросы пока не записаны.")
    lines += ["", "## Предприятие", ""]
    for obj in e["elements"] + e["relations"]:
        title = obj.get("name") or f"{obj['source']} {obj['verb']} {obj['target']}"
        lines.append(f"- {obj['id']}: {title} ({obj['claim']})")
        for metric in obj.get("metrics", []):
            lines.append(f"  - {metric['name']}: {metric['value']} {metric['unit']} за период «{metric['period']}».")
        if obj.get("tags"):
            lines.append("  - Метки: " + ", ".join(obj["tags"]))
        for key, value in obj.get("properties", {}).items():
            lines.append(f"  - {key}: {value}")
    for view in e["views"]:
        lines.append(f"- {view['id']}: {view['name']}. {view['question']} Состав: {', '.join(view['elements'] + view['relations'])}.")
    lines += ["", "## Основания и свидетельства", ""]
    evidence = defaultdict(list)
    for item in k["evidence"]:
        evidence[item["claim"]].append(item)
    for c in k["claims"]:
        lines.append(f"- {c['id']} → {c['subject']} [{c['kind']}, {c['confidence']}]: {c['statement']}. Основание: {c['basis']}")
        if "confidenceReason" in c:
            lines.append("  - Оценка уверенности: " + c["confidenceReason"])
        for ev in evidence[c["id"]]:
            sign = "Поддерживает" if ev["stance"] == "supports" else "Противоречит"
            src = rows[ev["source"]]
            lines.append(f"  - {sign} ({ev['id']}): {ev['excerpt']} Источник: {src['id']}, {src['locator']}.")
    if d["experiments"]:
        lines += ["", "## Проверки", ""]
    for ex in d["experiments"]:
        lines += [f"- {ex['id']} → {ex['claim']} [{ex['status']}]: {ex['plan']}",
                  f"  - Успех: {ex['success']}. Отказ: {ex['failure']}",
                  f"  - Остановка: {ex['stop']}. Итог: {ex.get('result', 'пока не зафиксирован')}"]
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    for cmd in ("validate","migrate","diff","trace","why","report","export"):
        p = sub.add_parser(cmd)
        p.add_argument("file")
        if cmd in ("migrate","export"):
            p.add_argument("out")
        if cmd == "diff":
            p.add_argument("other")
        if cmd in ("trace", "why"):
            p.add_argument("id")
        if cmd == "trace":
            p.add_argument("--depth", type=int, default=3)
        if cmd == "export":
            p.add_argument("--view")
    args = parser.parse_args()
    if args.command == "migrate":
        data = migrate(read_json(args.file))
        out = json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
        with open(args.out, "x", encoding="utf-8") as dest:
            dest.write(out)
        print("Создан снимок; проверьте перенесённые основания:", args.out)
        return
    data = read_snapshot(args.file)
    if args.command == "validate":
        print("OK:", data["scope"], "·", len(index(data)[0]), "записей после нормализации")
        for cid, issue in findings(data):
            print(cid, issue)
    elif args.command == "diff":
        print(compare(data, read_snapshot(args.other)))
    elif args.command == "trace":
        print(trace(data, args.id, args.depth))
    elif args.command == "why":
        print(why(data, args.id))
    elif args.command == "report":
        print(report(data))
    elif args.command == "export":
        export(project(data, args.view), args.out)
        print("Записана проекция без слоя знаний и решений:", args.out)


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, RecursionError) as error:
        sys.exit("Ошибка: " + str(error))
