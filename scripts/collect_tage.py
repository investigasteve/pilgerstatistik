#!/usr/bin/env python3
"""Nächtliche Zusatzabfrage: Tageswerte und Kreuztabellen direkt aus dem Power-BI-Modell der Oficina del Peregrino.

Spielt die vom Bericht selbst gesendete Abfrage (gesichert von collect_powerbi.py) mit anderen Feldern ab.
Ausgabe in data/tage/:
  tage_gesamt_<jahr>.csv        datum;pilger
  tage_camino_<jahr>.csv        datum;camino;pilger
  tage_<merkmal>_<jahr>.csv     datum;<merkmal>;pilger   (medio, edad, sexo, motivo, nacional)
  kreuz/<datum>.csv             Startort x Camino (Tagesstand, jede Nacht eine Datei)
  kreuz_camino_<merkmal>.csv    Camino x Merkmal (aktuelles Jahr, kumuliert)
  wochen_camino_<jahr>.csv      jahr;kw;camino;pilger   (aus den Tageswerten)
  monate_camino_<jahr>.csv      jahr;monat;camino;pilger
  archiv/<jahr>-<monat>-01/     Monatsarchiv der Tagesdateien (am 1. jedes Monats)
  log.json                      was geklappt hat
Fehler in einer Abfrage stoppen die übrigen nicht."""
import copy, csv, datetime, gzip, json, pathlib, shutil, sys, urllib.request, uuid
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from collect_powerbi import dekodiere

ROOT = pathlib.Path(__file__).resolve().parent.parent
ORD = ROOT / "data" / "powerbi"
OUT = ROOT / "data" / "tage"
HEUTE = datetime.date.today()
JAHR = HEUTE.year
VERGANGENE = list(range(2019, JAHR))

MERKMALE = {  # Name -> (Quelle-Alias, Entität, Spalte)
    "medio": ("me", "medio_ext", "medio"),
    "edad": ("ed", "entradas_2003-2022", "Rangos edad"),
    "sexo": ("se", "sexo_ext", "Genero"),
    "motivo": ("mo", "motivo_ext", "Motivo"),
    "nacional": ("pm", "pais_mapa", "nacional-extranjero"),
}
CAMINO = ("c", "camino_nom_mod", "camino")
STARTORT = ("p1", "procedencia_ext", "procedencia")
TAG = ("d", "date", "Date")


def finde_vorlage():
    for t in reversed(sorted(p for p in ORD.iterdir() if p.is_dir())):
        f = t / "anfragen.json.gz"
        if not f.exists():
            continue
        for r in json.load(gzip.open(f, "rt", encoding="utf-8")):
            b = json.loads(r["body"])
            for q in b.get("queries", []):
                for c in q["Query"]["Commands"]:
                    sq = c.get("SemanticQueryDataShapeCommand")
                    if sq and [s.get("Name") for s in sq["Query"]["Select"]] == ["Medidas.Total Peregrinos", "procedencia_ext.procedencia"]:
                        return r, b
    return None, None


REQ, BODY0 = finde_vorlage()


def spalte(src, prop):
    return {"Column": {"Expression": {"SourceRef": {"Source": src}}, "Property": prop}}


def abfrage(dims, jahr):
    """dims: Liste von (alias, entität, spalte). Gibt Zeilen [dim1, dim2, ..., wert] zurück."""
    b = copy.deepcopy(BODY0)
    q = b["queries"][0]
    sq = q["Query"]["Commands"][0]["SemanticQueryDataShapeCommand"]
    query = sq["Query"]
    # Nur die Jahresfilter behalten (Quellen l und d), Parameter- und Startort-Filter entfallen
    ws = []
    for w in query["Where"]:
        s = json.dumps(w)
        if '"Source": "l"' in s and "2026L" in s:
            w = json.loads(s.replace("2026L", f"{jahr}L"))
            ws.append(w)
        elif '"Source": "d"' in s:
            ws.append(w)
    query["Where"] = ws
    vorhanden = {x["Name"] for x in query["From"]}
    sel = [query["Select"][0]]
    for alias, ent, sp in dims:
        if alias not in vorhanden:
            query["From"].append({"Name": alias, "Entity": ent, "Type": 0})
            vorhanden.add(alias)
        sel.append({"Column": spalte(alias, sp)["Column"], "Name": f"{ent}.{sp}"})
    query["Select"] = sel
    sq["Binding"]["Primary"]["Groupings"][0]["Projections"] = list(range(len(sel)))
    sq["Binding"]["DataReduction"]["Primary"]["Window"]["Count"] = 30000
    b["queries"] = [q]
    h = {"Content-Type": "application/json;charset=UTF-8", "X-PowerBI-ResourceKey": REQ["header"]["x-powerbi-resourcekey"],
         "ActivityId": str(uuid.uuid4()), "RequestId": str(uuid.uuid4()),
         "Origin": "https://app.powerbi.com", "Referer": "https://app.powerbi.com/"}
    rq = urllib.request.Request(REQ["url"], data=json.dumps(b).encode("utf-8"), headers=h, method="POST")
    with urllib.request.urlopen(rq, timeout=120) as a:
        j = json.loads(a.read().decode("utf-8"))
    tabs = dekodiere(j)
    if not tabs:
        raise RuntimeError("leere Antwort: " + json.dumps(j)[:300])
    zeilen = []
    for z in tabs[0][1:]:
        wert = z[-1]
        if isinstance(wert, str):
            wert = int(wert.rstrip("L"))
        dim = []
        for v in z[:-1]:
            if isinstance(v, (int, float)) and v > 10**11:  # Millisekunden -> Datum
                v = datetime.datetime.fromtimestamp(v / 1000, datetime.timezone.utc).date().isoformat()
            dim.append(v)
        zeilen.append(dim + [wert])
    return zeilen


