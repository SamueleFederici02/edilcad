#!/usr/bin/env python3
"""Controlli che guardano come i muri stanno insieme, non solo quanto sono spessi. Usati da controlla_dxf.py.

- isolante che manca lungo un tratto di muro
- muro che si ferma a pochi centimetri da un altro
- muro disegnato due volte o sovrapposto
- facce quasi parallele: muro più largo da una parte
- finestra dichiarata con una larghezza che nel disegno non c'è
Restituisce avvisi: sono punti da guardare, non errori certi.
"""
import math
import os
import sys
from collections import Counter

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import quantita as Q
from quantita import unary_union
from shapely.geometry import LineString, Point, Polygon
from shapely.strtree import STRtree


def parti(g):
    return [p for p in getattr(g, "geoms", [g]) if not p.is_empty and p.geom_type == "Polygon"]


def lati(pol, minimo=0):
    """Lati di un poligono con la normale verso l'esterno: (a, b, lunghezza, nx, ny)."""
    for an, segno in [(pol.exterior, 1)] + [(i, -1) for i in pol.interiors]:
        c = list(an.simplify(0.5).coords)
        s = segno if an.is_ccw else -segno
        for a, b in zip(c, c[1:]):
            l = math.dist(a, b)
            if l > minimo:
                yield a, b, l, s * (b[1] - a[1]) / l, -s * (b[0] - a[0]) / l


def doppi(poligoni):
    """Coppie di contorni dello stesso layer che si coprono per più di metà."""
    fuori = []
    strisce = [p for p in poligoni if p.area > 2e4 and 2 * p.area / p.length < 1000]
    albero = STRtree(strisce) if strisce else None
    for i, p in enumerate(strisce):
        for j in albero.query(p):
            if j > i:
                c = p.intersection(strisce[j])
                if c.area > 0.5 * min(p.area, strisce[j].area):
                    fuori.append((c.representative_point(), c.area))
    return fuori


def staccati(muri, tutto, spessori):
    """Testate di muro con un vuoto di 2-35 cm davanti, prima di un altro muro."""
    fuori = []
    for p in parti(muri):
        for a, b, l, nx, ny in lati(p):
            if not any(abs(l - t) <= 5 for t in spessori):
                continue
            # È una testata solo se dietro c'è il muro, lungo almeno una volta e mezza lo spessore.
            m = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
            if not all(p.buffer(1).contains(Point(m[0] - nx * d, m[1] - ny * d)) for d in (l * .5, l * 1.5)):
                continue
            # Il vuoto deve esserci su tutta la larghezza e finire contro qualcosa.
            vuoti = []
            for q in ((a[0] * .85 + b[0] * .15, a[1] * .85 + b[1] * .15), m, (a[0] * .15 + b[0] * .85, a[1] * .15 + b[1] * .85)):
                raggio = LineString([(q[0] + nx, q[1] + ny), (q[0] + nx * 350, q[1] + ny * 350)]).intersection(tutto)
                vuoti.append(None if raggio.is_empty else Point(q).distance(raggio))
            if all(v is not None and v >= 20 for v in vuoti) and max(vuoti) - min(vuoti) < 30:
                fuori.append((m[0] + nx * vuoti[1] / 2, m[1] + ny * vuoti[1] / 2, vuoti[1]))
    unici = []
    for f in fuori:
        if all(math.dist(f[:2], u[:2]) > 100 for u in unici):
            unici.append(f)
    return unici


