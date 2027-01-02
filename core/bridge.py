"""Enterprise side: publish approved projections, queue evidence and changes."""
import sys

from repository import *
from exchange import channel, conf, send, receive, check, problems, PROJECTIONS

def project_id(path):
    """The stored identifier of a project at path: (field, value) or None."""
    if (path / "mkit.yaml").is_file():
        found = re.search(r'^slug:\s*"?([a-z0-9-]+)', (path / "mkit.yaml").read_text(), re.M)
        return ("marketing_id", found[1] if found else None)
    if (path / "ekit.yaml").is_file():
        return ("enterprise_id", read(path / "ekit.yaml").get("enterprise_id"))
    return None


def connect(kit, r, cfg, a):
    m = Path(a.marketing).resolve()
    cli = Path(a.mkit).resolve()
    need((m / "mkit.yaml").is_file() and cli.is_file(), "Нужны инстанс и CLI mkit")
    need(cli != m / "mkit", "Укажите исходный mkit из ai-marketing-kit")
    need(re.search(r"(?m)^authority:\s*enterprise\s*$", (m / "mkit.yaml").read_text()),
         "Нужен маркетинговый инстанс mkit init --authority enterprise")
    name = re.search(r'^slug:\s*"?([a-z0-9-]+)', (m / "mkit.yaml").read_text(), re.M)
    need(name, "Не найден slug инстанса")
    ids = dict(enterprise_id=cfg["enterprise_id"], marketing_id=slug(name[1]))
    sides = ((r, True, m), (m, False, r))
    # All checks run before the first write, so a refusal changes no file.
    for root, ent, peer in sides:
        path = channel(root, ent) / "connection.local.json"
        if not path.is_file():
            continue
        old = read(path)
        was = {k: old.get(k) for k in ("enterprise_id", "marketing_id")}
        need(was == ids, "Смена партнёра: было " + encode(was) + ", стало " + encode(ids))
        prev = Path(old["peer"])
        if prev != peer:
            ident = project_id(prev)
            if ident and ident[1] and ident[1] == ids.get(ident[0]):
                need(False, "По прежнему пути " + str(prev) + " остался проект с теми же ID: "
                     + str(peer) + ". Возможна копия")
    for root, ent, peer in sides:
        ch = channel(root, ent)
        save(ch / "connection.local.json",
             dict(**ids, peer=str(peer), mkit=str(cli), kit=str(kit)), replace=True)
        save(ch / ".gitignore", "connection.local.json\n")
        for folder in ("inbox", "outbox", "receipts"):
            save(ch / folder / ".gitkeep", "")
    print(ids)


def cac_warning(root, packet):
    """Compare with the limit marketing had when it prepared this report."""
    b, m = packet["body"], packet["body"].get("metrics", {})
    if not {"spend_rub", "new_customers"} <= m.keys():
        return ""
    for path in (channel(root, True) / "outbox").glob("P-*.json"):
        sent = read(path)
        p = sent["body"]
        if sent["snapshot"] == packet["snapshot"] and p.get("product_id") == b["product_id"]:
            cap, spend, new = p.get("max_cac"), m["spend_rub"], m["new_customers"]
            if cap is None or p["currency"] != "RUB" or spend <= cap * new:
                return ""
            if not new:
                return f"расход {spend:g} ₽ без новых клиентов, предел max_cac {cap:g} ₽" if spend > cap else ""
            return f"новый клиент стоит {spend / new:.0f} ₽, предел max_cac {cap:g} ₽"
    return ""


def waiting(root):
    """Packages from marketing that still wait for the owner, with their flags."""
    ch = channel(root, True)
    if not (ch / "connection.local.json").exists():
        return []
    reg = load_repo(root, read(root / "ekit.yaml"))[2]
    rows = []
    for path in sorted((ch / "inbox").glob("P-*.json")):
        receipt = ch / "receipts" / path.name
        if receipt.exists() and read(receipt)["status"] == "closed":
            continue
        if "MS-" + str(int(path.stem[2:], 16)) in reg:
            continue
        packet = read(path)
        b = packet["body"]
        kind = "отчёт" if "metrics" in b else "предложение"
        notes = [f'{kind} по {b["product_id"]}, ревизия {b["revision"]}']
        if not current(reg, b):
            notes.append("подготовлен для прежней версии" if "metrics" in b else "conflict: условия изменились")
        if cac_warning(root, packet):
            notes.append("ВНИМАНИЕ: " + cac_warning(root, packet))
        if not receipt.exists():
            notes.append("ещё не импортирован")
        rows.append(dict(id=path.stem, imported=receipt.exists(), report="metrics" in b,
                         text=path.stem + " " + "; ".join(notes)))
    return rows


def incoming(root):
    """Text lines for the owner about packages from marketing."""
    return [row["text"] for row in waiting(root)]


