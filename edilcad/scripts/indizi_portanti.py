#!/usr/bin/env python3
"""Indizi su quali muri e pilastri potrebbero essere portanti, confrontando più piani. NON è una verifica strutturale.

    python3 indizi_portanti.py piani.json --pdf indizi.pdf

piani.json:
{"titolo": "...", "struttura": "cemento armato" | "muratura" | null, "fonte_struttura": "documento",
 "piani": [{"nome": "Secondo", "file": "a.dxf", "unita": "cm", "zona": [x0, y0, x1, y1], "layer": ["muri"]},
           {"nome": "Sottotetto", "file": "a.dxf", ..., "sposta": [dx, dy]}]}

Il primo piano è quello esaminato. "sposta" (unità del disegno) porta un piano sopra il primo; se manca viene stimato.
Uscite possibili: indizi forti, medi, deboli. Mai "non portante": lo può dire solo un tecnico.
"""
import argparse
import json
import math
import os
import re
import sys

import controlla_dxf as C

FORTE, MEDIO, DEBOLE = "FORTI", "MEDI", "DEBOLI"
TINTE = {FORTE: "#c00000", MEDIO: "#e08000", DEBOLE: "#8a8f98"}
APERTI = {}
TOLLERANZA = 200  # mm: i piani si sovrappongono sempre con un po' di errore


def ingombri_piano(p, base):
    import ezdxf
    f = os.path.join(base, p["file"])
    if f not in APERTI:
        APERTI[f] = ezdxf.readfile(C.in_dxf(f))
    doc = APERTI[f]
    k = C.scala(doc, p.get("unita"))
    if k is None or not p.get("unita") and C.unita_probabile(doc, k):
        sys.exit(f"{p['nome']}: indicare \"unita\" (mm, cm o m) dopo aver verificato una quota")
    C.ZONE.pop(id(doc), None)
    if p.get("zona"):
        C.ZONE[id(doc)] = C.riquadro(p["zona"])
    lay = {x.lower() for x in p.get("layer") or []}
    scegli = (lambda n: n in lay) if lay else (lambda n: re.search(r"mur[oi]|wall|parete|pareti|tramezz|pilas|colonn|strutt|setto", n))
    pezzi = [q for v in C.ingombri(doc, k, scegli).values() for q in v]
    if not pezzi:
        sys.exit(f"{p['nome']}: nessun muro trovato, controllare layer e zona")
    return doc, k, pezzi


