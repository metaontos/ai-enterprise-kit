"""Компилятор локального EDGY Explorer. Не изменяет модель или исходный генератор."""
import argparse
import base64
import hashlib
import html
import json
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
import xml.etree.ElementTree as ET

from enterprise import read_snapshot, read_json, index, shape, project, findings
from model import ROOT, export, need
from ru_svg import verbs

UI = ROOT / "visualization"
NATIVE = ROOT / "vendor/edgy-diagram/scripts"
SPEC = read_json(ROOT/"schemas/view.schema.json")


def contrast(colors):
    def lum(s):
        need(re.fullmatch("#[0-9a-fA-F]{6}", s), "Неверный цвет: " + s)
        parts = [int(s[i:i+2], 16)/255 for i in (1,3,5)]
        return sum(k*(v/12.92 if v <= .04045 else ((v+.055)/1.055)**2.4)
                   for k,v in zip((.2126,.7152,.0722),parts))
    for key in ("ink","accent","muted","soft"):
        for paper in (colors["paper"],"#ffffff"):
            need((lum(paper)+.05)/(lum(colors[key])+.05) >= 4.5, "Низкий контраст: "+key)


def build(data, spec):
    shape(spec, SPEC)
    rows, kinds = index(data)
    view = spec.get("view")
    if view:
        need(kinds.get(view) == "views", "Нет представления " + view)
    focus = spec.get("focus")
    if focus:
        need(focus in rows, "Нет объекта " + focus)
    layer = project(data, view)
    ids = [e["id"] for key in ("elements","relations") for e in layer[key]]
    need(len(layer["elements"]) <= 9 and len(layer["relations"]) <= 12,
         "Бюджет карты: до 9 элементов и 12 связей. Разделите модель на виды, укажите view.")
    if spec["start"] == "map" and focus:
        need(focus in ids, "Фокус карты за пределами представления")
    if spec["start"] == "decision":
        need(data["decisions"]["questions"], "Не задан управленческий вопрос")
    triples = set()
    for edge in layer["relations"]:
        need(edge["kind"] == "core", edge["id"] + ": для карты выберите отдельный вид только с core. Полная модель останется в обзоре.")
        key = edge["source"],edge["target"],edge["verb"]
        need(key not in triples, "У карты неоднозначные связи: " + edge["id"])
        triples.add(key)
    included = set(ids)
    omitted = [x for x in rows if kinds[x] in ("elements","relations") and x not in included]
    current = rows[view] if view else {}
    return dict(spec=spec, ids=ids, omitted=omitted, title=spec.get("title",data["scope"]),
                name=current.get("name","Все элементы"), state=data["state"],
                question=spec.get("question",current.get("question","Как устроено предприятие?")),
                records={k:{a:v for a,v in r.items() if a!="legacy"} for k,r in rows.items()},
                kinds=kinds, flags=list(findings(data)), verbs=verbs), layer


def run(script,*args):
    result = subprocess.run([sys.executable,"-B",script,*args],capture_output=True,text=True)
    need(result.returncode == 0, (result.stderr + result.stdout).strip() or "Ошибка генерации")
    return result.stdout + result.stderr


def native(layer, directory, strict):
    txt = directory/"map.txt"
    svg = directory/"map.svg"
    ru = directory/"map.ru.svg"
    drawio = directory/"map.drawio"
    export(layer,txt)
    run(NATIVE/"edgy_generator.py",txt,"--engine","native","--format","svg","--output",svg)
    qa = run(NATIVE/"edgy_lint.py",drawio,*(["--warnings-as-errors"] if strict else []))
    run(ROOT/"scripts/ru_svg.py",svg,ru)
    root = ET.parse(ru).getroot()
    target = {(r["source"],r["target"],r["verb"]):r["id"] for r in layer["relations"]}
    expected = {e["id"]:e["type"] for e in layer["elements"]}
    seen = set()
    allowed = {"svg","g","title","desc","defs","marker","path","line","rect","circle","ellipse",
               "polygon","polyline","text","tspan","clipPath","pattern"}
    for node in root.iter():
        need(node.tag.split("}")[-1] in allowed, "Неподдерживаемый элемент SVG: "+node.tag)
        for name,val in node.attrib.items():
            need(not name.lower().startswith("on") and "href" not in name.lower() and
                 ("url(" not in val.lower() or re.fullmatch(r"url\(#[\w-]+\)",val)), "Внешнее содержимое SVG")
        if node.get("class") == "el":
            uid = node.get("data-id")
            need(uid in expected and uid not in seen and node.get("data-type")==expected[uid],"Потерян тип или ID элемента")
            seen.add(uid)
        if node.get("class") == "edge":
            key = tuple(node.get("data-"+k) for k in ("src","tgt","verb"))
            need(key in target, "Изменилась семантика связи: "+str(key))
            node.set("data-id",target.pop(key))
    need(not target and seen == set(expected), "Состав SVG не совпал с составом вида")
    return ET.tostring(root,encoding="unicode"),drawio.read_text(encoding="utf-8"),qa


def compile_html(data,spec,strict=False):
    payload, layer = build(data,spec)
    tokens = read_json(UI/"tokens.json")
    contrast(tokens)
    with TemporaryDirectory() as t:
        svg,xml,qa = native(layer,Path(t),strict)
    payload.update(svg=svg,drawio=xml)
    css = ":root{"+"".join(f"--{k}:{v};" for k,v in tokens.items())+"}\n"+(UI/"viewer.css").read_text(encoding="utf-8")
    js = (UI/"viewer.js").read_text(encoding="utf-8").replace("\r\n","\n")
    digest = base64.b64encode(hashlib.sha256(js.encode()).digest()).decode()
    raw = json.dumps(payload, ensure_ascii=False, allow_nan=False, separators=(",",":")).replace("<",r"\u003c")
    licenses = "\n\n".join((ROOT/x).read_text(encoding="utf-8") for x in ("NOTICE","LICENSE","vendor/diagram-design/LICENSE"))
    values = dict(TITLE=html.escape(payload["title"]),CSS=css,JS=js,DATA=raw,HASH=digest,LICENSE=html.escape(licenses))
    page = re.sub(r"@@([A-Z]+)@@",lambda m:values[m[1]],(UI/"viewer.html").read_text(encoding="utf-8"))
    return page, qa


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model",type=Path)
    parser.add_argument("--spec",type=Path)
    parser.add_argument("--strict",action="store_true",help="Считать предупреждения ошибками")
    parser.add_argument("--out",required=True,type=Path)
    args=parser.parse_args()
    data=read_snapshot(args.model)
    spec=read_json(args.spec) if args.spec else dict(profile="edgy-view/1",audience="founder",start="map")
    page,qa=compile_html(data,spec,args.strict)
    with args.out.open("x",encoding="utf-8",newline="\n") as dest:
        dest.write(page)
    print(qa.strip())
    print("Создано:",args.out,"· содержит все три слоя, включая записи вне карты. Не публикуйте без проверки.")


if __name__=="__main__":
    try:
        main()
    except (ValueError,OSError,ET.ParseError,RecursionError) as exc:
        sys.exit("Ошибка: "+str(exc))
