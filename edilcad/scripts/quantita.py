#!/usr/bin/env python3
"""Superfici (calpestabile, catastale) e computo delle quantità da un DXF e dal file delle regole.

  quantita.py disegno.dxf regole.json [--csv computo.csv] [--unita mm|cm|m]
"""
import argparse, csv, json, math, os, sys
from collections import Counter
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import controlla_dxf as C
from shapely.geometry import LineString, Point, Polygon
from shapely.ops import unary_union

avvisi = []
stanze = []  # (nome, superficie m2, altezza mm, perimetro m, altezza media?), riempita da superfici()
totali = {}


def avviso(t):
    avvisi.append(t)
    print("ATTENZIONE  " + t)


def contorni(doc, k, layer):
    """Poligoni chiusi in mm di un layer e numero di altri oggetti."""
    pol, altri = [], 0
    for lay, e in C.espandi(doc.modelspace()):
        if lay.lower() != layer.lower() or e.dxftype() in ("TEXT", "MTEXT", "HATCH", "DIMENSION"):
            continue
        s, a, _ = C.geometria(e)
        if e.dxftype() == "LWPOLYLINE" and not a and len(s) >= 3 and (e.closed or math.dist(s[0][:2], s[-1][2:]) * k < 1):
            p = Polygon([(x[0] * k, x[1] * k) for x in s])
            pol.append(p if p.is_valid else p.buffer(0))
        else:
            altri += 1
    return pol, altri


def materiale(doc, k, layer):
    """Ingombro in pianta di un layer di muri. Un contorno grande con altri dentro è un anello."""
    pol, altri = contorni(doc, k, layer)
    pol.sort(key=lambda p: -p.area)
    pieni, grandi = [], []
    for p in pol:
        (grandi if 2 * p.area / p.length > 1000 else pieni).append(p)
    u = unary_union(pieni)
    for g in reversed(grandi):
        buchi = [p for p in pol if p is not g and p.area < g.area and g.buffer(1).contains(p)]
        if not buchi and any(q is not g and q.buffer(1).contains(g) for q in grandi):
            continue  # è la faccia interna di un anello
        if not buchi:
            avviso(f"{layer}: un contorno chiuso di {g.area/1e6:.1f} m2 non è un muro, ignorato")
            continue
        # I contorni interni sono vuoti: il materiale è la differenza.
        u = u.difference(unary_union(buchi)).union(g.difference(unary_union(buchi)))
    if altri:
        strisce = C.ingombri(doc, k, lambda n: n == layer.lower()).get(layer.lower(), [])
        u = u.union(unary_union([g for g, _ in strisce]))
        avviso(f"{layer}: disegnato in parte con linee, archi o curve; agli angoli la quantità è approssimata")
    return u.buffer(0)


def spessore_reale(mat):
    """Spessore medio in mm delle strisce disegnate, da area e perimetro. Vale per tratti dritti o ad angolo retto."""
    a = l = 0.0
    for g in getattr(mat, "geoms", [mat]):
        if g.is_empty:
            continue
        m = g.length / 2
        # Striscia aperta: area = t * L e mezzo perimetro = t + L. Anello: mezzo perimetro = L.
        t = g.area / m if g.interiors else (m - math.sqrt(max(0.0, m * m - 4 * g.area))) / 2
        a, l = a + g.area, l + g.area / t
    return a / l if l else None


