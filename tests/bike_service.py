"""Both Kits together on a fictional bike workshop. No live business data."""
from datetime import date, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import os
import shutil
import subprocess
import sys

kit = Path(__file__).resolve().parents[1]
os.environ["EKIT_HOME"] = str(kit)
os.environ.pop("MKIT_INSTANCE", None)
cli = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else kit.parent / "ai-marketing-kit/mkit"
sys.path.insert(0, str(kit / "core"))
sys.dont_write_bytecode = True
from exchange import check, digest, has_phone

OWNER = ("--owner", "Анна", "--reason", "Учебное решение")


def run(root, *args, fail=False):
    res = subprocess.run([str(x) for x in args], cwd=root, text=True, capture_output=True)
    assert (res.returncode != 0) == fail, (args, res.stdout, res.stderr)
    return res.stdout.strip(), res.stdout + res.stderr


def model():
    elements = [("PUR-01", "purpose", "Велосипед снова на ходу"),
                ("TSK-01", "task", "Подготовить велосипед к сезону"),
                ("PRD-01", "product", "Сезонное обслуживание")]
    rows = [dict(id=i, type=t, name=n, claim="K" + i) for i, t, n in elements]
    rows[0]["properties"] = dict(
        purpose="Помогать горожанам ездить на исправном велосипеде", goals="Получить 10 первых заказов",
        restrictions="Не обещать готовность в тот же день", decision="Учебная запись")
    rows[2]["properties"] = dict(
        product_slug="tune-up", description="Чистка, настройка тормозов и переключения", price=3500,
        max_cac=700, restrictions="Замена деталей оплачивается отдельно", decision="Учебная запись",
        cost_price=1900, supplier="СЕКРЕТНЫЙ ПОСТАВЩИК")
    claims = [dict(id="K" + i, subject=i, kind="reported", statement=n, confidence="unrated",
                   basis="Слова вымышленного владельца") for i, _, n in elements]
    claims.append(dict(id="KREL-01", subject="REL-01", kind="reported", statement="Услуга решает задачу",
                       confidence="unrated", basis="Слова вымышленного владельца"))
    return dict(profile="edgy-ru/2", scope="Велосервис", state="current",
                enterprise=dict(elements=rows, relations=[dict(id="REL-01", source="PRD-01", verb="serves",
                                target="TSK-01", kind="core", claim="KREL-01")], views=[]),
                knowledge=dict(sources=[], claims=claims, evidence=[]),
                decisions=dict(questions=[], options=[], experiments=[], decisions=[]))


def phones():
    parts = ("999", "123", "45", "67")
    # Assembled here so that the public file check does not see a number in the source.
    for sep in (" ", "-", ".", "–", "\u00a0", ""):
        for prefix in ("+7", "8", ""):
            assert has_phone("Звоните: " + sep.join(filter(None, (prefix, *parts)))), (sep, prefix)
    assert has_phone("8 (999) " + "-".join(parts[1:]))
    for safe in ("2 900 - 3 200", "10 000 - 15 000 ₽", "1 000 000 – 1 500 000", "2027-04-01 - 2027-04-14",
                 "01.04.2027-14.04.2027", "01.04-14.04.2027", "reports/2026-12-01-2026-12-14.md"):
        assert not has_phone(safe), safe


