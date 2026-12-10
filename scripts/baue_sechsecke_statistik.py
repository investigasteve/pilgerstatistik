#!/usr/bin/env python3
"""Baut daten/statistik.json (Zeitreihen 2004 bis heute, Monate ab 2019) aus dem Repo pilgerstatistik.
Quellenwahl je Jahr und Angabe: Power-BI-Jahreswerte vor PDF (verhindert die Doppelzählung 2019)."""
import csv, json, sys, collections, re, unicodedata, os, calendar, datetime
STAT = os.environ.get('PILGERSTAT') or os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'data')
OUT = sys.argv[1] if len(sys.argv) > 1 else os.path.join(STAT, 'sechsecke-statistik.json')
LANGS = ['de', 'en', 'es', 'fr', 'gl', 'hu']
DIMS = ['weg', 'land', 'region', 'startort', 'motiv', 'geschlecht', 'alter', 'fortbewegung', 'beruf']

kanon = json.load(open(f'{STAT}/bericht/startort-kanon.json'))['alias']
namen_all = json.load(open(f'{STAT}/bericht/bericht-namen.json'))['namen']
voll = json.load(open(f'{STAT}/statistik-voll.json'))

WEGALIAS = {
 'Frances-Camino de': 'Camino Francés', 'Ingles-Camino': 'Camino Inglés', 'Inglés-Camino': 'Camino Inglés',
 'Portugues-Camino': 'Camino Portugués', 'Portugués-Camino': 'Camino Portugués',
 'Costa Camino Portugués': 'Camino Portugués por la Costa', 'Camino Portugues de la Costa': 'Camino Portugués por la Costa',
 'Camino Portugues de la costa': 'Camino Portugués por la Costa', 'Camino Portugués de la Costa': 'Camino Portugués por la Costa',
 'Primitivo-Camino': 'Camino Primitivo', 'Norte-Camino de': 'Camino del Norte', 'Invierno de Camino': 'Camino de Invierno',
 'Muxia-Finisterre': 'Muxía - Finisterre', 'Muxía-Finisterre': 'Muxía - Finisterre', 'Via de la Plata': 'Vía de la Plata',
 'Otros caminos': 'Otros Caminos',
}
ALIAS_ANDERE = {
 'region': {'Andalucia': 'Andalucía', 'Aragon': 'Aragón', 'Castilla la Mancha': 'Castilla La Mancha', 'Pais Vasco': 'País Vasco', 'Euskadi': 'País Vasco',
            'Españoles en el extranjero': 'Españoles residentes en el extranjero', 'Residentes Extranjero': 'Residentes en el extranjero', 'Valencia': 'Comunidad Valenciana', 'Seleccionar': ''},
 'motiv': {'No Religioso': 'No religioso', 'No religiosa': 'No religioso', 'Religiosa': 'Religioso', 'Religiosa y otras': 'Religioso y otros'},
 'geschlecht': {'Hombres': 'Hombre', 'Mujeres': 'Mujer'},
 'alter': {'30 - 60': '30-60', '< 30': '<30', '> 60': '>60', 'De 0 a 12': '0-12', 'De 13 a 18': '13-18', 'De 19 a 35': '19-35', 'De 30 a 60': '30-60',
           'De 36 a 65': '36-65', 'Mayores de 60': '>60', 'Menores de 30': '<30', 'Más de 65': '>65'},
 'fortbewegung': {'Biciclet': 'Bicicleta'},
 'beruf': {'Religiosas/os': 'Religiosas', 'Tecnicos': 'Técnicos'},
}
DROP = {'(ohne Angabe)', 'Desconocido', '(Blank)', ''}

def canon(dim, n):
    n = n.strip()
    if dim == 'weg': return WEGALIAS.get(n, n)
    if dim == 'startort': return kanon['startort'].get(n, n)
    if dim == 'land': return kanon['land'].get(n, n)
    if dim in ALIAS_ANDERE: return ALIAS_ANDERE[dim].get(n, n)
    return n

def lesen(pfad, mit_monat):
    rows = list(csv.DictReader(open(pfad, encoding='utf-8-sig'), delimiter=';'))
    return rows

