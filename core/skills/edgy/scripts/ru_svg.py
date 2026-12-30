"""Локализация служебных подписей одноэкранного SVG профиля edgy-ru."""
import sys
from pathlib import Path
import xml.etree.ElementTree as ET

ET.register_namespace("", "http://www.w3.org/2000/svg")
labels = dict(Identity="Идентичность", Architecture="Архитектура", Experience="Опыт",
              Brand="Бренд", Product="Продукт", Organisation="Организация",
              Link="Связь", Flow="Поток", Tree="Состав", Influence="Влияние")
labels["EDGY 23 — Legend"] = "EDGY 23 · Легенда"
verbs = {}
for line in (Path(__file__).resolve().parents[1]/"references/language.md").read_text(encoding="utf-8").splitlines():
    cols = [s.strip() for s in line.split("|")]
    if len(cols) == 6 and cols[1].isascii() and cols[1].isalpha():
        verbs[cols[2]] = cols[3]

if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit("ru_svg.py input.svg output.ru.svg")
    tree = ET.parse(sys.argv[1])
    for el in tree.iterfind(".//{*}text"):
        old = el.text or ""
        if el.get("text-anchor") == "start" and old in labels:
            el.text = labels[old]
            if old == "Identity" and float(el.get("font-size", "12")) < 10:
                el.set("font-size", "7.5")
    for edge in tree.iterfind(".//{*}g"):
        key = edge.get("data-verb")
        if key not in verbs:
            continue
        for el in edge.iterfind(".//{*}text"):
            if el.text == key:
                el.text = {"serves": "решает"}.get(key, verbs[key])
                el.set("font-size", "10")
                el.set("stroke", "white")
                el.set("stroke-width", "3")
                el.set("paint-order", "stroke")
    with open(sys.argv[2], "xb") as f:
        tree.write(f, encoding="utf-8", xml_declaration=True)
