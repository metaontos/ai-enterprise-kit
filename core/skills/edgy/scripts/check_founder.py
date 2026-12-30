"""Самопроверка методики 0.2 и примеров."""
import json
import re
from capacity import calculate, report
from model import ROOT, load


def check():
    read = lambda path: (ROOT/path).read_text(encoding="utf-8")
    assert read("VERSION").strip() == "0.3.1"
    for stem in ("current", "target", "startup-target"):
        load(ROOT/f"examples/{stem}.json")
    for doc in (ROOT/"references").glob("*.md"):
        for path, anchor in re.findall(r"\]\(([^)#]+)#([^)]+)\)", read(doc)):
            if not path.startswith("https:"):
                assert "## " + anchor.upper() in read(doc.parent/path).splitlines()
    for code in ("s1","s2","s3","b1","b2","b3","b4"):
        assert f"#{code})" in read("references/founder.md")
    data = json.loads(read("examples/workshop.json"))
    rows = data["scenarios"]
    result = [calculate(r) for r in rows]
    assert [r["balance"] for r in result] == [70000,76200,79000,62500]
    assert [r["minimum"] for r in result] == [22,26,18,18]
    assert [r["free"] for r in result] == [0,2,8,20]
    assert [r["viable"] for r in result] == [False,True,True,False]
    base = rows[0]
    def trial(**change):
        return calculate({**base, **change})
    assert trial(price=1500)["minimum"] is None
    assert trial(price=1000)["balance"] == -30000
    assert trial(committed=130)["volume"] == 0
    assert trial(hours=0.3, committed=0, reserve=0, hours_per_order=0.1)["capacity"] == 3
    assert trial(demand=0)["balance"] == -20000
    assert trial(price=1500.1, fixed=0, owner_goal=0.3)["minimum"] == 3
    for bad in (dict(hours_per_order=0),dict(price=-1),dict(fixed=None),dict(hours=True),
                dict(demand=1.5),dict(variable=float("inf")),dict(reserve="10")):
        try:
            trial(**bad)
        except ValueError:
            continue
        raise AssertionError(bad)
    assert "79000.00" in report(data)
    print("OK: маршруты S1–S3 и B1–B4, модель стартапа, 4 сценария, граничные случаи, 7 ошибочных входов.")


if __name__ == "__main__":
    check()