pd = lesen(f'{STAT}/pilgerdaten.csv', False)
md = lesen(f'{STAT}/monatsdaten.csv', True)

# Quelle je (Jahr, Dimension): powerbi vor pdf
quellen = collections.defaultdict(set)
for x in pd: quellen[(x['jahr'], x['dimension'])].add(x['quelle'])
def nimm(jahr, dim, q):
    qs = quellen[(jahr, dim)]
    if len(qs) <= 1: return True
    return q.startswith('powerbi')

jahre = collections.defaultdict(lambda: collections.defaultdict(lambda: collections.defaultdict(int)))
for x in pd:
    d = x['dimension']
    if d not in DIMS: continue
    if not nimm(x['jahr'], d, x['quelle']): continue
    n = canon(d, x['name'])
    if n in DROP: continue
    jahre[d][int(x['jahr'])][n] += int(x['wert'])
monate = collections.defaultdict(lambda: collections.defaultdict(lambda: collections.defaultdict(lambda: collections.defaultdict(int))))
for x in md:
    d = x['dimension']
    if d not in DIMS: continue
    n = canon(d, x['name'])
    if n in DROP: continue
    monate[d][int(x['jahr'])][int(x['monat'])][n] += int(x['wert'])

# ---- Tagesstand: laufenden Monat aus den Tageswerten ableiten (Jahresstand minus abgeschlossene Monate) ----
tage = []
for z in open(f'{STAT}/tagesverlauf.csv', encoding='utf-8').read().splitlines():
    x = z.strip().split(';')
    if len(x) >= 2 and x[1].isdigit(): tage.append([x[0], int(x[1]), x[2] if len(x) > 2 else ''])
ts = list(csv.DictReader(open(f'{STAT}/tagesstand.csv', encoding='utf-8'), delimiter=';'))
stand = max(r['stand'] for r in ts)
sd = datetime.date.fromisoformat(stand)
TEIL = None
ytd = collections.defaultdict(lambda: collections.defaultdict(int))
for r in ts:
    if r['stand'] != stand or r['dimension'] not in DIMS: continue
    n = canon(r['dimension'], r['name'])
    if n in DROP: continue
    ytd[r['dimension']][n] += int(r['wert'])
bekannt = {d: monate[d].get(sd.year, {}) for d in ytd}
# Stände aller Tage (kumuliertes Jahr bis zum Stichtag) je Dimension, für abgeschlossene Monate ohne Monatswerte
snap = collections.defaultdict(lambda: collections.defaultdict(lambda: collections.defaultdict(int)))
for r in ts:
    if r['dimension'] not in DIMS: continue
    n = canon(r['dimension'], r['name'])
    if n in DROP: continue
    snap[r['stand']][r['dimension']][n] += int(r['wert'])
def monatsende(mo): return datetime.date(sd.year, mo, calendar.monthrange(sd.year, mo)[1]).isoformat()
letzte = {max(bekannt[d], default=0) for d in ytd}
LUECKE = []
if len(letzte) == 1 and all(sd.month not in bekannt[d] for d in ytd):
    l0 = next(iter(letzte))
    LUECKE = list(range(l0 + 1, sd.month))   # abgeschlossene Monate ohne Monatswerte (Oficina liefert sie verspätet)
    if all(monatsende(mo) in snap for mo in LUECKE):
        for d in ytd:
            prev = collections.defaultdict(int)
            for m, l in bekannt[d].items():
                for n, v in l.items(): prev[n] += v
            schritte = [(mo, snap[monatsende(mo)][d]) for mo in LUECKE] + [(sd.month, ytd[d])]
            for mo, cum in schritte:
                for n, v in cum.items():
                    rest = v - prev.get(n, 0)
                    if rest > 0: monate[d][sd.year][mo][n] = rest
                prev = cum
        TEIL = dict(jahr=sd.year, monat=sd.month, tag=sd.day, tage=calendar.monthrange(sd.year, sd.month)[1])
    else:
        print('Hinweis: Monatsende-Stand fehlt für', [m for m in LUECKE if monatsende(m) not in snap], '– Monat aus Tagesstand nicht ableitbar, übersprungen')
