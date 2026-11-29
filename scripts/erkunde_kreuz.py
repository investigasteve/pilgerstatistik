#!/usr/bin/env python3
"""Erkundung: Lassen sich Camino x Startort und Tageswerte aus dem öffentlichen Power-BI-Bericht abfragen?
Spielt die vom Bericht selbst gesendete Abfrage (Startorte) mit geänderten Feldern/Filtern erneut ab.
Ergebnis: data/erkundung/kreuz-test.json"""
import copy, gzip, json, pathlib, sys, urllib.request, uuid, datetime
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from collect_powerbi import dekodiere

ROOT = pathlib.Path(__file__).resolve().parent.parent
ORD = ROOT / "data" / "powerbi"
tage = sorted(p for p in ORD.iterdir() if p.is_dir())
vorlage = None
for t in reversed(tage):
    f = t / "anfragen.json.gz"
    if not f.exists():
        continue
    for r in json.load(gzip.open(f, "rt", encoding="utf-8")):
        b = json.loads(r["body"])
        for q in b.get("queries", []):
            for c in q["Query"]["Commands"]:
                sq = c.get("SemanticQueryDataShapeCommand")
                if not sq:
                    continue
                namen = [s.get("Name") for s in sq["Query"]["Select"]]
                if namen == ["Medidas.Total Peregrinos", "procedencia_ext.procedencia"]:
                    vorlage = (r, b)
                    break
            if vorlage: break
        if vorlage: break
    if vorlage: break
if not vorlage:
    print("keine Vorlage gefunden"); sys.exit(1)
req, body0 = vorlage


def quelle(sq, name, entity):
    if not any(x["Name"] == name for x in sq["Query"]["From"]):
        sq["Query"]["From"].append({"Name": name, "Entity": entity, "Type": 0})


def bedingung_ohne(sq, quellen):
    ws = []
    for w in sq["Query"]["Where"]:
        s = json.dumps(w)
        if any('"Source": "%s"' % q in s for q in quellen):
            continue
        ws.append(w)
    sq["Query"]["Where"] = ws


def spalte(src, prop):
    return {"Column": {"Expression": {"SourceRef": {"Source": src}}, "Property": prop}}


def variante(name, aendere):
    b = copy.deepcopy(body0)
    q = b["queries"][0]
    sq = q["Query"]["Commands"][0]["SemanticQueryDataShapeCommand"]
    aendere(sq)
    b["queries"] = [q]
    daten = json.dumps(b).encode("utf-8")
    h = {"Content-Type": "application/json;charset=UTF-8", "X-PowerBI-ResourceKey": req["header"]["x-powerbi-resourcekey"],
         "ActivityId": str(uuid.uuid4()), "RequestId": str(uuid.uuid4()),
         "Origin": "https://app.powerbi.com", "Referer": "https://app.powerbi.com/"}
    e = {"name": name}
    try:
        rq = urllib.request.Request(req["url"], data=daten, headers=h, method="POST")
        with urllib.request.urlopen(rq, timeout=90) as a:
            text = a.read().decode("utf-8")
        e["status"] = 200
        j = json.loads(text)
        tabs = dekodiere(j)
        e["fehler_im_ergebnis"] = [x for x in (j.get("results") or []) if "error" in json.dumps(x)[:400].lower()][:1]
        e["tabellen"] = [len(t) - 1 for t in tabs]
        e["kopf"] = tabs[0][0] if tabs else None
        e["anfang"] = tabs[0][1:8] if tabs else None
        e["ende"] = tabs[0][-4:] if tabs else None
    except Exception as ex:
        e["fehler"] = repr(ex)[:600]
        try:
            e["antwort"] = ex.read().decode("utf-8")[:800]
        except Exception:
            pass
    return e


def mit_camino(sq):
    quelle(sq, "c", "camino_nom_mod")
    sq["Query"]["Where"].append({"Condition": {"In": {"Expressions": [spalte("c", "camino")], "Values": [[{"Literal": {"Value": "'Camino Francés'"}}]]}}})


def kreuz_flach(sq):
    quelle(sq, "c", "camino_nom_mod")
    sq["Query"]["Select"].append({"Column": spalte("c", "camino")["Column"], "Name": "camino_nom_mod.camino"})
    sq["Binding"]["Primary"]["Groupings"][0]["Projections"] = [0, 1, 2]
    sq["Binding"]["DataReduction"]["Primary"]["Window"]["Count"] = 30000


def tage_gesamt(sq):
    bedingung_ohne(sq, ["p1"])
    sq["Query"]["Select"][1] = {"Column": spalte("d", "Date")["Column"], "Name": "date.Date"}
    sq["Binding"]["DataReduction"]["Primary"]["Window"]["Count"] = 5000


def tage_camino(sq):
    tage_gesamt(sq)
    quelle(sq, "c", "camino_nom_mod")
    sq["Query"]["Select"].append({"Column": spalte("c", "camino")["Column"], "Name": "camino_nom_mod.camino"})
    sq["Binding"]["Primary"]["Groupings"][0]["Projections"] = [0, 1, 2]
    sq["Binding"]["DataReduction"]["Primary"]["Window"]["Count"] = 30000


def tage_startort_sarria(sq):
    sq["Query"]["Select"].append({"Column": spalte("d", "Date")["Column"], "Name": "date.Date"})
    sq["Query"]["Where"].append({"Condition": {"In": {"Expressions": [spalte("p1", "procedencia")], "Values": [[{"Literal": {"Value": "'Sarria'"}}]]}}})
    sq["Binding"]["Primary"]["Groupings"][0]["Projections"] = [0, 1, 2]
    sq["Binding"]["DataReduction"]["Primary"]["Window"]["Count"] = 5000


erg = {"datum": datetime.datetime.utcnow().isoformat() + "Z", "url": req["url"][:80], "versuche": []}
for n, f in (("A startorte_nur_frances", mit_camino), ("B startorte_x_camino_flach", kreuz_flach),
             ("C tage_gesamt", tage_gesamt), ("D tage_x_camino", tage_camino), ("E tage_x_startort_sarria", tage_startort_sarria)):
    erg["versuche"].append(variante(n, f))
out = ROOT / "data" / "erkundung"
out.mkdir(parents=True, exist_ok=True)
(out / "kreuz-test.json").write_text(json.dumps(erg, ensure_ascii=False, indent=1), encoding="utf-8")
print(json.dumps(erg, ensure_ascii=False)[:3000])
