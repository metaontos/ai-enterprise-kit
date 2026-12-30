"""Shared file protocol. No business logic, model or runtime imports."""
from datetime import date, datetime, timezone
from pathlib import Path
import hashlib
import json
import math
import os
import re
import uuid


def need(ok, message):
    if not ok:
        raise ValueError(message)


def stamp():
    return datetime.now(timezone.utc).isoformat()


def slug(s):
    need(re.fullmatch("[a-z0-9][a-z0-9-]{0,79}", s), "Неверный slug")
    return s


def encode(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False) + "\n"


def digest(obj):
    return hashlib.sha256(encode(obj).encode()).hexdigest()


def save(path, obj, replace=False):
    path.parent.mkdir(parents=True, exist_ok=True)
    text = obj if isinstance(obj, str) else encode(obj)
    tmp = path.with_name("." + uuid.uuid4().hex)
    try:
        tmp.write_text(text, encoding="utf-8")
        if replace:
            os.replace(tmp, path)
        elif path.exists():
            need(path.read_text() == text, f"Конфликт версий: {path}")
        else:
            os.link(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def read(path):
    def unique(pairs):
        obj = dict(pairs)
        need(len(obj) == len(pairs), "Повтор JSON-ключа")
        return obj
    obj = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique)
    need(type(obj) is dict, "Нужен объект JSON")
    encode(obj)
    return obj


def fields(d, keys):
    need(type(d) is dict, "Нужен объект с полями: " + keys)
    missing, extra = sorted(set(keys.split()) - set(d)), sorted(set(d) - set(keys.split()))
    need(not missing and not extra, ". ".join(
        label + ", ".join(names) for label, names in
        (("Не заполнены поля: ", missing), ("Лишние поля: ", extra)) if names))


DATES = re.compile(r"(?<!\d)(?:(?:19|20)\d\d-(?:0[1-9]|1[0-2])-(?:0[1-9]|[12]\d|3[01])"
                   r"|(?:\d\d\.\d\d ?[-–—] ?)?\d\d\.\d\d\.(?:19|20)\d\d)(?!\d)")
DIGITS = re.compile(r"\+?\(?\d(?:[^\S\n]|[\d().‑–—-])*\d")
AMOUNT = r"(\d{1,3}(?:[^\S\n]\d{3})+|\d{1,7})(?:\.\d\d?)?"
RANGE = re.compile(AMOUNT + r"[^\S\n]*[-–—][^\S\n]*" + AMOUNT)


def has_phone(s):
    """Ten or more digits in one group, except dates and plausible amount ranges."""
    for found in DIGITS.findall(DATES.sub("|", s)):
        if len(re.sub(r"\D", "", found)) < 10:
            continue
        pair = RANGE.fullmatch(found)
        if pair:
            low, high = (int(re.sub(r"\D", "", x)) for x in pair.groups())
            if low <= high <= low * 10:
                continue
        return True
    return False


def text(s):
    need(type(s) is str and s.strip() and len(s) < 2000 and "@" not in s
         # Both patterns: packages accepted by earlier versions must stay readable.
         and not (re.search(r"\d[\d ()-]{9,}\d", s) and has_phone(s)),
         "Проверьте текст и персональные данные")


PROJECTIONS = {
    "business-context/1": "purpose goals restrictions decision",
    "product-context/1": "product_id product_slug description price currency restrictions decision",
}