else:
    print('Hinweis: Monat aus Tagesstand nicht ableitbar (Lücke in den Monatsdaten) – übersprungen')

# ---- Power-BI-Tagesdaten (data/tage): Alter, Fortbewegung, Geschlecht, Motiv ab 2019 komplett, dazu Aufschlüsselung je Weg ----
TAGE = f'{STAT}/tage'
TAGE_NAMEN = {
 'fortbewegung': {'A Pie': 'Pie', 'A Caballo': 'Caballo', 'Bicicleta': 'Bicicleta', 'Silla de Ruedas': 'Silla de ruedas', 'Vela': 'Vela'},
 'alter': {'Menor de 18': '<18', 'Entre 18 y 45': '18-45', 'Entre 46 y 65': '46-65', 'Mayor a 65': '>65'},
 'geschlecht': {'Hombre': 'Hombre', 'Mujer': 'Mujer'},
 'motiv': {'No Religioso': 'No religioso', 'Religioso': 'Religioso', 'Otros': 'Otros'},
}
TAGE_DATEI = {'fortbewegung': 'medio', 'alter': 'edad', 'geschlecht': 'sexo', 'motiv': 'motivo'}
def tage_name(d, n):
    return TAGE_NAMEN[d].get(n.strip())
wegdim = collections.defaultdict(lambda: collections.defaultdict(lambda: collections.defaultdict(lambda: collections.defaultdict(int))))
if os.path.isdir(TAGE):
    for d, kurz in TAGE_DATEI.items():
        jahre_neu = collections.defaultdict(lambda: collections.defaultdict(int))
        monate_neu = collections.defaultdict(lambda: collections.defaultdict(lambda: collections.defaultdict(int)))
        for y in range(2019, 2100):
            pf = f'{TAGE}/tage_{kurz}_{y}.csv'
            if not os.path.exists(pf): continue
            for r in csv.DictReader(open(pf, encoding='utf-8'), delimiter=';'):
                n = tage_name(d, r[kurz])
                if not n: continue
                dt = datetime.date.fromisoformat(r['datum'])
                v = int(r['pilger'])
                jahre_neu[dt.year][n] += v
                monate_neu[dt.year][dt.month][n] += v
        if jahre_neu:
            for y in list(jahre[d]):
                if y >= 2019: del jahre[d][y]
            for y in list(monate[d]):
                if y >= 2019: del monate[d][y]
            for y, l in jahre_neu.items(): jahre[d][y] = l
            for y, ms in monate_neu.items():
                for m, l in ms.items(): monate[d][y][m] = l
            if d == 'fortbewegung' or d == 'alter' or d == 'geschlecht':
                pass
    # je Weg (Jahreswerte)
    for d, kurz in TAGE_DATEI.items():
        for y in range(2019, 2100):
            pf = f'{TAGE}/jahr_camino_{kurz}_{y}.csv'
            if not os.path.exists(pf): continue
            for r in csv.DictReader(open(pf, encoding='utf-8'), delimiter=';'):
                n = tage_name(d, r[kurz])
                if not n: continue
                wegdim[canon('weg', r['camino'])][d][y][n] += int(r['pilger'])
    for y in range(2019, 2100):
        pf = f'{TAGE}/jahr_startort_camino_{y}.csv'
        if not os.path.exists(pf): continue
        for r in csv.DictReader(open(pf, encoding='utf-8'), delimiter=';'):
            n = canon('startort', r['startort'])
            if n in DROP: continue
            wegdim[canon('weg', r['camino'])]['startort'][y][n] += int(r['pilger'])
    for w in wegdim:  # Startorte je Weg und Jahr auf die häufigsten 15 begrenzen
        for y in list(wegdim[w]['startort']):
            top = sorted(wegdim[w]['startort'][y].items(), key=lambda t: -t[1])[:15]
            wegdim[w]['startort'][y] = dict(top)

namen = {}
for d in DIMS:
    s = set()
    for y in jahre[d].values(): s |= set(y)
    for y in monate[d].values():
        for m in y.values(): s |= set(m)
    for w in wegdim:
        for y, l in wegdim[w].get(d, {}).items(): s |= set(l)
    namen[d] = sorted(s)
