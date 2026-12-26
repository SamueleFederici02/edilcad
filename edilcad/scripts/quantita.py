#!/usr/bin/env python3
"""Superfici (calpestabile, catastale) e computo delle quantità da un DXF e dal file delle regole.

  quantita.py disegno.dxf regole.json [--csv computo.csv] [--unita mm|cm|m]
"""
import argparse, csv, json, math, os, re, sys
from collections import Counter
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import controlla_dxf as C
from shapely.geometry import LineString, Point, Polygon
unary_union = C.unione_sicura

avvisi = []
stanze = []  # (nome, superficie m2, altezza mm, perimetro m, altezza media?), riempita da superfici()
totali = {}
contorni_stanze = []  # (locale delle regole, poligono in mm)


def avviso(t):
    avvisi.append(t)
    print("ATTENZIONE  " + t)


def contorni(doc, k, layer):
    """Poligoni chiusi in mm di un layer e numero di altri oggetti."""
    pol, altri, lung = [], 0, 0.0
    for lay, e in C.espandi(doc.modelspace()):
        if lay.lower() != layer.lower() or e.dxftype() in ("TEXT", "MTEXT", "HATCH", "DIMENSION"):
            continue
        s, a, _ = C.geometria(e)
        if e.dxftype() == "LWPOLYLINE" and not a and len(s) >= 3 and (e.closed or math.dist(s[0][:2], s[-1][2:]) * k < 1):
            p = Polygon([(x[0] * k, x[1] * k) for x in s])
            pol.append(p if p.is_valid else p.buffer(0))
        else:
            altri += 1
            lung += sum(math.hypot(x[2] - x[0], x[3] - x[1]) for x in s) * k
    # Un isolante disegnato solo come riempimento: vale il suo contorno, con la stessa soglia del controllo.
    pieni = campiture(doc, k, layer)
    if pieni and lung + sum(p.length for p in pol) < 0.5 * sum(p.length for p in pieni):
        return pieni, 0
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
    """Spessore in mm più frequente, a parità di lunghezza, tra le facce parallele del materiale."""
    segs = []
    for g in getattr(mat, "geoms", [mat]):
        for an in [g.exterior, *g.interiors] if not g.is_empty else []:
            c = list(an.simplify(0.5).coords)
            segs += [(*a, *b) for a, b in zip(c, c[1:])]
    per = Counter()
    for t, _, _, l in C.misura_segmenti(segs, 1):
        if t and l > t:  # le testate sono lunghe quanto lo spessore
            per[round(t)] += l
    if not per:
        return None
    t0 = max(per, key=lambda t: sum(l for u, l in per.items() if abs(u - t) <= 2))
    vicini = {u: l for u, l in per.items() if abs(u - t0) <= 2}
    return sum(u * l for u, l in vicini.items()) / sum(vicini.values())


def campiture(doc, k, layer):
    """Poligoni in mm dei riempimenti di un layer (anche "layer#colore")."""
    from shapely.ops import polygonize
    fuori = []
    for lay, e in C.espandi(doc.modelspace()):
        if lay.lower() != layer.lower() or e.dxftype() != "HATCH":
            continue
        bordo = [LineString([(a * k, b * k), (c * k, d * k)]) for a, b, c, d in C.bordo_campitura(e) if math.hypot(c - a, d - b) * k > 0.01]
        fuori += [p for p in polygonize(unary_union(bordo))]
    return fuori


def altezze_falda(loc, punti, k):
    """Altezza in mm e pendenza (secante) sotto la falda più bassa, per punti in mm. None se mancano le falde."""
    import numpy as np
    if not loc.get("piani_falda"):
        return None
    h = sec = None
    for f in loc["piani_falda"]:
        (ax, ay), (bx, by) = [[c * k for c in f[q]["punto"]] for q in ("alta", "bassa")]
        d = math.hypot(bx - ax, by - ay)
        t = np.maximum(0, ((punti[:, 0] - ax) * (bx - ax) + (punti[:, 1] - ay) * (by - ay)) / d ** 2)
        dh = f["alta"]["h_mm"] - f["bassa"]["h_mm"]
        z, s = f["alta"]["h_mm"] - dh * t, np.where(t > 0, math.hypot(1, dh / d), 1.0)
        h, sec = (z, s) if h is None else (np.minimum(h, z), np.where(z < h, s, sec))
    return h, sec


def griglia(pol, passo=40):
    import numpy as np
    from shapely import contains_xy
    x0, y0, x1, y1 = pol.bounds
    x, y = np.meshgrid(np.arange(x0 + passo / 2, x1, passo), np.arange(y0 + passo / 2, y1, passo))
    x, y = x.ravel(), y.ravel()
    q = contains_xy(pol, x, y)
    return np.column_stack([x[q], y[q]])


