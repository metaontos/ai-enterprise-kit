"""Проверка автономного комплекта, без сетевых запросов."""
import json
import re
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from model import ROOT, TRIPLES, load
from ru_svg import verbs
from check_founder import check
from check_enterprise import check as check_enterprise
from check_views import check as check_views


def run(script, *args):
    return subprocess.check_output([sys.executable, "-B", ROOT/script, *args], cwd=ROOT, text=True)


assert len(TRIPLES) == 24 and set(verbs) == {v for _, v, _ in TRIPLES}
for doc in ROOT.rglob("*.md"):
    if "vendor" not in doc.parts:
        for url in re.findall(r"\]\(([^)]+)\)", doc.read_text(encoding="utf-8")):
            assert url.startswith("https://") or (doc.parent/url.split("#")[0]).is_file(), url
check()
check_enterprise()
check_views()
assert "name: edgy\n" in (ROOT/"SKILL.md").read_text(encoding="utf-8")
diff = run("scripts/model.py", "examples/current.json", "--compare", "examples/target.json")
assert diff.splitlines()[1:] == ["+ PRD-02", "+ REL-05", "+ REL-06"]
d = "vendor/edgy-diagram/scripts/"
with TemporaryDirectory() as work:
    t = Path(work)
    for key, value in (("source", "XXX-99"), ("verb", "serves"), ("id", "PUR-01"), ("basis", "")):
        data, _ = load(ROOT/"examples/current.json")
        data["relations"][0][key] = value
        bad = t/"bad.json"
        bad.write_text(json.dumps(data), encoding="utf-8")
        try:
            load(bad)
        except ValueError:
            continue
        raise AssertionError(key)
    for name in ("current", "target", "c4"):
        txt = t/(name+".txt")
        if name == "c4":
            txt = ROOT/"examples/c4-fare-engine.txt"
        else:
            run("scripts/model.py", f"examples/{name}.json", "--txt", txt)
        out = t/(name+".drawio")
        run(d+"edgy_generator.py", txt, "--output", out)
        print(run(d+"edgy_lint.py", "--warnings-as-errors", out).strip())
        if name == "target":
            svg = t/"map.svg"
            run(d+"edgy_generator.py", txt, "--engine", "native", "--format", "svg", "--output", svg)
            run("scripts/ru_svg.py", svg, t/"ru.svg")
            content = (t/"ru.svg").read_text(encoding="utf-8")
            assert all(word in content for word in ("Идентичность", "требует", "решает", "Оценка срока по фото"))
print("OK: комплект, словарь, ссылки, сравнение, 4 отрицательных теста, карты EDGY и C4, русский SVG.")