def close(r, a):
    need(re.fullmatch("P-[0-9a-f]{24}", a.package), "Неверный ID пакета")
    need(a.owner.strip() and a.reason.strip(), "Укажите владельца и обоснование")
    path = channel(r, True) / "receipts" / (a.package + ".json")
    need(path.is_file(), "Сначала выполните import marketing --review")
    receipt = read(path)
    need(receipt["status"] == "queued", "Пакет уже закрыт")
    save(path, dict(status="closed", queued=receipt["at"], at=stamp(),
                    owner=a.owner, reason=a.reason), replace=True)
    print("Закрыто", a.package)



def review(root, ent):
    ch = channel(root, ent)
    new = 0
    for path in sorted((ch / "inbox").glob("P-*.json")):
        packet = receive(root, ent, path.stem)
        if (ch / "receipts" / path.name).exists():
            continue
        b = packet["body"]
        status = "pending"
        if ent:
            _, _, reg = load_repo(root, read(root / "ekit.yaml"))
            if not current(reg, b):
                status = "historical" if "metrics" in b else "conflict"
            if b["contract"] == "audience-evidence/1":
                status += f': {b["channel"]}, чистое изменение {b["metrics"]["closing"]-b["metrics"]["opening"]:+d}; не доказательство причины'
            elif "metrics" in b and (b["metrics"].get("clicks", 0) < 30 or b["metrics"].get("leads", 0) < 5):
                status += ": недостаточно данных для вывода"
            for note in [cac_warning(root, packet), *problems(b)]:
                if note:
                    status += "; ВНИМАНИЕ: " + note
        new += 1
        print(path.stem, status, encode(packet))
        if ent:
            save(root / "inbox/approvals" / path.name, dict(status=status, package=packet))
            save(ch / "receipts" / path.name, dict(status="queued", at=stamp()))
    if ent and not new:
        print("Новых пакетов нет. Ждут решения:", len(incoming(root)))


def current(reg, b):
    meta = reg.get(b["product_id"], {})
    return meta.get("status") == "active" and meta["revision"] == b["revision"]


def enterprise_action(kit, r, cfg, a):
    if a.cmd == "connect":
        return connect(kit, r, cfg, a)
    need(conf(r, True)["enterprise_id"] == cfg["enterprise_id"], "Другая компания")
    if a.cmd == "import":
        return review(r, True)
    if a.cmd == "close":
        return close(r, a)
    head, data, reg = load_repo(r, cfg)
    rows, kinds = index(data)
    if a.cmd == "export":
        need(reg, "Нет утверждённой модели")
        b = read(Path(a.brief)) if a.brief else None
        if b is not None:
            check(b, True)
        uid = b.get("product_id") if b is not None else a.product
        if uid:
            need(rows.get(uid, {}).get("type") == "product", "Сверьте продукт и ревизию")
            props = rows[uid].get("properties", {})
            header = dict(contract="product-context/1", revision=reg[uid]["revision"], product_id=uid)
        else:
            purposes = [x["properties"] for x in data["enterprise"]["elements"]
                        if x["type"] == "purpose" and "purpose" in x.get("properties", {})]
            need(len(purposes) == 1, "Нужен один purpose с properties.purpose")
            props = purposes[0]
            header = dict(contract="business-context/1", revision=int(head[2:]))
        keys = set(PROJECTIONS[header["contract"]].split()) - header.keys()
        if uid:
            keys.add("max_cac")
        expected = {k:v for k,v in props.items() if k in keys}
        generated = dict(**header, **expected)
        need(b is None or encode(generated) == encode(b),
             "Бриф не совпадает с утверждённым properties")
        return send(r, True, generated, head, a.dry_run)
    packet = receive(r, True, a.package)
    b = packet["body"]
    need("metrics" in b and kinds.get(a.claim) == "claims" and rows[a.claim]["subject"] == b["product_id"],
         "Нужно наблюдение и утверждение об этом продукте")
    need(not problems(b), ". ".join(problems(b)))
    need(current(reg, b), "Историческая ревизия: только ручной анализ")
    m = b["metrics"]
    if b["contract"] == "audience-evidence/1":
        need(rows[a.claim]["kind"] == "observed" and a.stance == "supports",
             "Движение аудитории подтверждает только наблюдение, не влияние кампании")
        m = dict(m, channel=b["channel"], net=b["metrics"]["closing"]-b["metrics"]["opening"])
    else:
        need(m.get("clicks", 0) >= 30 and m.get("leads", 0) >= 5, "Недостаточная выборка")
    n = str(int(a.package[2:], 16))
    need("MS-" + n not in reg, "Свидетельство уже обработано")
    data["knowledge"]["sources"].append(dict(id="MS-" + n, title=b["report"],
        locator="integrations/marketing/inbox/" + a.package + ".json"))
    data["knowledge"]["evidence"].append(dict(id="ME-" + n, source="MS-" + n, claim=a.claim,
        stance=a.stance, excerpt=f'{b["start"]} / {b["end"]}, {b["experiment"]}: {json.dumps(m)}'))
    if cac_warning(r, packet):
        print("ВНИМАНИЕ:", cac_warning(r, packet), file=sys.stderr)
    propose(r, cfg, data)
