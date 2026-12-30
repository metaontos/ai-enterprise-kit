"""Enterprise side: publish approved projections, queue evidence and changes."""
from repository import *
from exchange import channel, conf, send, receive, check, PROJECTIONS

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
    for root, ent, peer in ((r, True, m), (m, False, r)):
        ch = channel(root, ent)
        save(ch / "connection.local.json", dict(**ids, peer=str(peer), mkit=str(cli), kit=str(kit)))
        save(ch / ".gitignore", "connection.local.json\n")
        for folder in ("inbox", "outbox", "receipts"):
            save(ch / folder / ".gitkeep", "")
    print(ids)




def review(root, ent):
    ch = channel(root, ent)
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
        print(path.stem, status, encode(packet))
        if ent:
            save(root / "inbox/approvals" / path.name, dict(status=status, package=packet))
            save(ch / "receipts" / path.name, dict(status="queued", at=stamp()))


def current(reg, b):
    meta = reg.get(b["product_id"], {})
    return meta.get("status") == "active" and meta["revision"] == b["revision"]


def enterprise_action(kit, r, cfg, a):
    if a.cmd == "connect":
        return connect(kit, r, cfg, a)
    need(conf(r, True)["enterprise_id"] == cfg["enterprise_id"], "Другая компания")
    if a.cmd == "import":
        return review(r, True)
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
    propose(r, cfg, data)