idx = {d: {n: i for i, n in enumerate(namen[d])} for d in DIMS}

J = {d: {str(y): sorted([[idx[d][n], v] for n, v in l.items() if v], key=lambda t: -t[1]) for y, l in sorted(jahre[d].items())} for d in DIMS}
M = {}
for d in DIMS:
    if not monate[d]: continue
    M[d] = {str(y): {str(m): sorted([[idx[d][n], v] for n, v in l.items() if v], key=lambda t: -t[1]) for m, l in sorted(ms.items())} for y, ms in sorted(monate[d].items())}

# Gesamtzahlen
gesamt_jahr = {}
for y in sorted({y for d in DIMS for y in jahre[d]}):
    kz = voll['kennzahlen'].get(str(y))
    if kz and kz.get('Pilger gesamt'): gesamt_jahr[y] = kz['Pilger gesamt']; continue
    for d in ('geschlecht', 'land', 'weg'):
        s = sum(jahre[d].get(y, {}).values())
        if s: gesamt_jahr[y] = s; break
gesamt_monat = {}
for y, ms in voll['gesamt'].items():
    gesamt_monat[y] = {m: v.get('Pilger gesamt') for m, v in ms.items() if isinstance(v, dict)}
# Gegenprobe: Monatssumme der Wege
for y in monate['weg']:
    for m, l in monate['weg'][y].items():
        s = sum(l.values())
        gesamt_monat.setdefault(str(y), {}).setdefault(str(m), s)

if TEIL:
    Y = str(TEIL['jahr']); Mo = TEIL['monat']
    if tage and tage[-1][0][:4] == Y:
        gesamt_jahr[TEIL['jahr']] = tage[-1][1]
    gm = gesamt_monat.setdefault(Y, {})
    vor = sum(v for m, v in gm.items() if int(m) < Mo and v)
    if gesamt_jahr.get(TEIL['jahr']): gm[str(Mo)] = gesamt_jahr[TEIL['jahr']] - vor

# Namensübersetzungen (nur vorhandene Schlüssel)
tr = {}
for lg in LANGS:
    tr[lg] = {}
    for d in DIMS + ['sprache']:
        src = namen_all.get(lg, {}).get(d, {})
        if d in namen:
            m = {k: src[k] for k in namen[d] if k in src and src[k] != k}
        else: m = dict(src)
        if m: tr[lg][d] = m

# Sprachen aus Herkunftsland
sprache_land = {canon('land', k): v for k, v in voll.get('sprache_land', {}).items()}

kz_jahr = {y: dict(g=v.get('Pilger gesamt'), s=v.get('Spanier'), a=v.get('Ausländer')) for y, v in voll['kennzahlen'].items()}
kz_monat = {y: {m: dict(g=v.get('Pilger gesamt'), s=v.get('Spanier'), a=v.get('Ausländer')) for m, v in ms.items() if isinstance(v, dict)} for y, ms in voll['gesamt'].items()}
if TEIL:  # laufendes Jahr: Kennzahlen aus dem neuesten Tagesstand (Spanier = Summe der spanischen Regionen)
    g = gesamt_jahr.get(TEIL['jahr']); sp = sum(jahre['region'].get(TEIL['jahr'], {}).values())
    if g and sp: kz_jahr[str(TEIL['jahr'])] = dict(g=g, s=sp, a=g - sp)
if TEIL:  # abgeleitete abgeschlossene Monate: Kennzahlen aus den abgeleiteten Monatswerten (Spanier = Summe der spanischen Regionen)
    for mo in LUECKE:
        g = sum(monate['weg'][TEIL['jahr']].get(mo, {}).values()); sp = sum(monate['region'][TEIL['jahr']].get(mo, {}).values())
        if g and sp: kz_monat.setdefault(str(TEIL['jahr']), {}).setdefault(str(mo), dict(g=g, s=sp, a=g - sp))