def scoperti(muro, isolante, spessore, passo=50, minimo=500):
    """Tratti di muro di almeno 50 cm senza isolante né da una parte né dall'altra."""
    from shapely import contains_xy
    import numpy as np
    fuori, coperti, visti = [], 0.0, 0.0
    iso = isolante.buffer(1)
    for p in parti(muro):
        for a, b, l, nx, ny in lati(p, minimo):
            n = max(1, int(l // passo))
            t = (np.arange(n) + .5) / n
            x, y = a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t
            # Solo dove la faccia opposta è alla distanza giusta: esclude pilastri, testate e incroci.
            muro_qui = contains_xy(p, x - nx * spessore * .5, y - ny * spessore * .5) & ~contains_xy(p, x - nx * (spessore + 15), y - ny * (spessore + 15))
            c = np.zeros(n, bool)
            # Si cerca lungo tutta la perpendicolare: il muro può essere disegnato con uno spessore sbagliato.
            for d in range(-40, int(spessore) + 80, 20):
                c |= contains_xy(iso, x - nx * d, y - ny * d)
            visti += muro_qui.sum() * l / n
            coperti += (muro_qui & c).sum() * l / n
            i = 0
            while i < n:
                if muro_qui[i] and not c[i]:
                    j = i
                    while j + 1 < n and muro_qui[j + 1] and not c[j + 1]:
                        j += 1
                    if (j - i + 1) * l / n >= minimo:
                        q = (i + j + 1) / 2 / n
                        # Il punto a metà spessore è lo stesso visto dalle due facce.
                        fuori.append((a[0] + (b[0] - a[0]) * q - nx * spessore / 2, a[1] + (b[1] - a[1]) * q - ny * spessore / 2, (j - i + 1) * l / n))
                    i = j
                i += 1
    unici = []
    for f in sorted(fuori, key=lambda f: -f[2]):
        if all(math.dist(f[:2], u[:2]) > u[2] / 2 for u in unici):
            unici.append(f)
    return unici, coperti / visti if visti else 0.0


def storti(muro, massimo=600):
    """Muri con due facce quasi parallele (tra 0,15 e 4 gradi): (punto, spessore minimo, spessore massimo, lunghezza)."""
    fuori = []
    for p in parti(muro):
        L = list(lati(p, 700))
        for i, (a, b, l, nx, ny) in enumerate(L):
            for c, d, l2, mx, my in L[i + 1:]:
                ang = math.degrees(math.acos(max(-1, min(1, -(nx * mx + ny * my)))))
                if not 0.15 < ang < 4:
                    continue
                # Distanza dell'altra faccia agli estremi del tratto comune, dentro il muro.
                s = [((q[0] - a[0]) * (b[0] - a[0]) + (q[1] - a[1]) * (b[1] - a[1])) / l for q in (c, d)]
                e = [-((q[0] - a[0]) * nx + (q[1] - a[1]) * ny) for q in (c, d)]
                lo, hi = max(0, min(s)), min(l, max(s))
                if hi - lo < 700 or abs(s[1] - s[0]) < 1:
                    continue
                sp = sorted(e[0] + (e[1] - e[0]) * (v - s[0]) / (s[1] - s[0]) for v in (lo, hi))
                mezzo = (lo + hi) / 2
                pt = (a[0] + (b[0] - a[0]) * mezzo / l - nx * sum(sp) / 4, a[1] + (b[1] - a[1]) * mezzo / l - ny * sum(sp) / 4)
                if sp[0] > 20 and sp[1] < massimo and sp[1] - sp[0] >= 8 and p.buffer(1).contains(Point(pt)):
                    fuori.append((pt, sp[0], sp[1], hi - lo))
    return fuori


def linee_sciolte(doc, k, layer):
    """Segmenti in mm dei muri disegnati con LINE singole, per layer."""
    nomi, fuori = {l.lower(): l for l in layer}, {}
    for lay, e in Q.C.espandi(doc.modelspace()):
        if e.dxftype() == "LINE" and lay.lower() in nomi:
            a, b = e.dxf.start, e.dxf.end
            fuori.setdefault(nomi[lay.lower()], []).append((a.x * k, a.y * k, b.x * k, b.y * k))
    return fuori


def storti_linee(segs, spessori):
    """Come storti(), per muri a linee sciolte: solo tra lati lunghi rimasti senza una faccia parallela."""
    if not segs:
        return []
    soli = [s for s in segs if math.dist(s[:2], s[2:]) > 700]
    mis = {(round(x), round(y)): d for d, x, y, _ in Q.C.misura_segmenti(segs, 1)}
    soli = [s for s in soli if (mis.get((round((s[0] + s[2]) / 2), round((s[1] + s[3]) / 2))) or 1e9) > 2 * max(spessori)]
    fuori = []
    for i, s in enumerate(soli):
        l = math.dist(s[:2], s[2:])
        ux, uy = (s[2] - s[0]) / l, (s[3] - s[1]) / l
        for t in soli[i + 1:]:
            l2 = math.dist(t[:2], t[2:])
            ang = math.degrees(math.asin(min(1, abs(ux * (t[3] - t[1]) - uy * (t[2] - t[0])) / l2)))
            if not 0.15 < ang < 4:
                continue
            p = [(q[0] - s[0]) * ux + (q[1] - s[1]) * uy for q in (t[:2], t[2:])]
            e = [(q[1] - s[1]) * ux - (q[0] - s[0]) * uy for q in (t[:2], t[2:])]
            lo, hi = max(0, min(p)), min(l, max(p))
            if hi - lo < 700:
                continue
            v = [e[0] + (e[1] - e[0]) * (z - p[0]) / (p[1] - p[0]) for z in (lo, hi)]
            if v[0] * v[1] <= 0 or not 0.5 * min(spessori) < min(map(abs, v)) or max(map(abs, v)) > 2 * max(spessori):
                continue
            z, w = (lo + hi) / 2, sum(v) / 4
            fuori.append(((s[0] + ux * z - uy * w, s[1] + uy * z + ux * w), min(map(abs, v)), max(map(abs, v)), hi - lo))
    return fuori


def controlla(doc, regole, k, isolante):
    """Elenco di (testo, (x, y) in mm, tipo) con tipo "DISEGNO" o "CAPITOLATO". isolante: funzione strato -> bool."""
    pac = [p for p in regole.get("pacchetti", []) if p.get("tipo") in ("parete", "tramezzo")]
    uso = {}
    for p in pac:
        for s in p["strati"]:
            if s.get("layer") and s.get("spessore_mm"):
                uso.setdefault(s["layer"], []).append((p, s))
    if not uso:
        return []
    salvati = list(Q.avvisi)
    # Due rettangoli accostati possono avere tra loro una fessura invisibile, per gli arrotondamenti: si chiude.
    mat = {l: Q.materiale(doc, k, l).buffer(2, join_style=2).buffer(-2, join_style=2) for l in uso}
    sciolte = linee_sciolte(doc, k, uso)
    pol = {l: Q.contorni(doc, k, l)[0] for l in uso}
    Q.avvisi[:] = salvati
    fuori = []
    tutto = unary_union(list(mat.values()))
    for l, voci in uso.items():
        if mat[l].is_empty:
            continue
        nome = voci[0][1]["nome"]
        sp = [s["spessore_mm"] for _, s in voci]
        for q, area in doppi(pol[l]):
            fuori.append((f"{nome} ({l}): muro disegnato due volte o sovrapposto, {area / 1e6:.2f} m2 in comune", (q.x, q.y), "DISEGNO"))
        for q, a, b, lung in storti(mat[l]):
            fuori.append((f"{nome} ({l}): facce non parallele, spessore da {a:.0f} a {b:.0f} mm su {lung / 1000:.1f} m", q, "DISEGNO"))
        for q, a, b, lung in storti_linee(sciolte.get(l, []), sp):
            fuori.append((f"{nome} ({l}): facce non parallele, spessore da {a:.0f} a {b:.0f} mm su {lung / 1000:.1f} m", q, "DISEGNO"))
        rip = [s for s, n in Counter(tuple(sorted((tuple(round(c) for c in s[:2]), tuple(round(c) for c in s[2:])))) for s in sciolte.get(l, [])).items() if n > 1 and math.dist(*s) > 2 * max(sp)]
        if rip:
            s = max(rip, key=lambda s: math.dist(*s))
            fuori.append((f"{nome} ({l}): {len(rip)} linee di muro disegnate due volte", ((s[0][0] + s[1][0]) / 2, (s[0][1] + s[1][1]) / 2), "DISEGNO"))
        if not isolante(voci[0][1]):
            for x, y, v in staccati(mat[l], tutto, sp):
                fuori.append((f"{nome} ({l}): il muro si ferma a {v / 10:.0f} cm da un altro muro", (x, y), "DISEGNO"))
    for p in pac:
        mis = [s for s in p["strati"] if s.get("layer") in mat and s.get("spessore_mm") and not mat[s["layer"]].is_empty]
        iso = [s for s in mis if isolante(s)]
        # Se il layer del muro serve anche ad altri pacchetti non si sa quali tratti vadano isolati.
        base = [s for s in mis if not isolante(s) and len(uso[s["layer"]]) == 1]
        if not iso or not base:
            continue
        m, s = max(base, key=lambda s: s["spessore_mm"]), iso[0]
        tratti, quota = scoperti(mat[m["layer"]], mat[s["layer"]], m["spessore_mm"])
        if quota < 0.2:
            fuori.append((f"{p['codice']} {s['nome']}: disegnato solo su {quota * 100:.0f}% del muro, continuità non controllata", None, "CAPITOLATO"))
            continue
        for x, y, l in tratti:
            fuori.append((f"{p['codice']} {s['nome']}: manca isolante lungo {l / 1000:.1f} m di muro", (x, y), "CAPITOLATO"))
    # I vani si leggono sul muro, non anche sul suo isolante: sarebbero contati due volte.
    fuori += finestre(doc, regole, k, {l: v for l, v in uso.items() if not isolante(v[0][1])}, mat)
    return fuori


def finestre(doc, regole, k, uso, mat):
    """Larghezze dichiarate delle finestre contro i vani disegnati nei muri attorno alla stanza."""
    conf = regole.get("locali") or {}
    con = [l for l in conf.get("elenco", []) if l.get("finestre")]
    if not con or not conf.get("layer"):
        return []
    pol = Q.contorni(doc, k, conf["layer"])[0]
    testi = [(Point(e.dxf.insert.x * k, e.dxf.insert.y * k), (e.plain_text() if e.dxftype() == "MTEXT" else e.dxf.text).strip().lower())
             for e in doc.modelspace().query("TEXT MTEXT") if e.dxf.layer.lower() == conf["layer"].lower()]
    porte = regole.get("porte") or {}
    linee = []
    for lay, e in Q.C.espandi(doc.modelspace()):
        if e.dxftype() == "LINE" and lay.lower() in {str(porte.get(c) or "").lower() for c in ("layer_ingresso", "layer_interne")} - {""}:
            linee.append(LineString([(e.dxf.start.x * k, e.dxf.start.y * k), (e.dxf.end.x * k, e.dxf.end.y * k)]))
    vani = []
    for l, voci in uso.items():
        for t in {s["spessore_mm"] for p, s in voci if p.get("tipo") == "parete"}:
            for largo, c in Q.vani(mat[l], t):
                # Basta che la porta stia nel vano: se la sua luce è sbagliata lo dice un altro controllo.
                if not any(x.distance(Point(c)) < t + 150 and x.length < largo + 150 for x in linee):
                    vani.append((largo, Point(c)))
    fuori = []
    for loc in con:
        if loc.get("punto"):
            q = [p for p in pol if p.contains(Point(loc["punto"][0] * k, loc["punto"][1] * k))]
        else:
            q = [p for p in pol if any(n == loc["nome"].lower() and p.contains(t) for t, n in testi)]
        if len(q) != 1:
            continue
        vicini = sorted(v for v, c in vani if q[0].distance(c) < 700)
        # Un vano per ogni finestra: solo allora il confronto è affidabile.
        dich = sorted(f["larghezza_mm"] for f in loc["finestre"] if f.get("larghezza_mm"))
        # Con un vano in più, per esempio un passaggio allargato, si cercano comunque quelli dichiarati.
        liberi, persi = list(vicini), []
        for d in dich:
            v = min(liberi, key=lambda v: abs(v - d), default=None)
            if v is not None and abs(v - d) <= 30:
                liberi.remove(v)
            else:
                persi.append(d)
        if persi and len(vicini) >= len(dich):
            c = q[0].representative_point()
            fuori.append((f"{loc['nome']}: finestre dichiarate larghe {', '.join(f'{x / 10:g}' for x in dich)} cm, nel disegno i vani sono {', '.join(f'{x / 10:.0f}' for x in vicini)} cm", (c.x, c.y), "DISEGNO"))
    return fuori