def demolizioni(prima, doc, k, reg, righe):
    """Muri presenti prima e assenti dopo. Il volume si calcola solo se il vuoto corrisponde a un'apertura dichiarata."""
    print("\nDEMOLIZIONI")
    trovate = 0
    for lay in dict.fromkeys(s["layer"] for p in reg["pacchetti"] for s in p["strati"] if s.get("layer")):
        tolto = materiale(prima, k, lay).difference(materiale(doc, k, lay).buffer(2, join_style=2)).buffer(-5, join_style=2).buffer(5, join_style=2)
        codici = {p["codice"] for p in reg["pacchetti"] for s in p["strati"] if s.get("layer") == lay}
        for g in getattr(tolto, "geoms", [tolto]):
            if g.is_empty or g.area < 1e4:
                continue
            trovate += 1
            b = g.bounds
            ap = [a for a in reg.get("aperture", []) if a.get("pacchetto") in codici and min(abs(a["larghezza_mm"] - (b[2] - b[0])), abs(a["larghezza_mm"] - (b[3] - b[1]))) <= 20]
            misure = f"{lay}: {(b[2]-b[0])/1000:.2f} x {(b[3]-b[1])/1000:.2f} m in pianta, area {g.area/1e6:.2f} m2"
            if len({a["altezza_mm"] for a in ap}) == 1:
                h = ap[0]["altezza_mm"]
                print(f"  {misure}, alta {h/1000:.2f} m: {g.area*h/1e9:.2f} m3")
                righe.append((lay, "Demolizione muratura", None, None, None, g.area * h / 1e9, "confronto prima e dopo", "misurato"))
            else:
                avviso(f"demolizione {misure}: altezza non nota, volume non calcolato")
    if not trovate:
        print("  nessuna trovata sui layer dei pacchetti")


def vani(mat, spessore, massimo=4000):
    """Aperture misurate: testate dello stesso muro, allineate, che si guardano attraverso un vuoto."""
    teste = []
    for g in getattr(mat, "geoms", [mat]):
        for an in [g.exterior, *g.interiors] if not g.is_empty else []:
            c = list(an.simplify(0.5).coords)
            for a, b in zip(c, c[1:]):
                if abs(math.dist(a, b) - spessore) <= 5:
                    teste.append(((a[0] + b[0]) / 2, (a[1] + b[1]) / 2, (b[0] - a[0]) / math.dist(a, b), (b[1] - a[1]) / math.dist(a, b)))
    cop = []
    for i, (x, y, ux, uy) in enumerate(teste):
        for j in range(i + 1, len(teste)):
            X, Y, vx, vy = teste[j]
            d = math.hypot(X - x, Y - y)
            if not 400 <= d <= massimo or abs(ux * vy - uy * vx) > 0.01 or abs((X - x) * ux + (Y - y) * uy) > 5:
                continue
            if mat.intersection(LineString([(x, y), (X, Y)]).buffer(1)).area < 5 * d * 0.01 + 10:
                cop.append((d, i, j, ((x + X) / 2, (y + Y) / 2)))
    usate, fuori = set(), []
    for d, i, j, c in sorted(cop):
        if i not in usate and j not in usate:
            usate |= {i, j}
            fuori.append((d, c))
    return fuori