phones()
with TemporaryDirectory() as work:
    base = Path(work) / "Вело сервис"
    base.mkdir()
    r, m = base / "velo-enterprise", base / "velo-marketing"

    def write(name, obj):
        path = base / name
        path.write_text(json.dumps(obj, ensure_ascii=False))
        return path

    def e(*args, **kw):
        return run(r, "./ekit", *args, **kw)

    def mk(*args, **kw):
        return run(m, "./mkit", *args, **kw)

    def publish(data):
        cid = e("propose", write("candidate.json", data))[0]
        e("approve", cid, *OWNER)

    def accept(*flags):
        pid = e("export", "marketing", *flags)[0]
        mk("import", "enterprise", "--accept", pid, "Анна")
        return pid

    run(base, kit / "ekit", "init", r, "--id", "velo", "--name", "Велосервис")
    hint = run(base, cli, "init", m, "--authority", "enterprise", "--name", "Велосервис")[0]
    assert "ekit connect" in hint and "product-intake" not in hint
    assert "ekit connect" in run(m, cli, "status")[0]
    e("connect", m, "--mkit", cli)

    # AC-1, AC-4, AC-7: an empty instance shows decision and step lines,
    # reports no decision and points at propose.
    status = e("status")[0]
    assert "Последнее решение владельца: нет" in status
    assert "Следующий шаг: ./ekit propose <файл-кандидата>" in status

    # An incomplete product: only the missing field is named.
    data = model()
    publish(data)
    out = e("export", "marketing", "--product", "PRD-01", fail=True)[1]
    assert "Не заполнены поля: currency" in out and "description" not in out
    props = data["enterprise"]["elements"][2]["properties"]
    props["currency"] = "RUB"
    publish(data)

    # AC-2, AC-7: an approved change is the newest decision, the journal ID is
    # shown, and with data present the next step is explore.
    status = e("status")[0]
    assert "Последнее решение владельца: принято S-" in status
    assert "Следующий шаг: ./ekit explore" in status

    # AC-2: a later rejection becomes the newest decision and keeps its C-ID.
    other = model()
    other["enterprise"]["elements"][2]["properties"]["price"] = 3800
    rid = e("propose", write("reject.json", other))[0]
    e("reject", rid, "--owner", "Анна", "--reason", "Учебное решение")
    assert "Последнее решение владельца: отклонено " + rid in e("status")[0]

    # AC-5: open applications are listed in ascending order and review targets the first.
    first_open = model()
    first_open["enterprise"]["elements"][2]["properties"]["price"] = 3700
    a1 = e("propose", write("open-a.json", first_open))[0]
    second_open = model()
    second_open["enterprise"]["elements"][2]["properties"]["price"] = 3600
    a2 = e("propose", write("open-b.json", second_open))[0]
    status = e("status")[0]
    head_line = status.splitlines()[0]
    assert a1 in head_line and a2 in head_line
    assert (head_line.index(a1) < head_line.index(a2)) == (a1 < a2)
    assert "Следующий шаг: ./ekit review " + min(a1, a2) in status
    for cid in (a1, a2):
        e("reject", cid, "--owner", "Анна", "--reason", "Учебное решение")

    accept("--business")
    old = accept("--product", "PRD-01")
    assert "СЕКРЕТНЫЙ" not in (r / "integrations/marketing/outbox" / (old + ".json")).read_text()
    mk("new-product", "tune-up", "--title", "Сезонное обслуживание")
    assert not [p for p in (m / "products/tune-up").rglob("*.md") if "<slug>" in p.read_text()]

    def card(name, status, package, product="tune-up"):
        line = f"context_package: {package}\n" if package else ""
        (m / "inbox/approvals" / (name + ".md")).write_text(
            f"---\nid: {name}\ntype: post\nproduct: {product}\n{line}status: {status}   # решение\n---\n")
    for name, status in (("card-wait", "pending"), ("card-ok", "approved"),
                         ("card-done", "done"), ("card-no", "rejected")):
        card(name, status, old)
    assert "ВНИМАНИЕ" not in mk("status")[1]

    # New price: delivered, then accepted.
    revision = json.loads((m / "enterprise-context/PRD-01.json").read_text())["body"]["revision"]
    props["price"] = 2900
    publish(data)
    new = e("export", "marketing", "--product", "PRD-01")[0]
    assert new in mk("status")[0] and "card-ok" not in mk("status")[0]
    assert new in mk("context")[1]
    context = (m / ".agents/kit-context.md").read_text()
    assert new in context and "3500" in context
    mk("import", "enterprise", "--accept", new, "Анна")
    card("card-new", "pending", new)
    card("card-legacy", "approved", None)
    card("card-title", "approved", old, "Сезонное обслуживание")
    warned = mk("status")[0].split("перепроверить", 1)[1].split("Очередь одобрений")[0]
    assert all(x in warned for x in ("card-wait", "card-ok", "card-legacy", "card-title"))
    assert not any(x in warned for x in ("card-done", "card-no", "card-new"))
    assert new not in mk("context")[1]

    # Reports. The first one describes the previous accepted version.
    today = date.today()
    report = dict(contract="marketing-evidence/1", revision=revision + 1, product_id="PRD-01",
                  product_slug="tune-up", experiment="EXP-01", report="Цена 2 900 - 3 200, отчёт R-01",
                  start=str(today - timedelta(14)), end=str(today),
                  metrics=dict(clicks=120, leads=14, payments=5, new_customers=4, spend_rub=5200))

    def evidence(fail=False, **changes):
        return mk("export", "evidence", write("report.json", dict(report, **changes)), fail=fail)
    assert "не закончился" in evidence(True, end=str(today + timedelta(1)))[1]
    assert "больше, чем оплат" in evidence(True, metrics=dict(report["metrics"], new_customers=6))[1]
    assert "телефон" in evidence(True, report=".".join(("+7", "999", "123", "45", "67")))[1]
    assert "не принималась" in evidence(True, revision=99)[1]
    past, costly = evidence(revision=revision)[0], evidence()[0]
    cheap = evidence(metrics=dict(report["metrics"], spend_rub=2800))[0]
    proposal = dict(contract="change-proposal/1", revision=revision + 1, product_id="PRD-01",
                    product_slug="tune-up", proposal="Добавить запись на вечер", reason="Просьбы клиентов",
                    evidence="Учебный отчёт R-01")
    mk("export", "proposal", write("old.json", dict(proposal, revision=revision)), fail=True)
    idea = mk("export", "proposal", write("idea.json", proposal))[0]
    e("close", idea, *OWNER, fail=True)
    assert "ещё не импортирован" in e("status")[0]
    # AC-6: while a package is not imported the next step is the import.
    assert "Следующий шаг: ./ekit import marketing --review" in e("status")[0]
    seen = {x.split()[0]: x for x in e("import", "marketing", "--review")[0].splitlines() if x[:2] == "P-"}
    assert "historical" in seen[past] and "1300 ₽" in seen[costly] and "max_cac" not in seen[cheap]
    assert "Ждут решения: 4" in e("import", "marketing", "--review")[0]
    # AC-6: once imported, the next step closes the first package by ID and,
    # for a report, offers evidence as the alternative.
    status = e("status")[0]
    assert "Последнее решение владельца:" in status and "Следующий шаг:" in status
    first_pkg = min(past, costly, cheap, idea)
    step = "./ekit close " + first_pkg
    if first_pkg in (past, costly, cheap):
        step += " или ./ekit evidence " + first_pkg
    assert "Следующий шаг: " + step in status
    assert all(x in status for x in (past, costly, cheap, idea, "max_cac 700"))

    # The warning does not block the owner's decision.
    out = e("evidence", costly, "KPRD-01", "supports")
    assert "1300 ₽" in out[1] and costly in e("status")[0]
    e("approve", out[0], *OWNER)
    assert costly not in e("status")[0]
    e("close", idea, "--owner", "Анна", "--reason", " ", fail=True)
    for pid in (past, cheap, idea):
        e("close", pid, *OWNER)
    e("close", idea, *OWNER, fail=True)
    receipt = json.loads((r / "integrations/marketing/receipts" / (idea + ".json")).read_text())
    assert receipt["owner"] == "Анна" and receipt["reason"] == "Учебное решение"
    assert "Из маркетинга" not in e("status")[0]
    # AC-3: the last closed package is shown as the newest decision with its P-ID.
    assert "Последнее решение владельца: закрыто " + idea in e("status")[0]

    # A package delivered by an earlier Kit version stays readable, with a warning.
    body = dict(report, metrics=dict(report["metrics"], new_customers=6))
    check(body, False)
    sent = json.loads((m / "integrations/enterprise/outbox" / (costly + ".json")).read_text())
    legacy = dict(sent, body=body)
    pid = "P-" + digest({k: v for k, v in legacy.items() if k != "created"})[:24]
    for folder in (m / "integrations/enterprise/outbox", r / "integrations/marketing/inbox"):
        (folder / (pid + ".json")).write_text(json.dumps(legacy, ensure_ascii=False))
    assert "больше, чем оплат" in e("import", "marketing", "--review")[0]
    e("evidence", pid, "KPRD-01", "supports", fail=True)
    # AC-1: validate keeps its old form, without the new lines.
    valid = e("validate")[0]
    assert "Последнее решение владельца" not in valid and "Следующий шаг" not in valid

    # AC-8: damaged data stops status before any output: error, nonzero code, no stdout.
    def broken_status(name, folder, pattern, text):
        copy = base / ("broken-" + name)
        shutil.copytree(r, copy)
        for path in (copy / folder).glob(pattern):
            path.write_text(text)
        res = subprocess.run([str(copy / "ekit"), "status"], cwd=copy,
                             text=True, capture_output=True)
        assert res.returncode != 0 and res.stdout == "" and "Ошибка" in res.stderr, \
            (name, res.stdout, res.stderr)

    broken_status("packet", "integrations/marketing/inbox", "P-*.json", "{ не JSON")
    broken_status("journal", "changes/journal", "S-*.json", "{}")
print("OK: bike service, 12 joint-check findings")