def altezza_vera(loc, pol, k):
    """Altezza media su tutta la superficie, per il volume. Quella di legge conta solo le parti sopra 1,80 m ed è più alta."""
    r = altezze_falda(loc, griglia(pol), k)
    return float(r[0].mean()) if r is not None else None


def altezze_muro(punti, k, distanza):
    """Altezza in mm del muro in ogni punto, dalle stanze vicine. NaN dove non è nota. Tra due stanze vale la più alta."""
    import numpy as np
    import shapely
    h, bassa = np.full(len(punti), np.nan), np.full(len(punti), np.nan)
    pt = shapely.points(punti)
    for loc, pol in contorni_stanze:
        if not loc.get("piani_falda") and not loc.get("altezza_mm"):
            continue
        q = shapely.distance(pol, pt) <= distanza
        if q.any():
            z = altezze_falda(loc, punti[q], k)[0] if loc.get("piani_falda") else np.full(int(q.sum()), float(loc["altezza_mm"]))
            h[q], bassa[q] = np.fmax(h[q], z), np.fmin(bassa[q], z)
    return h, bassa


def pareti_in_falda(mat, k, spessore, distanza=60, passo=10):
    """(metri, m2, m con altezze diverse ai due lati) di un muro ad altezza variabile. Ogni tratto conta una volta sola."""
    import numpy as np
    m = m2 = diversi = 0.0
    for g in getattr(mat, "geoms", [mat]):
        q = griglia(g, passo)
        if not len(q):
            continue
        h, bassa = altezze_muro(q, k, spessore + distanza)
        n, l = ~np.isnan(h), g.area / spessore / 1000
        m += l * n.mean()
        m2 += l * float(np.where(n, h, 0).mean()) / 1000
        diversi += l * float((n & (h - bassa > 50)).mean())
    return m, m2, diversi


def orizzontale(p, k):
    """m2 di un pavimento, soffitto o tetto sulle stanze indicate. Il tetto segue la pendenza delle falde."""
    quali = p.get("stanze")
    if not quali:
        avviso(f"{p['codice']}: indicare in quali stanze si trova (\"stanze\": \"tutte\" oppure un elenco)")
        return None
    scelti = [(l, g) for l, g in contorni_stanze if quali == "tutte" or l["nome"] in quali]
    mancano = [] if quali == "tutte" else [n for n in quali if n not in {l["nome"] for l, _ in scelti}]
    if mancano or not scelti:
        avviso(f"{p['codice']}: stanze non trovate: {', '.join(mancano) or 'tutte'}")
        return None
    tot, piane = 0.0, []
    for l, g in scelti:
        f = 1.0
        if p.get("tipo") == "copertura":
            if p.get("pendenza_percento") is not None:
                f = math.hypot(1, p["pendenza_percento"] / 100)
            else:
                r = altezze_falda(l, griglia(g), k)
                if r is None and not l.get("altezza_mm"):
                    piane.append(l["nome"])
                elif r is not None:
                    f = float(r[1].mean())
        tot += g.area / 1e6 * f
    if piane:
        avviso(f"{p['codice']}: pendenza non indicata in {', '.join(piane)}, contata la superficie in pianta")
    avviso(f"{p['codice']}: contate solo le stanze indicate, senza muri, soglie, sporgenze e sovrapposizioni")
    return tot


def demolizioni(prima, doc, k, reg, righe):
    """Muri presenti prima e assenti dopo. Il volume si calcola solo se il vuoto corrisponde a un'apertura dichiarata."""
    print("\nDEMOLIZIONI")
    trovate = 0
    for lay in dict.fromkeys(s["layer"] for p in reg["pacchetti"] for s in p["strati"] if s.get("layer") and not p.get("demolito")):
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
        print("  nessun'altra trovata sui layer dei pacchetti")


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
    # Le stanze per i controlli di legge e quelle per le quantità possono essere diverse, per esempio in un sottotetto.
    conf = reg.get("locali_quantita") or reg.get("locali")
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
        contorni_stanze.append((l, t[0]))
        media = None if h else altezza_vera(l, t[0], k)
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


def divisi_per_colore(reg):
    """Strati indicati come "layer#colore": quei layer si leggono divisi per colore."""
    C.PER_COLORE.update(s["layer"].rsplit("#", 1)[0].lower() for p in reg["pacchetti"] for s in p["strati"] if "#" in str(s.get("layer") or ""))


