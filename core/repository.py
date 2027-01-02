"""Append-only revisions. A journal entry publishes a whole validated change."""
from datetime import datetime, timezone
import difflib
import json
import os
from pathlib import Path
import re
import uuid

from enterprise import LAYERS, index, need, validate


from exchange import stamp, slug, encode, digest, save, read


def journal(r):
    return sorted((r / "changes/journal").glob("S-*.json"))


def published(r, cid):
    """The (sid, entry) of the journal record that committed a proposal, else None."""
    for path in journal(r):
        entry = read(path)
        if entry.get("proposal") == cid:
            return path.stem, entry
    return None


def pending(r):
    done = {e["proposal"] for e in (read(p) for p in journal(r)) if e.get("proposal")}
    return sorted(x.stem for x in (r / "changes/proposals").glob("C-*.json")
                  if x.stem not in done and not (r / "inbox/approvals" / x.name).exists())


DECISION_WORDS = dict(approve="принято", reject="отклонено", close="закрыто")


def decisions(r):
    """Owner decisions: the change journal, approval receipts and closed packages."""
    found = []
    for path in journal(r):
        entry = read(path)
        found.append(dict(action=entry["action"], id=path.stem, owner=entry["owner"],
                          reason=entry["reason"], at=entry["at"], journal=True))
    for path in sorted((r / "inbox/approvals").glob("C-*.json")):
        entry = read(path)
        found.append(dict(action=entry["action"], id=path.stem, owner=entry["owner"],
                          reason=entry["reason"], at=entry["at"], journal=False))
    for path in sorted((r / "integrations/marketing/receipts").glob("P-*.json")):
        entry = read(path)
        if entry.get("status") == "closed":
            found.append(dict(action="close", id=path.stem, owner=entry["owner"],
                              reason=entry["reason"], at=entry["at"], journal=False))
    return found


def last_decision(r):
    """The newest owner decision; on a tie the journal entry wins."""
    found = decisions(r)
    if not found:
        return None
    newest = max(datetime.fromisoformat(x["at"]) for x in found)
    top = [x for x in found if datetime.fromisoformat(x["at"]) == newest]
    return next((x for x in top if x["journal"]), top[0])


def decision_line(decision):
    if decision is None:
        return "Последнее решение владельца: нет"
    return (f"Последнее решение владельца: {DECISION_WORDS[decision['action']]} "
            f"{decision['id']}, владелец {decision['owner']}, {decision['at']}, "
            f"основание «{decision['reason']}»")


def next_step(open_ids, waiting, registry):
    """The first matching next action for the owner."""
    if open_ids:
        return "./ekit review " + open_ids[0]
    if waiting:
        first = sorted(waiting, key=lambda row: row["id"])[0]
        if any(not row["imported"] for row in waiting):
            return "./ekit import marketing --review"
        step = "./ekit close " + first["id"]
        if first["report"]:
            step += " или ./ekit evidence " + first["id"]
        return step
    if not registry:
        return "./ekit propose <файл-кандидата>"
    return "./ekit explore"


groups = dict(enterprise=["elements", "relations", "views"],
              knowledge=["sources", "claims", "evidence"],
              decisions=["questions", "options", "experiments", "decisions"])


def load_repo(r, cfg):
    head, registry = "S-000000", {}
    data = dict(profile="edgy-ru/2", scope=cfg["name"], state=cfg["state"])
    for layer, names in groups.items():
        data[layer] = {name: [] for name in names}
    for n, path in enumerate(journal(r), 1):
        entry = read(path)
        need(path.stem == f"S-{n:06}" and head == entry["base"], "Разрыв журнала")
        head = path.stem
        data["scope"] = entry["scope"]
        for key in ("asOf", "legacy"):
            data.pop(key, None)
        data.update(entry["metadata"])
        for uid, meta in entry["records"].items():
            need(meta["revision"] == registry.get(uid, {}).get("revision", 0) + 1, uid)
            registry[uid] = meta
            record = read(r / meta["path"])
            need(record["id"] == uid and digest(record) == meta["digest"], "Изменена запись " + uid)
    for uid, meta in sorted(registry.items()):
        if meta["status"] == "active":
            data[meta["layer"]][meta["group"]].append(read(r / meta["path"]))
    if registry:
        validate(data)
    return head, data, registry