def superfici(doc, k, reg, muri):
    conf = reg.get("locali")
    if not conf:
        avviso("locali non descritti: superfici non calcolate")
        return None
    pol, _ = contorni(doc, k, conf["layer"])
    testi = [((e.dxf.insert.x * k, e.dxf.insert.y * k), (e.plain_text() if e.dxftype() == "MTEXT" else e.dxf.text).strip().lower())
             for e in doc.modelspace().query("TEXT MTEXT") if e.dxf.layer.lower() == conf["layer"].lower()]
    print("\nSUPERFICI")
    tot, usati, perim = 0.0, [], 0.0
    for l in conf["elenco"]:
        if l.get("punto"):
            t = [p for p in pol if p.contains(Point(l["punto"][0] * k, l["punto"][1] * k))]
        else:
            t = [p for p in pol if any(n == l["nome"].lower() and p.contains(Point(q)) for q, n in testi)]
        if len(t) != 1:
            avviso(f"{l['nome']}: contorno non trovato in modo univoco, escluso")
            continue
        h = l.get("altezza_mm")
        nota = ""
        if h is None:
            nota = "  (altezza non indicata)"
        elif h < 1500:
            nota = "  (sotto 1,50 m: esclusa dalla catastale)"
        print(f"  {l['nome']:<20}{t[0].area/1e6:8.2f} m2{nota}")
        tot += t[0].area / 1e6
        media = None if h else C.altezza_media(l, [(x / k, y / k) for x, y in t[0].exterior.coords[:-1]], k)[0]
        stanze.append((l["nome"], t[0].area / 1e6, h or media, t[0].length / 1000, bool(media)))
        if h is None or h >= 1500:
            usati.append(t[0])
        if h:
            perim += t[0].length / 1000 * h / 1000
    print(f"  {'CALPESTABILE':<20}{tot:8.2f} m2  (senza soglie delle porte; misura dai contorni disegnati)")
    if len(usati) != len(pol):
        avviso(f"{len(pol)} contorni sul layer dei locali, {len(usati)} conteggiati")
    if any(a.intersection(b).area > 1e4 for i, a in enumerate(usati) for b in usati[i + 1:]):
        avviso("locali sovrapposti: superfici contate due volte")
    if not usati:
        return None
    cat = reg.get("catasto")
    if cat is None:
        print("  Catastale non calcolata: compilare 'catasto' nelle regole.")
        return perim
    base = unary_union(usati)
    # Chiude porte e finestre, poi limita i muri a 50 cm dai locali.
    d = 2100
    sagoma = unary_union([base, *muri]).buffer(d, join_style=2).buffer(-d, join_style=2)
    area = sagoma.intersection(base.buffer(500, join_style=2))
    comuni = [e for e in doc.modelspace() if cat.get("layer_muri_comuni") and e.dxf.layer.lower() == cat["layer_muri_comuni"].lower()]
    for e in comuni:
        for x0, y0, x1, y1 in C.geometria(e)[0]:
            asse = LineString([(x0 * k, y0 * k), (x1 * k, y1 * k)])
            lati = [(asse.buffer(s * 1000, single_sided=True).intersection(base).area, s) for s in (1, -1)]
            fuori, dentro = min(lati)[1], max(lati)[1]
            # Muro in comune: si conta fino alla mezzeria e per non più di 25 cm dal locale.
            area = area.difference(asse.buffer(fuori * 1000, single_sided=True))
            mezzo = asse.distance(base)
            if mezzo > 250:
                area = area.difference(asse.buffer(dentro * (mezzo - 250), single_sided=True))
    a = area.area / 1e6
    ignoto = area.difference(unary_union([base, *muri]).buffer(1)).area / 1e6
    print(f"  Vani e accessori diretti, muri compresi: {a:.2f} m2")
    if not comuni:
        avviso("nessun muro in comune indicato: tutti i muri esterni contati per intero")
    fasce = lambda v, lim, x, y: x * min(v, lim) + y * max(0, v - lim)
    voci = [("balconi_m2", "Balconi e terrazze comunicanti", lambda v: fasce(v, 25, .30, .10)),
            ("balconi_non_comunicanti_m2", "Balconi e terrazze non comunicanti", lambda v: fasce(v, 25, .15, .05)),
            ("accessori_comunicanti_m2", "Accessori indiretti comunicanti (cantine, soffitte)", lambda v: .5 * v),
            ("accessori_non_comunicanti_m2", "Accessori indiretti non comunicanti", lambda v: .25 * v),
            ("area_scoperta_m2", "Corti e giardini esclusivi (non per ville A/7, A/8)", lambda v: fasce(v, a, .10, .02))]
    pert = 0.0
    for chiave, nome, calc in voci:
        v = sum(cat.get(chiave, []))
        if v:
            pert += calc(v)
            print(f"  {nome}: {v:.2f} m2, contati {calc(v):.2f}")
    if pert > a / 2:
        print(f"  Pertinenze limitate a meta dei vani principali: {a/2:.2f} m2")
        pert = a / 2
    somma = a + pert
    totali["catastale"] = somma
    print(f"  {'CATASTALE (stima)':<20}{math.floor(somma + .5):5d} m2  (DPR 138/1998, all. C; esatta {somma:.2f})")
    print(f"  Dentro la sagoma, tra porte, finestre e zone non attribuite: {ignoto:.2f} m2")
    return perim


