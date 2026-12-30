"""Проверка офлайн-сборки и спецификации представлений."""
import base64
import hashlib
import json
import re
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from xml.etree import ElementTree as ET

from view_builder import ROOT, build, compile_html, contrast, read_json, read_snapshot, UI
from check_enterprise import rejects, cli


def check():
    demo = ROOT/"examples/enterprise.json"
    profile = ROOT/"examples/workshop.view.json"
    data = read_snapshot(demo)
    spec = read_json(profile)
    payload, layer = build(data, spec)
    assert set(payload["omitted"]) == {"OUT-01", "REL-09"}
    assert len(payload["records"]) == 30
    assert len(layer["relations"]) == 4
    bad = [({"view":"VIEW-80"},"Нет представления"),({"focus":"DEC-01"},"Фокус"),
           ({"profile":"v0"},"профиль"),({"start":"web"},"недопустимо"),
           ({"extra":"x"},"неизвестное"),({"focus":"AST-99"},"Нет объекта")]
    for changes, word in bad:
        rejects(lambda: build(data,{**spec,**changes}),word)
    rejects(lambda: build(data, {k:v for k,v in spec.items() if k!="view"}),"REL-09")
    large=deepcopy(data)
    for n in range(6):
        uid = f"TSK-{20+n}"
        large["enterprise"]["elements"].append(dict(id=uid,type="task",name=uid,claim="K"+uid))
        large["knowledge"]["claims"].append(dict(id="K"+uid,subject=uid,kind="unknown",
            basis="Тест",statement="Тест",confidence="unrated"))
        large["enterprise"]["views"][0]["elements"].append(uid)
    rejects(lambda: build(large,spec),"Бюджет")
    rejects(lambda: contrast(dict(read_json(UI/"tokens.json"),accent="#ffffff")),"контраст")
    special=deepcopy(data)
    special["knowledge"]["sources"][0]["title"]="</script> @@TITLE@@ <пример>"
    page, qa = compile_html(special,spec,True)
    assert "0 warning" in qa and "</script> @@TITLE@@" not in page
    js=re.search(r"<script>(.*?)</script>",page,re.S)[1]
    assert "sha256-"+base64.b64encode(hashlib.sha256(js.encode()).digest()).decode() in page
    assert "connect-src 'none'" in page and "Cathryn Lavery" in page
    raw=re.search(r'<script id="data" type="application/json">(.*?)</script>',page,re.S)[1]
    packed=json.loads(raw)
    assert packed["records"]["SRC-01"]["title"]==special["knowledge"]["sources"][0]["title"]
    svg=ET.fromstring(packed["svg"])
    actual={x.get("data-id") for x in svg.iter() if x.get("data-id")}
    assert actual==set(payload["ids"])
    assert ET.fromstring(packed["drawio"]).tag=="mxfile"
    with TemporaryDirectory() as t:
        dest=Path(t)/"demo.html"
        cli(demo,"--spec",profile,"--strict","--out",dest,tool="view_builder.py")
        previous=dest.read_bytes()
        cli(demo,"--spec",profile,"--out",dest,tool="view_builder.py",fail=True)
        assert previous==dest.read_bytes()
        cli(ROOT/"templates/enterprise.json","--out",Path(t)/"mini.html",tool="view_builder.py")
        cli(ROOT/"examples/target.json","--out",Path(t)/"legacy.html",tool="view_builder.py")
    print("OK Views: профиль, границы карты, контраст, 8 ID SVG, XML, CSP, экранирование, модели 0.2/0.3.")


if __name__=="__main__":
    check()