def sovrapponi(a, b):
    """Spostamento in mm che porta b su a con la massima area in comune, e quota di area comune."""
    import numpy as np
    from PIL import Image, ImageDraw
    passo = 50
    ba, bb = a.bounds, b.bounds
    lato = max(ba[2] - ba[0], ba[3] - ba[1], bb[2] - bb[0], bb[3] - bb[1]) / passo
    n = 2 ** math.ceil(math.log2(2 * lato + 2))
    if n > 4096:
        sys.exit("piani troppo grandi per l'allineamento automatico: indicare \"sposta\"")

    def quadro(u, o):
        im = Image.new("L", (n, n))
        d = ImageDraw.Draw(im)
        for g in getattr(u, "geoms", [u]):
            d.polygon([((x - o[0]) / passo, (y - o[1]) / passo) for x, y in g.exterior.coords], fill=1)
            for h in g.interiors:
                d.polygon([((x - o[0]) / passo, (y - o[1]) / passo) for x, y in h.coords], fill=0)
        return np.array(im, float)
    qa, qb = quadro(a, ba), quadro(b, bb)
    c = np.fft.ifft2(np.fft.fft2(qa) * np.conj(np.fft.fft2(qb))).real
    y, x = np.unravel_index(c.argmax(), c.shape)
    sx, sy = (int(v) - n if v >= n // 2 else int(v) for v in (x, y))
    return ba[0] - bb[0] + sx * passo, ba[1] - bb[1] + sy * passo, float(c.max() / min(qa.sum(), qb.sum()))


def pezzi_distinti(pezzi):
    """Riunisce i rettangoli in pilastri e tratti di muro: [(tipo, poligono, spessore, lunghezza)]."""
    from shapely.ops import unary_union
    def lati(g):
        v = list(g.minimum_rotated_rectangle.exterior.coords)
        return sorted((math.dist(v[0], v[1]), math.dist(v[1], v[2])))
    pil, dirz = [], {}
    for g, d in pezzi:
        s, l = lati(g)
        if s >= 149 and l <= 1000 and l <= 1.6 * s and g.area > 0.8 * s * l:
            pil.append(g)
            continue
        v = list(g.minimum_rotated_rectangle.exterior.coords)
        i = 0 if math.dist(v[0], v[1]) >= math.dist(v[1], v[2]) else 1
        ang = math.degrees(math.atan2(v[i + 1][1] - v[i][1], v[i + 1][0] - v[i][0])) % 180
        dirz.setdefault((round(ang / 5) % 36, 0 if d < 149.5 else 1), []).append(g)
    out = []
    u = unary_union(pil) if pil else None
    # Un pilastro vero è un blocco tozzo anche dopo aver unito i pezzi: gli incroci tra muri non lo sono.
    grosso = unary_union([g for (_, t), v in dirz.items() if t for g in v]) if dirz else None
    for g in (getattr(u, "geoms", [u]) if u is not None else []):
        s, l = lati(g)
        if l <= 1000 and l <= 1.6 * s and (grosso is None or g.intersection(grosso).area < 0.3 * g.area):
            # Attaccato a un muro spesso può essere uno spigolo o una spalletta; sotto 20 cm, una canna o un cavedio.
            attaccato = grosso is not None and g.distance(grosso) < 350  # negli angoli i pezzi di muro non si toccano
            out.append(("canna o cavedio" if s < 199 else "blocco" if attaccato else "pilastro", g, s, l))
        else:
            dirz.setdefault((0, 1), []).append(g)
    for v in dirz.values():
        w = unary_union(v).buffer(2, join_style=2).buffer(-2, join_style=2)
        for g in getattr(w, "geoms", [w]):
            s, l = lati(g)
            sp = min(s, 2 * g.area / g.length) if g.length else s
            if l >= 300:
                out.append(("muro", g, max(sp, min(s, sp * 1.15)), l))
    return out


def giudizio(tipo, spessore, quota, struttura):
    """(livello, motivi). quota = parte dell'elemento che si ritrova negli altri piani."""
    m, telaio = [], struttura == "cemento armato"
    sopra = quota >= 0.6
    if tipo == "canna o cavedio":
        return MEDIO, ["blocco piccolo: forse una canna fumaria o un cavedio, può servire altri alloggi"]
    if tipo == "blocco":
        m.append("attaccato a un muro spesso: può essere un pilastro, uno spigolo o una spalletta")
        if sopra:
            m.append("si ritrova negli altri piani")
        return MEDIO, m
    if tipo == "pilastro":
        m.append("blocco isolato con la forma di un pilastro")
        if sopra:
            m.append("si ritrova nello stesso punto negli altri piani")
        if telaio:
            m.append("l'edificio ha una struttura in cemento armato")
        return (FORTE if sopra or telaio else MEDIO), m
    cm = spessore / 10
    m.append(f"spesso circa {cm:.0f} cm")
    m.append(f"si ritrova per il {quota:.0%} negli altri piani")
    if spessore >= 199:
        if struttura == "muratura":
            return (FORTE if sopra else MEDIO), m
        if telaio:
            m.append("con telaio in cemento armato può essere una chiusura, ma può nascondere pilastri e travi")
        return MEDIO, m
    if spessore >= 149:
        return (MEDIO if sopra else DEBOLE), m
    if sopra:
        m.append("è sottile, ma allineato: può comunque portare carico")
        return (MEDIO if struttura == "muratura" else DEBOLE), m
    return DEBOLE, m


def analizza(conf, base):
    from shapely.affinity import translate
    from shapely.ops import unary_union
    piani = conf["piani"]
    if len(piani) < 2:
        sys.exit("servono almeno due piani")
    doc, k, pezzi = ingombri_piano(piani[0], base)
    rif, altri = unary_union([g for g, _ in pezzi]).buffer(0), []
    for p in piani[1:]:
        _, kp, q = ingombri_piano(p, base)
        u = unary_union([g for g, _ in q]).buffer(0)
        if p.get("sposta"):
            dx, dy = (v * kp for v in p["sposta"])
            com = rif.intersection(translate(u, dx, dy)).area / min(rif.area, u.area)
        else:
            dx, dy, com = sovrapponi(rif, u)
        print(f"{p['nome']}: spostamento {dx / kp:.1f}, {dy / kp:.1f} unità, muri in comune {com:.0%}" + ("  ATTENZIONE: controllare a vista l'allineamento" if com < 0.5 else ""))
        altri.append((p["nome"], translate(u, dx, dy)))
    esiti = []
    # Ogni piano allarga la ricerca: basta che l'elemento si ritrovi in uno.
    for tipo, g, s, l in pezzi_distinti(pezzi):
        quota = max(g.intersection(u.buffer(TOLLERANZA)).area / g.area for _, u in altri)
        liv, motivi = giudizio(tipo, s, quota, conf.get("struttura"))
        esiti.append((liv, tipo, g, s, l, motivi))
    ordine = [FORTE, MEDIO, DEBOLE]
    esiti.sort(key=lambda e: (ordine.index(e[0]), ["pilastro", "blocco", "canna o cavedio", "muro"].index(e[1]), -e[2].area))
    # Più piani possono stare nello stesso file: per il disegno torna il riquadro del primo.
    C.ZONE.pop(id(doc), None)
    if piani[0].get("zona"):
        C.ZONE[id(doc)] = C.riquadro(piani[0]["zona"])
    return doc, k, esiti, altri


def pdf(conf, doc, k, esiti, altri, percorso):
    import textwrap
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig = plt.figure(figsize=(16.54, 11.69))
    ax = fig.add_axes([0.02, 0.06, 0.64, 0.84])
    C.disegna_pianta(doc, ax)
    fig.set_size_inches(16.54, 11.69)
    for _, u in altri:
        for g in getattr(u, "geoms", [u]):
            ax.plot(*[[v / k for v in c] for c in g.exterior.xy], color="#2060c0", lw=0.8, ls=":", zorder=8e5)
    numerati = [e for e in esiti if e[0] != DEBOLE][:13]
    for liv, tipo, g, *_ in esiti:
        ax.fill(*[[v / k for v in c] for c in g.exterior.xy], color=TINTE[liv], alpha=0.55, zorder=9e5)
    for n, (liv, _, g, *_) in enumerate(numerati, 1):
        c = g.representative_point()
        ax.text(c.x / k, c.y / k, str(n), fontsize=10, weight="bold", color="white", ha="center", va="center", zorder=1e6,
                bbox={"boxstyle": "circle,pad=0.25", "fc": TINTE[liv], "ec": "white"})
    fig.text(0.02, 0.95, conf.get("titolo") or "Indizi sui muri portanti", fontsize=19, weight="bold")
    fig.text(0.02, 0.922, "Rosso: indizi forti. Arancio: indizi medi. Grigio: indizi deboli, NON vuol dire non portante. Puntinato blu: altri piani. Muri rimasti bianchi: non analizzati.", fontsize=11)
    stato = {"y": 0.90}

    def scrivi(testo, corpo=10, **stile):
        righe = textwrap.wrap(testo, int(660 / corpo))
        fig.text(0.68, stato["y"], "\n".join(righe), fontsize=corpo, va="top", linespacing=1.3, **stile)
        stato["y"] -= len(righe) * 0.00172 * corpo + 0.009
    if conf.get("struttura"):
        scrivi(f"Struttura: {conf['struttura']} ({conf.get('fonte_struttura') or 'fonte non indicata'}).", weight="bold")
    misura = lambda v: f"{v:.1f}".replace(".", ",")
    for n, (liv, tipo, g, s, l, motivi) in enumerate(numerati, 1):
        if tipo != "muro":
            scrivi(f"{n}. {tipo.capitalize()} {s / 10:.0f} x {l / 10:.0f} cm, indizi {liv}: {'; '.join(motivi)}.")
    muri = [(n, e) for n, e in enumerate(numerati, 1) if e[1] == "muro"]
    if muri:
        scrivi("Muri", weight="bold")
        for n, (liv, _, g, s, l, motivi) in muri:
            scrivi(f"{n}. {misura(l / 1000)} m, {motivi[0]}, indizi {liv}; {motivi[1]}.")
        if conf.get("struttura") == "cemento armato":
            scrivi("Con un telaio in cemento armato un muro spesso può essere solo una chiusura, ma può nascondere pilastri e travi.", style="italic")
    if len([e for e in esiti if e[0] != DEBOLE]) > len(numerati):
        scrivi("Altri tratti arancio non numerati: vedere l'elenco completo a schermo.", style="italic")
    fig.text(0.02, 0.02, "Indizi ricavati dai disegni, non una verifica. Nessun muro è da considerare \"non portante\" finché non lo dichiara un tecnico. Travi e cordoli non si vedono.", fontsize=9, weight="bold")
    fig.savefig(percorso)
    plt.close(fig)


def main():
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("piani")
    a.add_argument("--pdf")
    o = a.parse_args()
    with open(o.piani) as f:
        conf = json.load(f)
    doc, k, esiti, altri = analizza(conf, os.path.dirname(os.path.abspath(o.piani)))
    for liv, tipo, g, s, l, motivi in esiti:
        c = g.representative_point()
        print(f"{liv:7} {tipo} {s:.0f} x {l:.0f} mm, vicino a ({c.x / k:.1f}, {c.y / k:.1f}): {'; '.join(motivi)}")
    print("Solo indizi: DEBOLI non significa non portante. Decide un tecnico abilitato.")
    if o.pdf:
        pdf(conf, doc, k, esiti, altri, o.pdf)


if __name__ == "__main__":
    main()