def computo(doc, k, reg, perim, prima=None):
    righe = []
    print("\nCOMPUTO")
    decl = reg.get("aperture", [])
    for p in reg["pacchetti"]:
        if p.get("tipo") not in ("parete", "tramezzo"):
            avviso(f"{p['codice']}: {p.get('tipo')}, quantità non calcolate (solo le pareti)")
            continue
        h, mis = p.get("altezza_mm"), []
        for s in p["strati"]:
            if s.get("layer") and s.get("spessore_mm"):
                m = materiale(doc, k, s["layer"])
                if not m.is_empty:
                    mis.append((s, m))
        if not mis:
            avviso(f"{p['codice']}: quantità non calcolate, gli strati non sono disegnati con contorni chiusi")
            continue
        s0, m0 = max(mis, key=lambda q: q[0]["spessore_mm"])
        v = vani(m0, s0["spessore_mm"])
        d = [a for a in decl if a.get("pacchetto") == p["codice"]]
        trov = sorted(round(x) for x, _ in v)
        dich = sorted(a["larghezza_mm"] for a in d for _ in range(a.get("quantita", 1)))
        combac = len(trov) == len(dich) and all(abs(x - y) <= 20 for x, y in zip(trov, dich))
        print(f"  {p['codice']}: vani misurati nel disegno: {', '.join(f'{x/1000:.2f} m' for x in trov) or 'nessuno'}")
        if h is None:
            avviso(f"{p['codice']}: altezza non indicata, quantità non calcolate")
            continue
        if not combac:
            avviso(f"{p['codice']}: aperture dichiarate {dich or 'nessuna'} diverse da quelle misurate {trov or 'nessuna'}: parti sopra e sotto i vani NON calcolate")
        reali = {}
        for s, m in mis:
            t = spessore_reale(m)
            storto = t and abs(t - s["spessore_mm"]) > max(5, 0.05 * s["spessore_mm"]) and sum(1 for q in reg["pacchetti"] for x in q["strati"] if x.get("layer") == s["layer"]) == 1
            reali[id(s)] = t if storto else s["spessore_mm"]
            if storto:
                avviso(f"{p['codice']} {s['nome']}: disegnato spesso {t:.0f} mm, previsti {s['spessore_mm']:g}. Quantità calcolate sul disegno: chiarire quale spessore vale")
        # Il muro disegnato si ferma ai vani: si aggiunge ciò che sta sopra e sotto l'apertura.
        extra = sum(a["larghezza_mm"] * max(0, h - a["altezza_mm"]) * a.get("quantita", 1) for a in d) / 1e6 if combac else 0.0
        for s in p["strati"]:
            m = next((q for t, q in mis if t is s), None)
            # Uno strato non disegnato segue lo strato misurato più vicino: l'intonaco esterno segue il cappotto.
            i = p["strati"].index(s)
            sv, mv = min(mis, key=lambda q: abs(p["strati"].index(q[0]) - i))
            if s.get("spessore_mm") is None:
                avviso(f"{p['codice']} {s['nome']}: spessore mancante, non computato")
                continue
            if m is None and "intonaco interno" in s["nome"].lower() and perim:
                continue
            lung = mv.area / reali[id(sv)] / 1000
            sp = reali[id(s)] if m is not None else s["spessore_mm"]
            sup = lung * h / 1000 + extra
            righe.append((p["codice"], s["nome"], sp, lung, sup, sup * sp / 1000, s.get("fonte") or "",
                          "misurato" if m is not None else f"stimato su {sv['nome']}"))
    if perim:
        lato = {"finestra": 1, "ingresso": 1, "porta": 2}
        if decl and all(a.get("tipo") in lato for a in decl):
            tolto = sum(lato[a["tipo"]] * a["larghezza_mm"] * a["altezza_mm"] * a.get("quantita", 1) for a in decl) / 1e6
            righe.append(("LOCALI", "Pareti interne da intonacare o tinteggiare", None, None, perim - tolto, None, "perimetro locali x altezza - aperture", "misurato"))
        else:
            righe.append(("LOCALI", "Pareti interne, LORDE (aperture non tolte)", None, None, perim, None, "perimetro locali x altezza", "misurato"))
    if prima:
        demolizioni(prima, doc, k, reg, righe)
    f = lambda x, n=2: "" if x is None else f"{x:.{n}f}".replace(".", ",")
    print(f"\n  {'Voce':<8}{'Strato':<44}{'mm':>6}{'m':>9}{'m2':>9}{'m3':>8}  origine")
    for c, n, sp, l, a, vol, fo, o in righe:
        print(f"  {c:<8}{n[:43]:<44}{f(sp, 0):>6}{f(l):>9}{f(a):>9}{f(vol):>8}  {o}")
    print("  Quantità nette: senza sfridi, spallette, prezzi. Le regole del prezzario possono dedurre i vani in altro modo.")
    return righe, f