def propose(r, cfg, candidate):
    head, old, reg = load_repo(r, cfg)
    validate(candidate)
    candidate.pop("$schema", None)
    need(candidate["state"] == cfg["state"], "Нельзя смешивать current и target")
    need(not reg or old["scope"] == candidate["scope"], "Изменилась граница модели")
    before, kinds = index(old)
    after, new_kinds = index(candidate)
    changes = {}
    for uid in sorted(before.keys() | after.keys()):
        if before.get(uid) == after.get(uid):
            continue
        if uid in reg:
            need(uid in before and (uid not in after or kinds[uid] == new_kinds[uid]),
                 "Нельзя повторно использовать ID " + uid)
            if uid in after:
                need(before[uid].get("type") == after[uid].get("type"), "Изменён тип " + uid)
        changes[uid] = dict(group=new_kinds.get(uid, kinds.get(uid)), old=before.get(uid),
                            new=after.get(uid))
    metadata = {k:candidate[k] for k in ("asOf", "legacy") if k in candidate}
    need(changes or metadata != {k:old[k] for k in ("asOf", "legacy") if k in old}, "Нет изменений")
    obj = dict(base=head, scope=candidate["scope"], changes=changes, metadata=metadata)
    cid = "C-" + uuid.uuid4().hex[:8] + "-" + digest(obj)[:16]
    save(r / "changes/proposals" / (cid + ".json"), obj)
    print(cid)


def decide(r, cfg, a):
    cid = a.item
    seen = published(r, cid)
    if seen is not None:
        sid, event = seen
        if a.cmd == "approve":
            path = r / "inbox/approvals" / (cid + ".json")
            if not path.exists():
                save(path, {k: event[k] for k in ("owner", "reason", "at", "action", "proposal")})
            print(sid)
            return
        need(a.cmd != "reject", "Заявка уже принята " + sid + ": отклонение невозможно")
    else:
        need(cid in pending(r), "Нет открытой заявки " + cid)
    obj = read(r / "changes/proposals" / (cid + ".json"))
    need(cid.endswith("-" + digest(obj)[:16]), "Заявка изменена")
    head, data, reg = load_repo(r, cfg)
    if a.cmd == "review":
        print("Основание:", obj["base"], "текущая версия:", head, "граница:", obj["scope"])
        print("Метаданные:", encode(obj["metadata"]))
        for uid, change in obj["changes"].items():
            print("".join(difflib.unified_diff(encode(change["old"]).splitlines(True),
                      encode(change["new"]).splitlines(True), uid, uid)))
        return
    need(a.owner.strip() and a.reason.strip(), "Укажите владельца и обоснование")
    event = dict(owner=a.owner, reason=a.reason, at=stamp(), action=a.cmd, proposal=cid)
    if a.cmd == "approve":
        need(head == obj["base"], "Устаревшая заявка: пересоберите по актуальной модели")
        data["scope"] = obj["scope"]
        records = {}
        for uid, change in obj["changes"].items():
            group, row = change["group"], change["new"]
            layer = next(k for k in groups if group in groups[k])
            data[layer][group] = [x for x in data[layer][group] if x["id"] != uid]
            if row:
                data[layer][group].append(row)
            rev = reg.get(uid, {}).get("revision", 0) + 1
            path = f"{layer}/{group}/{uid}/{rev:06}-{cid}.json"
            records[uid] = dict(path=path, revision=rev, group=group, layer=layer,
                                status="active" if row else "retired",
                                digest=digest(row or change["old"]))
        validate(data)
        for uid, meta in records.items():
            change = obj["changes"][uid]
            save(r / meta["path"], change["new"] or change["old"])
        sid = f"S-{int(head[2:])+1:06}"
        save(r / "changes/journal" / (sid + ".json"),
             dict(**event, base=head, scope=data["scope"], records=records, metadata=obj["metadata"]))
        print(sid)
    save(r / "inbox/approvals" / (cid + ".json"), event)
