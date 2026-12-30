"""Isolated CLI acceptance test. No live business data."""
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import subprocess
import sys
import os

kit = Path(__file__).resolve().parents[1]
os.environ["EKIT_HOME"] = str(kit)
cli = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else kit.parent / "ai-marketing-kit/mkit"


def run(root, *args, fail=False):
    res = subprocess.run(args, cwd=root, text=True, capture_output=True)
    assert (res.returncode != 0) == fail, (args, res.stdout, res.stderr)
    return res.stdout.strip()


def load(p):
    return json.loads(p.read_text())


def write(p, obj):
    p.write_text(json.dumps(obj, ensure_ascii=False))
    return p


with TemporaryDirectory() as work:
    base = Path(work)
    r, m = base / "demo-enterprise", base / "demo-marketing"
    run(base, kit / "ekit", "init", r, "--name", "Учебная мастерская", "--id", "demo", "--state", "target")
    def e(*args, **kw):
        return run(r, "./ekit", *args, **kw)
    def mk(*args, **kw):
        return run(m, "./mkit", *args, **kw)
    def approve(cid, **kw):
        return e("approve", cid, "--owner", "TEST", "--reason", "TEST", **kw)
    for folder, authority in [(m, "enterprise"), (base / "solo", "standalone")]:
        run(base, "git", "init", "-q", folder)
        run(base, cli, "init", folder, "--authority", authority, "--niche", "wellness")
    solo = base / "solo"
    run(solo, cli, "new-product", "free")
    run(solo, cli, "context")
    assert "BUSINESS.md" in (solo / ".agents/kit-context.md").read_text()
    run(solo, cli, "import", "enterprise", "--review", fail=True)
    run(m, cli, "context", fail=True)
    # AC-4, AC-9: before any decision, and without a connected Marketing Kit,
    # status still answers and changes no file content.
    before = {p: p.read_bytes() for p in r.rglob("*") if p.is_file()}
    empty = e("status")
    assert "Последнее решение владельца: нет" in empty
    assert "Следующий шаг: ./ekit propose <файл-кандидата>" in empty
    assert before == {p: p.read_bytes() for p in r.rglob("*") if p.is_file()}
    e("connect", m, "--mkit", cli)
    mk("context")
    mk("sync", "trae")
    assert "enterprise-context" in (m / "AGENTS.md").read_text()
    assert "BUSINESS.md" not in (m / ".trae/agents/cmo.md").read_text()
    assert "Ожидается" in (m / ".agents/kit-context.md").read_text()
    mk("new-product", "photo", fail=True)
    assert mk("version")
    assert "пустой" in e("validate")
    e("sync", "generic")
    data = load(kit / "core/skills/edgy/examples/enterprise.json")
    data["asOf"] = "2026-12-14"
    f = kit / "contracts"
    product, company = [load(f / (x+"-context.json")) for x in ("product", "business")]
    prd = next(x for x in data["enterprise"]["elements"] if x["id"] == "PRD-02")
    pur = dict(id="PUR-01", type="purpose", name="Ремонт", claim="KPUR-01")
    data["enterprise"]["elements"].append(pur)
    data["knowledge"]["claims"].append(dict(id="KPUR-01", subject="PUR-01",
        statement="Ремонт", confidence="unrated", basis="TEST", kind="reported"))
    for row, b in [(prd, product), (pur, company)]:
        row["properties"] = {k:v for k,v in b.items()
                             if k not in ("contract","revision","product_id")}
    prd["properties"]["internal"] = "NEVER_EXPORT"
    candidate = write(base / "test.json", data)
    cid = e("propose", candidate)
    stale = e("propose", candidate)
    assert "PRD-02" in e("review", cid)
    approve(cid)
    approve(stale, fail=True)
    e("reject", stale, "--owner", "TEST", "--reason", "duplicate")
    # AC-3: the newest decision is the rejection, and it keeps its own C-ID.
    assert "Последнее решение владельца: отклонено " + stale in e("status")
    e("validate")
    e("snapshot")
    e("explore", "--spec", kit / "core/skills/edgy/examples/workshop.view.json")
    assert next((r / "output").glob("*.html")).stat().st_size > 1000
    e("retire", "PRD-02", fail=True)
    for kind in ("business", "product"):
        source = f / (kind + "-context.json")
        assert "NEVER_EXPORT" not in e("export", "marketing", source, "--dry-run")
        pid = e("export", "marketing", source)
        flags = ["--business"] if kind == "business" else ["--product", "PRD-02"]
        assert pid == e("export", "marketing", *flags)
        assert pid == e("export", "marketing", source)
        assert pid in mk("import", "enterprise", "--review")
        if kind == "business":
            packet = load(m / "integrations/enterprise/inbox" / (pid + ".json"))
            write(m / "enterprise-context/business.json", packet)
            mk("context", fail=True)
        mk("import", "enterprise", "--accept", pid, "TEST")
        assert "Уже" in mk("import", "enterprise", "--accept", pid, "TEST")
    assert "photo" in (m / ".agents/kit-context.md").read_text()
    mk("new-product", "photo")
    mk("new-product", "rogue", fail=True)
    (m / "business/BUSINESS.md").write_text("UNAPPROVED")
    (m / "products/photo/PRODUCT.md").write_text("UNAPPROVED")
    run(m, cli, "context")
    assert "UNAPPROVED" not in (m / ".agents/kit-context.md").read_text()
    (m / "products/photo/offer.md").write_text("context_package: " + pid + "\nFIRST_OFFER")
    mk("context")
    assert "FIRST_OFFER" in (m / ".agents/kit-context.md").read_text()
    ev = f / "marketing-evidence.json"
    movement = dict(load(ev), contract="audience-evidence/1", channel="telegram",
                    metrics=dict(opening=100, closing=98, joined=3, left=5))
    mk("export", "evidence", write(base / "invalid.json", dict(movement,
       metrics=dict(opening=100, closing=105, joined=3, left=5))), fail=True)
    audience = mk("export", "evidence", write(base / "flow.json", movement))
    assert "изменение -2" in e("import", "marketing", "--review")
    e("evidence", audience, "KPRD-02", "supports", fail=True)
    mk("export", "evidence", write(base / "bad.json", dict(load(ev), email="test")), fail=True)
    mk("export", "evidence", write(base / "bad.json", dict(load(ev), revision=2)), fail=True)
    e("export", "marketing", write(base / "bad.json", dict(product, price=99)), fail=True)
    eid = mk("export", "evidence", ev)
    proposal = mk("export", "proposal", f / "change-proposal.json")
    report = e("import", "marketing", "--review")
    assert eid in report and proposal in report and "Новых пакетов нет" in e("import", "marketing", "--review")
    approve(e("evidence", eid, "KPRD-02", "supports"))
    e("evidence", eid, "KPRD-02", "supports", fail=True)
    snap = load(Path(e("snapshot")))
    assert snap["asOf"] == data["asOf"]
    assert len(snap["knowledge"]["evidence"]) == 3
    assert "S-000001" in e("history", "PRD-02")
    small = dict(load(ev), metrics=dict(clicks=20, leads=4))
    low = mk("export", "evidence", write(base / "low.json", small))
    assert "недостаточно" in e("import", "marketing", "--review")
    e("evidence", low, "KPRD-02", "supports", fail=True)
    next(x for x in snap["enterprise"]["elements"] if x["id"] == "PRD-02")["properties"]["price"] = 700
    approve(e("propose", write(candidate, snap)))
    conflict = dict(load(f / "change-proposal.json"), reason="stale")
    mk("export", "proposal", write(base / "conflict.json", conflict))
    assert "conflict" in e("import", "marketing", "--review")
    e("export", "marketing", f / "product-context.json", fail=True)
    new_id = e("export", "marketing", "--product", "PRD-02")
    mk("import", "enterprise", "--accept", new_id, "TEST")
    assert load(m / "enterprise-context/PRD-02.json")["body"]["price"] == 700
    assert "FIRST_OFFER" not in (m / ".agents/kit-context.md").read_text()
    approve(e("retire", "PUR-01"))
    assert "retired" in e("history", "PUR-01")
    e("validate")
    revision = next((r / "enterprise/elements/PRD-02").glob("*.json"))
    write(revision, dict(load(revision), name="corrupted"))
    e("validate", fail=True)
    print("OK: lifecycle, Explorer, 4 contracts, approvals, idempotency, stale data, redaction")
