"""Проверки формата, миграции, трассировки, команд и совместимости EDGY 0.3."""
from copy import deepcopy
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from enterprise import (SCHEMA, compare, findings, index, migrate, project, read_json,
                        read_snapshot, report, trace, validate)
from model import ROOT, TYPES, TRIPLES, load

DEMO = ROOT / "examples/enterprise.json"


def cli(*args, fail=False, tool="enterprise.py"):
    result = subprocess.run([sys.executable, "-B", ROOT/"scripts"/tool, *args],
                            cwd=ROOT, capture_output=True, text=True)
    assert result.returncode == (1 if fail else 0), (args, result.stderr)
    assert "Traceback" not in result.stderr, result.stderr
    return result.stderr if fail else result.stdout


def rejects(fn, word):
    try:
        fn()
    except ValueError as ex:
        assert word in str(ex), str(ex)
    else:
        raise AssertionError(word)


def check():
    demo = read_snapshot(DEMO)
    assert set(SCHEMA["$defs"]["elements"]["properties"]["type"]["enum"]) == TYPES
    assert len(TYPES) == 16 and len(TRIPLES) == 24
    read_snapshot(ROOT/"templates/enterprise.json")
    assert len(index(demo)[0]) == 30
    assert list(findings(demo)) == [("HYP-01", "противоречивые свидетельства")]
    assert "EV-02 → HYP-01 → DEC-01" in trace(demo, "EV-02", 2)
    assert "DEC-01" not in trace(demo, "EV-02", 1)
    assert "REL-07 → HYP-01 → DEC-01" in trace(demo, "REL-07", 2)
    assert "DEC-01" in report(demo) and "Противоречит" in report(demo)
    assert len(project(demo, "VIEW-01")["relations"]) == 4
    assert load(DEMO)[0] == project(demo)
    assert len(demo["enterprise"]["relations"]) == 5
    changes = deepcopy(demo)
    changes["knowledge"]["claims"][-1]["confidence"] = "medium"
    changes["decisions"]["decisions"][0]["rationale"] = "Иное основание"
    assert compare(demo, validate(changes)) == "~ DEC-01: rationale\n~ HYP-01: confidence"
    cases = [
        ("enterprise.elements.0.id", "SRC-01", "Повтор ID"),
        ("enterprise.elements.0.claim", "KCAP-01", "чужое"),
        ("enterprise.elements.0.type", "customer", "недопустимо"),
        ("enterprise.elements.0.name", "  ", "пустая"),
        ("enterprise.elements.4.metrics.0.value", True, "number"),
        ("enterprise.relations.0.target", "TSK-99", "концы"),
        ("enterprise.relations.0.verb", "realises", "опорная"),
        ("enterprise.views.0.elements", ["PRD-02"], "концов"),
        ("knowledge.claims.0.subject", "DEC-01", "утверждение"),
        ("knowledge.claims.0.kind", "observed", "свидетельство"),
        ("knowledge.claims.0.confidence", "high", "степень"),
        ("knowledge.sources.0.date", "2026-02-30", "дата"),
        ("knowledge.evidence.0.source", "HYP-01", "ссылка"),
        ("knowledge.evidence.0.claim", "KTSK-01", "чужие"),
        ("decisions.questions.0.subjects", ["Q-01"], "ссылка"),
        ("decisions.options.0.claims", ["DEC-01"], "ссылка"),
        ("decisions.experiments.0.status", "completed", "итог"),
        ("decisions.decisions.0.status", "accepted", "подтверждение"),
        ("decisions.decisions.0.option", "OPT-88", "ссылка"),
        ("other", 1, "неизвестное поле")]
    for path, val, error in cases:
        altered = deepcopy(demo)
        obj = altered
        *prefix, key = path.split(".")
        for part in prefix:
            obj = obj[int(part) if part.isdigit() else part]
        obj[key] = val
        rejects(lambda: validate(altered), error)
    edited = deepcopy(demo)
    q = edited["decisions"]["questions"]
    q.append(dict(q[0], id="Q-02"))
    dec = edited["decisions"]["decisions"][0]
    dec["question"] = "Q-02"
    rejects(lambda: validate(edited), "другого вопроса")
    dec.update(question="Q-01", status="accepted",
               confirmation=dict(owner="Учебная роль", date="2026-12-29", record="Фиктивный тест"))
    validate(edited)
    edited["decisions"]["decisions"].append(dict(dec, id="DEC-02"))
    rejects(lambda: validate(edited), "два принятых")
    with TemporaryDirectory() as work:
        t = Path(work)
        for name in ("current", "target", "startup-target"):
            original = ROOT/"examples"/(name+".json")
            unchanged = original.read_bytes()
            dest = t/original.name
            cli("migrate", original, dest)
            before = dest.read_bytes()
            assert project(read_snapshot(dest)) == read_json(original)
            assert "Изменений нет" in cli("diff", original, dest)
            cli("migrate", original, dest, fail=True)
            assert dest.read_bytes() == before and original.read_bytes() == unchanged
        legacy = read_json(ROOT/"examples/current.json")
        legacy["note"] = "тест"
        legacy["elements"][0]["custom"] = False
        new = migrate(legacy)
        assert new["legacy"]["note"] == "тест" and not new["enterprise"]["elements"][0]["legacy"]["custom"]
        assert "+ PRD-02" in cli(t/"current.json", "--compare", t/"target.json", tool="model.py")
        assert "DEC-01" in cli("report", DEMO)
        explanation = cli("why", DEMO, "DEC-01")
        assert all(key in explanation for key in ("Q-01", "OPT-01", "OPT-02", "HYP-01", "EV-01", "EV-02", "EXP-01", "SRC-01"))
        cli("why", DEMO, "EV-01", fail=True)
        assert "EXP-01" in cli("trace", DEMO, "SRC-01")
        assert "HYP-01" in cli("validate", DEMO)
        cli("trace", DEMO, "BAD-99", fail=True)
        bad = t/"bad.json"
        bad.write_text('{"profile":"x","profile":"y"}', encoding="utf-8")
        assert "Повтор ключа" in cli("validate", bad, fail=True)
        txt = t/"view.txt"
        cli("export", DEMO, txt, fail=True)
        assert not txt.exists()
        cli("export", DEMO, txt, "--view", "VIEW-01")
        draw = t/"view.drawio"
        scripts = ROOT/"vendor/edgy-diagram/scripts"
        cli(txt, "--output", draw, tool=scripts/"edgy_generator.py")
        cli("--warnings-as-errors", draw, tool=scripts/"edgy_lint.py")
    print(f"OK 0.3: 3 миграции, 3 слоя, трассировка, сравнение, отчёт, карта и {len(cases)+2} отказа по правилам модели.")


if __name__ == "__main__":
    check()