def schreibe(pfad, kopf, zeilen):
    pfad.parent.mkdir(parents=True, exist_ok=True)
    with open(pfad, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, delimiter=";", lineterminator="\n")
        w.writerow(kopf)
        w.writerows(zeilen)


def main():
    if not REQ:
        print("keine Vorlage gefunden"); sys.exit(0)
    OUT.mkdir(parents=True, exist_ok=True)
    log = {"stand": HEUTE.isoformat(), "ok": {}, "fehler": {}}

    def lauf(name, dims, jahr, kopf, pfad, sortiere=None):
        try:
            z = abfrage(dims, jahr)
            z.sort(key=sortiere or (lambda r: [str(x) for x in r[:-1]]))
            schreibe(pfad, kopf, z)
            log["ok"][name] = len(z)
            return z
        except Exception as e:
            log["fehler"][name] = repr(e)[:400]
            return None

    # Aktuelles Jahr: jede Nacht neu (das Modell kann Vergangenes nachkorrigieren)
    lauf(f"tage_gesamt_{JAHR}", [TAG], JAHR, ["datum", "pilger"], OUT / f"tage_gesamt_{JAHR}.csv")
    tc = lauf(f"tage_camino_{JAHR}", [TAG, CAMINO], JAHR, ["datum", "camino", "pilger"], OUT / f"tage_camino_{JAHR}.csv")
    for m, d in MERKMALE.items():
        lauf(f"tage_{m}_{JAHR}", [TAG, d], JAHR, ["datum", m, "pilger"], OUT / f"tage_{m}_{JAHR}.csv")
        lauf(f"kreuz_camino_{m}", [CAMINO, d], JAHR, ["camino", m, "pilger"], OUT / f"kreuz_camino_{m}.csv")
    lauf("kreuz_startort_camino", [STARTORT, CAMINO], JAHR, ["startort", "camino", "pilger"],
         OUT / "kreuz" / f"{HEUTE.isoformat()}.csv", sortiere=lambda r: (-r[-1], str(r[0])))

    # Vergangene Jahre: einmalig, danach nicht mehr anfassen
    for j in VERGANGENE:
        if not (OUT / f"tage_camino_{j}.csv").exists():
            lauf(f"tage_gesamt_{j}", [TAG], j, ["datum", "pilger"], OUT / f"tage_gesamt_{j}.csv")
            lauf(f"tage_camino_{j}", [TAG, CAMINO], j, ["datum", "camino", "pilger"], OUT / f"tage_camino_{j}.csv")
            for m in ("medio", "edad", "sexo", "motivo"):
                lauf(f"tage_{m}_{j}", [TAG, MERKMALE[m]], j, ["datum", m, "pilger"], OUT / f"tage_{m}_{j}.csv")

    # Jahreswerte je Camino (Merkmale und Startorte): Vergangenheit einmalig, laufendes Jahr jede Nacht
    for j in VERGANGENE + [JAHR]:
        for m in ("medio", "edad", "sexo", "motivo"):
            pf = OUT / f"jahr_camino_{m}_{j}.csv"
            if j == JAHR or not pf.exists():
                lauf(f"jahr_camino_{m}_{j}", [CAMINO, MERKMALE[m]], j, ["camino", m, "pilger"], pf)
        pf = OUT / f"jahr_startort_camino_{j}.csv"
        if j == JAHR or not pf.exists():
            lauf(f"jahr_startort_camino_{j}", [STARTORT, CAMINO], j, ["startort", "camino", "pilger"], pf, sortiere=lambda r: (-r[-1], str(r[0])))

    # Wochen- und Monatssummen je Camino aus allen vorhandenen Tagesdateien
    for f in sorted(OUT.glob("tage_camino_*.csv")):
        jahr = f.stem.split("_")[-1]
        wochen, monate = {}, {}
        with open(f, encoding="utf-8") as fh:
            for r in csv.DictReader(fh, delimiter=";"):
                dt = datetime.date.fromisoformat(r["datum"])
                iso = dt.isocalendar()
                n = int(r["pilger"])
                wochen[(iso[0], iso[1], r["camino"])] = wochen.get((iso[0], iso[1], r["camino"]), 0) + n
                monate[(dt.year, dt.month, r["camino"])] = monate.get((dt.year, dt.month, r["camino"]), 0) + n
        schreibe(OUT / f"wochen_camino_{jahr}.csv", ["isojahr", "kw", "camino", "pilger"], [list(k) + [v] for k, v in sorted(wochen.items())])
        schreibe(OUT / f"monate_camino_{jahr}.csv", ["jahr", "monat", "camino", "pilger"], [list(k) + [v] for k, v in sorted(monate.items())])

    # Monatsarchiv: am 1. des Monats den Stand der laufenden Jahresdateien festhalten
    if HEUTE.day == 1:
        ziel = OUT / "archiv" / HEUTE.isoformat()
        ziel.mkdir(parents=True, exist_ok=True)
        for f in OUT.glob(f"tage_*_{JAHR}.csv"):
            shutil.copy(f, ziel / f.name)

    (OUT / "log.json").write_text(json.dumps(log, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(log, ensure_ascii=False)[:3000])


if __name__ == "__main__":
    main()
