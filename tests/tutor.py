"""Exercise tutor installation without using a real instance."""
import json
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

kit = Path(__file__).resolve().parents[1]
os.environ["EKIT_HOME"] = str(kit)


def run(*args, fail=False):
    p = subprocess.run(args, cwd=root, text=True, capture_output=True)
    assert (p.returncode != 0) == fail, (args, p.stdout, p.stderr)
    return p.stdout


with TemporaryDirectory() as tmp:
    root = Path(tmp).resolve()
    run(kit / "ekit", "init", "demo", "--id", "demo", "--name", "Демо")
    root = root / "demo"
    assert (root / ".trae/agents/tutor.md").exists()
    baseline = run("./ekit", "status")
    profile = root / "private/learning/profile.json"
    assert "on-demand" in run("./ekit", "tutor") and not profile.exists()
    for mode in ("embedded", "guided", "off", "on-demand"):
        run("./ekit", "tutor", "--mode", mode)
        data = json.loads(profile.read_text())
        assert data["mode"] == mode and set(data["tracks"].values()) == {"unassessed"}
    run("git", "check-ignore", "-q", profile)
    run("./ekit", "tutor", "--mode", "bad", fail=True)
    for runtime, folder in zip(("trae", "generic", "claude", "opencode"),
                               (".trae", ".agents", ".claude", ".opencode")):
        for _ in range(2):
            run("./ekit", "sync", runtime)
        dest = root / folder
        if runtime == "trae":
            run("./ekit", "tutor", "--check-trae")
            for name in ("tutor", "architect", "analyst"):
                header = (dest / f"agents/{name}.md").read_text().split("---")[1]
                assert f"name: {name}\n" in header and 'tools: "Read,Skill"' in header
            role = dest / "agents/tutor.md"
            role.write_bytes((kit / "core/agents/tutor.md").read_bytes())
            run("./ekit", "tutor", "--check-trae", fail=True)
            run("./ekit", "sync", "trae")
            run("./ekit", "tutor", "--check-trae")
            role.write_text("local")
            run("./ekit", "sync", "trae", fail=True)
            assert role.read_text() == "local"
        else:
            assert (dest / "agents/tutor.md").read_bytes() == (kit / "core/agents/tutor.md").read_bytes()
        assert (dest / "skills/edgy/SKILL.md").exists()
        skill = dest / "skills/enterprise-tutor"
        plan = (skill / "references/ed.md").read_text()
        cards = skill / "references/ed"
        assert len(list(cards.glob("ED-*.md"))) == 15
        for number in range(1, 16):
            code = f"ED-{number:02d}"
            assert f"(ed/{code}.md)" in plan
            lesson = (cards / f"{code}.md").read_text()
            assert lesson.startswith(f"# {code} · ")
            assert all(s in lesson for s in ("Начало", "Понятие", "Практика", "Критерий:", "Вопрос на перенос:"))
        if runtime == "generic":
            card = skill / "references/ed.md"
            card.write_text("my course")
            run("./ekit", "sync", runtime, fail=True)
            assert card.read_text() == "my course"
        for ref in ("ed", "ea", "pm", "assessment"):
            assert (skill / f"references/{ref}.md").is_file()
            assert f"references/{ref}.md" in (skill / "SKILL.md").read_text()
    local = skill / "SKILL.md"
    local.write_text("local")
    (dest / "agents/tutor.md").unlink()
    run("./ekit", "sync", "opencode", fail=True)
    assert local.read_text() == "local" and not (dest / "agents/tutor.md").exists()
    assert run("./ekit", "status") == baseline
    profile.unlink()
    profile.symlink_to(root / "ekit.yaml")
    run("./ekit", "tutor", "--mode", "guided", fail=True)
print("Tutor OK")