def check(b, outbound):
    kind = b["contract"]
    allowed = PROJECTIONS if outbound else {
        "marketing-evidence/1", "audience-evidence/1", "change-proposal/1"}
    need(kind in allowed, "Неверный контракт")
    base = "contract revision "
    product = "product_id product_slug "
    extra = {**PROJECTIONS,
             "marketing-evidence/1": product + "experiment start end report metrics",
             "audience-evidence/1": product + "experiment start end report channel metrics",
             "change-proposal/1": product + "proposal reason evidence"}[kind]
    if kind == "product-context/1" and "max_cac" in b:
        extra += " max_cac"
        cap = b["max_cac"]
        need(type(cap) in (int, float) and math.isfinite(cap) and cap >= 0, "Недопустимый max_cac")
    fields(b, base + extra)
    need(type(b["revision"]) is int and b["revision"] > 0, "Нужна положительная ревизия")
    for key, value in b.items():
        if key not in ("revision", "price", "metrics", "max_cac"):
            text(value)
    if "product_id" in b:
        slug(b["product_slug"])
        need(re.fullmatch("[A-Z][A-Z0-9]*-[0-9]+", b["product_id"]), "Неверный ID")
    if "price" in b:
        need(type(b["price"]) in (float, int) and math.isfinite(b["price"]) and b["price"] >= 0
             and re.fullmatch("[A-Z]{3}", b["currency"]), "Проверьте цену и валюту")
    if "metrics" in b:
        need(date.fromisoformat(b["start"]) <= date.fromisoformat(b["end"]), "Период")
        m = b["metrics"]
        if kind == "audience-evidence/1":
            slug(b["channel"])
            need(type(m) is dict and {"opening", "closing"} <= set(m) <=
                 {"opening","closing","joined","left","course_visits","channel_clicks",
                  "attributed_joins","intro_requests","intro_attended","course_interest"},
                 "Нужны остатки аудитории и известные агрегаты одного канала")
            need(all(type(v) is int and v >= 0 for v in m.values()), "Нужны целые счётчики")
            if "joined" in m and "left" in m:
                need(m["closing"] - m["opening"] == m["joined"] - m["left"], "Не сходится движение подписок")
            if "attributed_joins" in m and "joined" in m:
                need(m["attributed_joins"] <= m["joined"], "Проверьте атрибуцию")
            return
        need(type(m) is dict and m and set(m) <= {"clicks", "leads", "payments", "new_customers",
             "qualified_leads", "spend_rub", "revenue_rub"}, "Только агрегаты из словаря")
        for k, v in m.items():
            need(type(v) in ((int, float) if k.endswith("_rub") else (int,))
                 and math.isfinite(v) and v >= 0, "Проверьте метрику " + k)


def problems(b):
    """Stricter rules for new packages. Received ones are shown with a warning."""
    found = [f"Поле {k}: похоже на номер телефона" for k, v in b.items()
             if type(v) is str and has_phone(v)]
    m = b.get("metrics", {})
    if m and date.fromisoformat(b["end"]) > date.today():
        found.append("Период ещё не закончился: end " + b["end"])
    if "payments" in m and m.get("new_customers", 0) > m["payments"]:
        found.append(f'Новых клиентов ({m["new_customers"]}) больше, чем оплат ({m["payments"]})')
    return found


def contract_key(b):
    return b.get("product_id", "business")


def channel(root, enterprise):
    return root / "integrations" / ("marketing" if enterprise else "enterprise")


def conf(root, enterprise):
    return read(channel(root, enterprise) / "connection.local.json")


def send(root, ent, b, snapshot, dry=False):
    check(b, ent)
    need(not problems(b), ". ".join(problems(b)))
    c = conf(root, ent)
    peer = Path(c["peer"])
    reverse = conf(peer, not ent)
    need(Path(reverse["peer"]) == root and all(c[k] == reverse[k] for k in
         ("enterprise_id", "marketing_id")), "Проверьте адресата")
    packet = dict(enterprise_id=c["enterprise_id"], marketing_id=c["marketing_id"],
                  snapshot=snapshot, body=b)
    pid = "P-" + digest(packet)[:24]
    if dry:
        print(encode(packet))
        return
    ch = channel(root, ent)
    path = ch / "outbox" / (pid + ".json")
    if path.exists():
        stored = read(path)
        need({k:v for k,v in stored.items() if k != "created"} == packet, "Повреждён outbox")
        packet = stored
    else:
        packet["created"] = stamp()
    save(path, packet)
    save(channel(peer, not ent) / "inbox" / path.name, packet)
    print(pid)


def receive(root, ent, pid):
    need(re.fullmatch("P-[0-9a-f]{24}", pid), "Неверный ID пакета")
    c = conf(root, ent)
    path = channel(root, ent) / "inbox" / (pid + ".json")
    packet = read(path)
    fields(packet, "enterprise_id marketing_id snapshot body created")
    need(all(packet[k] == c[k] for k in ("enterprise_id", "marketing_id"))
         and pid == "P-" + digest({k:v for k,v in packet.items() if k != "created"})[:24]
         and packet == read(channel(Path(c["peer"]), not ent) / "outbox" / path.name),
         "Чужой или изменённый пакет")
    check(packet["body"], not ent)
    if ent:
        b = packet["body"]
        matches = [x for x in (channel(root, True) / "outbox").glob("P-*.json")
                   if read(x)["snapshot"] == packet["snapshot"] and all(
                   read(x)["body"].get(k) == b[k] for k in ("product_id","revision","product_slug"))]
        need(matches, "Нет исходного контекста продукта")
    return packet