letzter = {}
for y, ms in monate['weg'].items(): letzter[str(y)] = max(ms)
WD = {w: {d: {str(y): sorted([[idx[d][n], v] for n, v in l.items() if v], key=lambda t: -t[1]) for y, l in sorted(ds[d].items())} for d in ds} for w, ds in wegdim.items()}
NEUTR = {'<18': {'de': 'unter 18', 'en': 'under 18', 'es': 'Menores de 18', 'fr': 'Moins de 18 ans', 'gl': 'Menores de 18', 'hu': '18 év alatt'},
         '18-45': {'de': '18 bis 45', 'en': '18 to 45', 'es': 'De 18 a 45', 'fr': 'De 18 à 45 ans', 'gl': 'De 18 a 45', 'hu': '18–45 év'},
         '46-65': {'de': '46 bis 65', 'en': '46 to 65', 'es': 'De 46 a 65', 'fr': 'De 46 à 65 ans', 'gl': 'De 46 a 65', 'hu': '46–65 év'}}
for lg in LANGS:
    for k, v in NEUTR.items():
        if k in namen['alter']: tr.setdefault(lg, {}).setdefault('alter', {}).setdefault(k, v[lg])
res = dict(format='statistik-1', stand=stand, laufend=max(gesamt_jahr), jahre=sorted(gesamt_jahr),
           letzter_monat=letzter, gesamt_jahr={str(k): v for k, v in gesamt_jahr.items()}, gesamt_monat=gesamt_monat,
           heilig=[2004, 2010, 2021, 2022, 2027, 2032], kz_jahr=kz_jahr, kz_monat=kz_monat, tage=tage, teil=TEIL, namen=namen, jahr=J, monat=M, wegdim=WD, tr=tr, sprache_land=sprache_land)
json.dump(res, open(OUT, 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
import os
print('geschrieben', OUT, os.path.getsize(OUT) // 1024, 'KB')
for d in DIMS: print(d, len(namen[d]), 'Jahre', sorted(jahre[d])[:1], sorted(jahre[d])[-1:], 'Monate' , sorted(monate[d])[:1] if monate[d] else '-')
print('gesamt', {k: v for k, v in list(gesamt_jahr.items())[::4]}, 'letzter Monat', letzter)

# ---- Tagesdateien für die Ansicht „Tag für Tag“: <Ausgabeordner>/tage-json/tage-<jahr>.json ----
def baue_tagesdateien():
    if not os.path.isdir(TAGE): return
    zielordner = os.path.join(os.path.dirname(os.path.abspath(OUT)), 'tage-json')
    os.makedirs(zielordner, exist_ok=True)
    DIMK = {'w': ('camino', None), 'f': ('medio', 'fortbewegung'), 'a': ('edad', 'alter'), 's': ('sexo', 'geschlecht'), 'm': ('motivo', 'motiv')}
    for y in range(2019, 2100):
        pg = f'{TAGE}/tage_gesamt_{y}.csv'
        if not os.path.exists(pg): continue
        gesamt_t = {r['datum']: int(r['pilger']) for r in csv.DictReader(open(pg, encoding='utf-8'), delimiter=';')}
        if not gesamt_t: continue
        a = datetime.date.fromisoformat(min(gesamt_t)); a = datetime.date(y, 1, 1)
        e = datetime.date.fromisoformat(max(gesamt_t))
        tage_l = []; k = a
        while k <= e: tage_l.append(k.isoformat()); k += datetime.timedelta(days=1)
        ix = {t: i for i, t in enumerate(tage_l)}
        out = {'j': y, 'd': tage_l, 'g': [gesamt_t.get(t, 0) for t in tage_l]}
        for key, (kurz, dim) in DIMK.items():
            pf = f'{TAGE}/tage_camino_{y}.csv' if key == 'w' else f'{TAGE}/tage_{kurz}_{y}.csv'
            if not os.path.exists(pf): continue
            reihen = {}
            for r in csv.DictReader(open(pf, encoding='utf-8'), delimiter=';'):
                n = canon('weg', r['camino']) if key == 'w' else tage_name(dim, r[kurz])
                if not n or r['datum'] not in ix: continue
                reihen.setdefault(n, [0] * len(tage_l))[ix[r['datum']]] += int(r['pilger'])
            out[key] = reihen
        json.dump(out, open(os.path.join(zielordner, f'tage-{y}.json'), 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
        print('Tagesdatei', y, len(tage_l), 'Tage')
baue_tagesdateien()