def computo(doc, k, reg, perim, prima=None):
    righe = []
    print("\nCOMPUTO")
    decl = reg.get("aperture", [])
    for p in reg["pacchetti"]:
        if p.get("tipo") not in ("parete", "tramezzo"):
            sup = orizzontale(p, k) if p.get("tipo") in ("pavimento", "copertura", "soffitto", "solaio") else avviso(f"{p['codice']}: tipo '{p.get('tipo')}' non computato")
            for s in p["strati"] if sup else []:
                if re.search(r"\baria\b|intercapedine", s["nome"], re.I) or (p.get("computa") and s["nome"] not in p["computa"]):
                    continue
                sp = s.get("spessore_mm")
                righe.append((p["codice"], s["nome"], sp, None, sup, sup * sp / 1000 if sp else None, s.get("fonte") or "", "misurato"))
            continue
        if p.get("esistente") and not p.get("demolito") and p.get("altezza_mm") is None:
            continue  # muro che resta com'è: niente da computare
        if p.get("demolito") and not prima:
            avviso(f"{p['codice']}: è un muro da demolire, serve il disegno dello stato di fatto (--prima)")
            continue
        h, mis = p.get("altezza_mm"), []
        for s in p["strati"]:
            if s.get("layer") and s.get("spessore_mm"):
                m = materiale(prima if p.get("demolito") else doc, k, s["layer"])
                if p.get("demolito"):
                    # Conta solo ciò che nel progetto non c'è più.
                    m = m.difference(materiale(doc, k, s["layer"]).buffer(2, join_style=2))
                if not m.is_empty:
                    mis.append((s, m))
        if not mis:
            avviso(f"{p['codice']}: quantità non calcolate, gli strati non sono disegnati con contorni chiusi")
            continue
        s0, m0 = max(mis, key=lambda q: q[0]["spessore_mm"])
        v = vani(m0, spessore_reale(m0) or s0["spessore_mm"])
        d = [a for a in decl if a.get("pacchetto") == p["codice"]]
        trov = sorted(round(x) for x, _ in v)
        dich = sorted(a["larghezza_mm"] for a in d for _ in range(a.get("quantita", 1)))
        combac = len(trov) == len(dich) and all(abs(x - y) <= 20 for x, y in zip(trov, dich))
        print(f"  {p['codice']}: vani misurati nel disegno: {', '.join(f'{x/1000:.2f} m' for x in trov) or 'nessuno'}")
        if h is None:
            t = spessore_reale(m0) or s0["spessore_mm"]
            m, m2, diversi = pareti_in_falda(m0, k, t)
            if not m:
                avviso(f"{p['codice']}: altezza non indicata, quantità non calcolate")
                continue
            tutta = m0.area / t / 1000
            if combac and v:
                # Sopra e sotto l'apertura il muro arriva all'altezza che ha in quel punto.
                import numpy as np
                resto = sorted(d, key=lambda a: a["larghezza_mm"])
                resto = [a for a in resto for _ in range(a.get("quantita", 1))]
                for (largo, centro), a in zip(sorted(v), resto):
                    hv = altezze_muro(np.array([centro], float), k, t + 60)[0][0]
                    m2 += 0 if np.isnan(hv) else a["larghezza_mm"] * max(0, hv - a["altezza_mm"]) / 1e6
            avviso(f"{p['codice']}: altezza variabile. Calcolati {m:.1f} m di parete su circa {tutta:.1f}, dove l'altezza è nota" + ("" if combac else "; parti sopra e sotto finestre e porte escluse"))
            if diversi > 0.2:
                avviso(f"{p['codice']}: per {diversi:.1f} m le stanze ai due lati hanno altezze diverse; contata la più alta. Se il muro si ferma al controsoffitto la quantità è minore")
            for s in p["strati"]:
                sp = t if s is s0 else s.get("spessore_mm")
                if sp and not (p.get("computa") and s["nome"] not in p["computa"]):
                    righe.append((p["codice"], s["nome"], sp, m, m2, m2 * sp / 1000, s.get("fonte") or "", "misurato" if s is s0 else f"stimato su {s0['nome']}"))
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
    # Con altezze variabili o zone di comodo il perimetro per l'altezza non è la superficie delle pareti.
    if perim and not reg.get("locali_quantita") and not any(l.get("piani_falda") for l, _ in contorni_stanze):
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
    avvisi.clear(), stanze.clear(), totali.clear(), contorni_stanze.clear()
    divisi_per_colore(reg)
    with contextlib.redirect_stdout(io.StringIO()):
        muri = [materiale(doc, k, x) for x in dict.fromkeys(s["layer"] for p in reg["pacchetti"] for s in p["strati"] if s.get("layer"))]
        avvisi.clear()
        perim = superfici(doc, k, reg, muri)
        righe, _ = computo(doc, k, reg, perim, prima)
    return {"stanze": list(stanze), "zone": [(l["nome"], list(g.exterior.coords)) for l, g in contorni_stanze], "righe": righe, "avvisi": list(dict.fromkeys(avvisi)), "catastale": totali.get("catastale")}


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
    divisi_per_colore(reg)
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