def per_report(doc, k, reg, prima=None):
    """Dati per la pagina "Misure e quantità" di controlla_dxf.py: stanze, righe del computo, avvisi."""
    import contextlib, io
    avvisi.clear(), stanze.clear(), totali.clear()
    with contextlib.redirect_stdout(io.StringIO()):
        muri = [materiale(doc, k, x) for x in dict.fromkeys(s["layer"] for p in reg["pacchetti"] for s in p["strati"] if s.get("layer"))]
        avvisi.clear()
        perim = superfici(doc, k, reg, muri)
        righe, _ = computo(doc, k, reg, perim, prima)
    return {"stanze": list(stanze), "righe": righe, "avvisi": list(dict.fromkeys(avvisi)), "catastale": totali.get("catastale")}


def main():
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("dxf"); a.add_argument("regole"); a.add_argument("--csv"); a.add_argument("--unita", choices=["mm", "cm", "m"])
    a.add_argument("--zona", nargs=4, type=float, metavar=("X0", "Y0", "X1", "Y1"), help="considera solo questo riquadro, in unità del disegno")
    a.add_argument("--prima", metavar="DXF", help="disegno dello stato di fatto, stessa unità e posizione: aggiunge le demolizioni")
    o = a.parse_args()
    if o.csv and os.path.realpath(o.csv) in map(os.path.realpath, (o.dxf, o.regole)):
        a.error("il file di uscita non può sostituire un file di partenza")
    import ezdxf
    doc = ezdxf.readfile(C.in_dxf(o.dxf))
    k = C.scala(doc, o.unita)
    if k is None:
        a.error("unità del disegno non impostate: indicarle con --unita")
    if o.zona:
        C.ZONE[id(doc)] = C.riquadro(o.zona)
    if not o.unita and C.unita_probabile(doc, k):
        a.error(f"l'unità dichiarata nel file sembra sbagliata: verificare una quota e ripetere con --unita {C.unita_probabile(doc, k)}")
    with open(o.regole, encoding="utf-8") as fp:
        reg = json.load(fp)
    muri = [materiale(doc, k, x) for x in dict.fromkeys(s["layer"] for p in reg["pacchetti"] for s in p["strati"] if s.get("layer"))]
    avvisi.clear()
    perim = superfici(doc, k, reg, muri)
    prima = None
    if o.prima:
        prima = ezdxf.readfile(C.in_dxf(o.prima))
        if o.zona:
            C.ZONE[id(prima)] = C.riquadro(o.zona)
    righe, f = computo(doc, k, reg, perim, prima)
    if o.csv:
        with open(o.csv, "w", newline="", encoding="utf-8-sig") as fp:
            w = csv.writer(fp, delimiter=";")
            w.writerow(["Pacchetto", "Strato", "Spessore mm", "Lunghezza m", "Superficie m2", "Volume m3", "Fonte", "Origine"])
            for c, n, sp, l, s, v, fo, o_ in righe:
                w.writerow([c, n, f(sp, 1), f(l), f(s), f(v, 3), fo, o_])
            for t in avvisi:
                w.writerow(["ATTENZIONE", t])
    sys.exit(1 if avvisi else 0)


if __name__ == "__main__":
    main()
