#!/usr/bin/env python3
"""Pianta delle altezze e sezioni, solo per stanze ad altezza variabile (sottotetti, tetti a vista, soffitti inclinati).

    python3 sezioni.py disegno.dxf regole.json --pdf sezioni.pdf --dxf sezioni.dxf [--unita cm] [--zona X0 Y0 X1 Y1]

Con altezze tutte fisse non produce nulla: una sezione non direbbe niente in più della quota scritta.
Le linee di sezione si scelgono da sole (dalla stanza con meno margine, lungo le sue falde) o si scrivono nelle regole:
"sezioni": {"linee": [{"nome": "A-A", "da": [x, y], "a": [x, y]}], "muri": ["layer", "layer#colore"]}, in unità del disegno.
Disegna ciò che è dichiarato: ciò che manca resta fuori ed è scritto nelle note."""
import argparse, json, math, os, sys
from collections import Counter
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import controlla_dxf as C
import quantita as Q

PASSO = 5
FASCE = [(0, 1800, "#c9c9c9", "sotto 1,80"), (1800, 2200, "#f6c28b", "da 1,80 a 2,20"), (2200, 2400, "#fbe7a1", "da 2,20 a 2,40"),
         (2400, 2700, "#cfe8b5", "da 2,40 a 2,70"), (2700, 1e9, "#8fcb8f", "2,70 e oltre")]
COLORI = [("isol", "#e0c069"), ("cartongesso", "#d9d9d9"), ("aria", "#ffffff"), ("solaio", "#b9b2a8"), ("solett", "#b9b2a8"), ("", "#a8a29a")]


def variabili(regole):
    """Le stanze ad altezza variabile dichiarate. Vuoto: le sezioni non servono."""
    voci = ((regole.get("locali") or {}).get("elenco") or []) + ((regole.get("locali_quantita") or {}).get("elenco") or [])
    return [l for l in voci if l.get("piani_falda")]


def numero(v, n=2):
    return f"{v:.{n}f}".replace(".", ",")


class Casa:
    """Stanze, muri e tetto letti una volta sola, in mm."""

    def __init__(self, doc, regole, k):
        from shapely.geometry import Point
        from shapely.ops import unary_union
        self.regole, self.k, self.note = regole, k, []
        salvati, per_col = list(Q.avvisi), set(C.PER_COLORE)
        conf = regole.get("sezioni") or {}
        nomi = [s["layer"] for p in regole["pacchetti"] if not p.get("demolito") for s in p["strati"] if s.get("layer")] + list(conf.get("muri") or [])
        C.PER_COLORE.update(n.rsplit("#", 1)[0].lower() for n in nomi if "#" in n)
        try:
            self.muri = {}
            extra = set(conf.get("muri") or [])
            for n in dict.fromkeys(nomi):
                # I layer indicati per le sezioni sono spesso solo riempimenti, mescolati ad altre linee.
                pieni = Q.campiture(doc, k, n) if n in extra else []
                m = unary_union([p.buffer(0) for p in pieni]) if pieni else Q.materiale(doc, k, n)
                if not m.is_empty:
                    self.muri[n] = m
            isol = {s["layer"] for p in regole["pacchetti"] for s in p["strati"] if s.get("layer") and C.isolante(s)}
            self.isolanti = {n for n in self.muri if n in isol}
            self.stanze = self._stanze(doc, "locali", Point)
            # Le zone delle quantità coprono tutto, anche ciò che non è abitabile: valgono per il profilo.
            zone = self._stanze(doc, "locali_quantita", Point) if regole.get("locali_quantita") else []
            propri = {l["nome"].lower(): l for l, _ in self.stanze}
            for l, _ in zone:
                if l["nome"].lower() in propri and "da_togliere_mm" in propri[l["nome"].lower()]:
                    l.setdefault("da_togliere_mm", propri[l["nome"].lower()]["da_togliere_mm"])
            self.zone = zone or self.stanze
        finally:
            C.PER_COLORE.clear(); C.PER_COLORE.update(per_col)
            Q.avvisi[:] = salvati
        senza = [l["nome"] for l, _ in self.zone if not l.get("piani_falda") and l.get("altezza_mm") is None]
        if senza:
            self.note.append("Altezza non indicata, non disegnate: " + ", ".join(senza))
        # Riempimenti lontani dalle stanze: arredi, impianti, terrazzi.
        vicino = unary_union([p for _, p in self.zone]).buffer(700)
        self.muri = {n: q for n, q in ((n, unary_union([g for g in getattr(m, "geoms", [m]) if g.intersects(vicino)])) for n, m in self.muri.items()) if not q.is_empty}
        self.tutto = unary_union([p for _, p in self.zone] + list(self.muri.values()))
        self.vani = self._vani()

    def _stanze(self, doc, chiave, Point):
        conf = self.regole.get(chiave) or {}
        if not conf.get("layer"):
            return []
        k, pol = self.k, Q.contorni(doc, self.k, conf["layer"])[0]
        testi = [(Point(e.dxf.insert.x * k, e.dxf.insert.y * k), (e.plain_text() if e.dxftype() == "MTEXT" else e.dxf.text).strip().lower())
                 for e in doc.modelspace().query("TEXT MTEXT") if e.dxf.layer.lower() == conf["layer"].lower()]
        fuori = []
        for loc in conf["elenco"]:
            if loc.get("punto"):
                q = [p for p in pol if p.contains(Point(loc["punto"][0] * k, loc["punto"][1] * k))]
            else:
                q = [p for p in pol if any(n == loc["nome"].lower() and p.contains(t) for t, n in testi)]
            if len(q) == 1:
                fuori.append((dict(loc), q[0]))
            else:
                self.note.append(f"{loc['nome']}: contorno non trovato")
        return fuori

    def _vani(self):
        """Aperture nei muri con l'altezza dichiarata: (centro, larghezza, davanzale, altezza)."""
        dich = [(f.get("larghezza_mm"), f.get("davanzale_mm"), f.get("altezza_mm"), p) for l, p in self.stanze for f in l.get("finestre") or []]
        porte = [(a.get("larghezza_mm"), 0, a.get("altezza_mm")) for a in self.regole.get("aperture") or []]
        from shapely.geometry import Point
        fuori = []
        for m in self.muri.values():
            t = Q.spessore_reale(m)
            for largo, c in Q.vani(m, t) if t else []:
                # Un vano tra due stanze è una porta interna, non una finestra della stanza accanto.
                interno = sum(p.distance(Point(c)) < 450 for _, p in self.zone) > 1
                q = [d for d in dich if not interno and d[0] and abs(d[0] - largo) <= 60 and d[3].distance(Point(c)) < 900] or [d for d in porte if d[0] and abs(d[0] - largo) <= 60]
                fuori.append((c, largo, *(q[0][1:3] if q else (None, None))))
        return fuori

    def meno(self, loc):
        return loc.get("da_togliere_mm", (self.regole.get("altezze") or {}).get("da_togliere_mm")) or 0

    def soffitto(self, loc, punti, sopra=0.0):
        """Altezza finita sotto il soffitto, o la superficie parallela `sopra` mm più in alto, misurati in perpendicolo alla falda."""
        import numpy as np
        d = self.meno(loc)
        if not loc.get("piani_falda"):
            return np.full(len(punti), (loc.get("altezza_mm") or np.nan) - d + sopra, float)
        h = np.full(len(punti), np.inf)
        for f in loc["piani_falda"]:
            (ax, ay), (bx, by) = [[c * self.k for c in f[q]["punto"]] for q in ("alta", "bassa")]
            l2 = (bx - ax) ** 2 + (by - ay) ** 2
            t = ((punti[:, 0] - ax) * (bx - ax) + (punti[:, 1] - ay) * (by - ay)) / l2
            dh = f["alta"]["h_mm"] - f["bassa"]["h_mm"]
            # Oltre il punto alto la falda diventa piana: è un piano in più, non un taglio.
            h = np.minimum(h, np.minimum(f["alta"]["h_mm"] - dh * t + sopra * math.hypot(1, dh / math.sqrt(l2)), f["alta"]["h_mm"] + sopra))
        return h - d

    def strati_tetto(self, nome):
        """Strati dall'interno verso l'esterno del pacchetto di copertura sopra una stanza."""
        for p in self.regole["pacchetti"]:
            st = p.get("stanze")
            if p.get("tipo") == "copertura" and (st == "tutte" or nome in (st or [])):
                s = [x for x in p["strati"] if x.get("spessore_mm")]
                return s if p.get("ordine_strati") == "dal basso" else s[::-1]
        return []


def limite(regole, loc):
    tipo = loc.get("tipo")
    if loc.get("sottotetto"):
        n = C.locali_norme(regole, "sottotetto_altezza_media" + ("_servizi" if tipo in C.SERVIZI else ""), "sottotetto")
        if n:
            return max(m for m, _ in n)
    return C.LOCALI[tipo][1] if tipo in C.LOCALI else None


def medie(casa):
    """Per ogni stanza inclinata: altezza media (di legge se sottotetto), minimo e margine."""
    import copy
    fuori = {}
    for loc, pol in casa.stanze:
        if not loc.get("piani_falda"):
            continue
        l, d = copy.deepcopy(loc), casa.meno(loc)
        c = [(x / casa.k, y / casa.k) for x, y in pol.exterior.coords]
        if loc.get("sottotetto"):
            m = C.media_piani(l["piani_falda"], c, casa.k, d)[0]
        else:
            m = Q.altezza_vera(l, pol, casa.k) - d
        lim = limite(casa.regole, loc)
        fuori[loc["nome"]] = (m, lim)
    return fuori


def linee_sezione(casa):
    """Linee dichiarate, oppure al massimo due scelte da sole: per la stanza con meno margine, lungo ogni sua falda."""
    conf, k = (casa.regole.get("sezioni") or {}).get("linee"), casa.k
    if conf:
        return [(s["nome"], [c * k for c in s["da"]], [c * k for c in s["a"]]) for s in conf]
    m = medie(casa)
    incl = [(l, p) for l, p in casa.stanze if l.get("piani_falda")] or [(l, p) for l, p in casa.zone if l.get("piani_falda")]
    if not incl:
        return []
    loc, pol = min(incl, key=lambda q: (m[q[0]["nome"]][0] - m[q[0]["nome"]][1] if q[0]["nome"] in m and m[q[0]["nome"]][1] else 1e9, -q[1].area))
    c = pol.centroid if pol.contains(pol.centroid) else pol.representative_point()
    x0, y0, x1, y1 = casa.tutto.bounds
    lungo, direz = math.hypot(x1 - x0, y1 - y0), []
    for f in loc["piani_falda"]:
        (ax, ay), (bx, by) = f["alta"]["punto"], f["bassa"]["punto"]
        l = math.hypot(bx - ax, by - ay)
        u = ((bx - ax) / l, (by - ay) / l)
        if all(abs(u[0] * v[1] - u[1] * v[0]) > 0.17 for v in direz):
            direz.append(u)
    fuori = []
    for n, u in zip(("A-A", "B-B"), direz):
        if u[0] < -1e-6 or abs(u[0]) <= 1e-6 and u[1] > 0:
            u = (-u[0], -u[1])  # da sinistra a destra, o dall'alto in basso
        fuori.append((n, [c.x - u[0] * lungo, c.y - u[1] * lungo], [c.x + u[0] * lungo, c.y + u[1] * lungo]))
    return fuori


def intervalli(geom, a, b):
    """Tratti (da, a) in mm lungo la linea dentro una geometria."""
    from shapely.geometry import LineString
    i = LineString([a, b]).intersection(geom)
    fuori = []
    for g in getattr(i, "geoms", [i]):
        if g.geom_type == "LineString" and g.length > 1:
            fuori.append(sorted(math.dist(a, q) for q in (g.coords[0], g.coords[-1])))
    fuori.sort()
    uniti = []
    for s, e in fuori:
        if uniti and s - uniti[-1][1] < 2:
            uniti[-1][1] = max(e, uniti[-1][1])
        else:
            uniti.append([s, e])
    return uniti


def taglia(casa, nome, a, b):
    """Il taglio: tratti di stanza col profilo del soffitto, muri, vani. Le ascisse partono dal primo elemento incontrato."""
    import numpy as np
    from shapely.geometry import LineString, Point
    L = math.dist(a, b)
    u = ((b[0] - a[0]) / L, (b[1] - a[1]) / L)
    P = lambda s: np.column_stack([a[0] + u[0] * np.asarray(s, float), a[1] + u[1] * np.asarray(s, float)])
    tratti = []
    for loc, pol in casa.zone:
        if not loc.get("piani_falda") and loc.get("altezza_mm") is None:
            continue
        for s, e in intervalli(pol, a, b):
            if e - s < 50:
                continue
            x = np.unique(np.append(np.arange(s, e, PASSO), e))
            tratti.append({"loc": loc, "da": s, "a": e, "x": x, "z": casa.soffitto(loc, P(x))})
    if not tratti:
        return None
    tratti.sort(key=lambda t: t["da"])
    muri = [(n, s, e) for n, m in casa.muri.items() for s, e in intervalli(m, a, b) if e - s > 5]
    # Solo l'edificio attorno alle stanze tagliate: non i muri di altre piante sulla stessa linea.
    d0, d1 = tratti[0]["da"], tratti[-1]["a"]
    muri = [m for m in muri if m[2] > d0 - 1000 and m[1] < d1 + 1000]
    linea = LineString([a, b])
    vani = []
    for c, largo, dav, alt in casa.vani:
        if linea.distance(Point(c)) < largo / 2 - 20:
            s = linea.project(Point(c))
            if d0 - 1000 < s < d1 + 1000:
                vani.append((s, largo, dav, alt))
    inizio = min([d0] + [m[1] for m in muri])
    fine = max([d1] + [m[2] for m in muri])
    return {"nome": nome, "a": a, "u": u, "tratti": tratti, "muri": muri, "vani": vani, "inizio": inizio, "fine": fine, "P": P}


def altezza_vicina(casa, t, s):
    """(altezza del soffitto, stanza) prolungando la stanza più vicina fino all'ascissa s."""
    q = min(t["tratti"], key=lambda q: max(q["da"] - s, s - q["a"], 0))
    return float(casa.soffitto(q["loc"], t["P"]([s]))[0]), q["loc"]


def quote(casa, t):
    """Quote verticali (ascissa della linea, altezza, ascissa misurata): estremi delle stanze, cambi di pendenza, 1,80 m.

    La linea sta poco dentro la stanza per restare leggibile, ma l'altezza è quella sul filo del muro."""
    import numpy as np
    fisse, extra, m180 = [], [], []
    for q in t["tratti"]:
        x, z = q["x"], q["z"]
        dz = np.gradient(z, x) if len(x) > 2 else np.zeros(len(x))
        largo = q["a"] - q["da"]
        fisse += [(q["da"] + min(90, largo / 4), q, q["da"]), (q["a"] - min(90, largo / 4), q, q["a"])]
        # Ogni piega occupa più passi di fila: la quota va nel mezzo, sul colmo vero.
        salti = np.where(np.abs(np.diff(dz)) > 0.05)[0]
        for g in np.split(salti, np.where(np.diff(salti) > 1)[0] + 1) if len(salti) else []:
            i = (g[0] + g[-1] + 1) // 2
            if 150 < x[i] - q["da"] and 150 < q["a"] - x[i]:
                extra.append((float(x[i]), q, float(x[i])))
        for i in np.where(np.diff(np.sign(z - 1800)) != 0)[0]:
            if abs(z[i] - z[i + 1]) < 60 and all(abs(x[i] - a) > 50 for a in m180):
                m180.append(float(x[i]))
    scelte = []
    for s, q, filo in extra + fisse:
        z = float(casa.soffitto(q["loc"], t["P"]([filo]))[0])
        # Vicine si accettano solo se dicono altezze diverse.
        if all(abs(s - o) > (420 if abs(z - w) < 100 else 110) for o, w, _ in scelte) and all(abs(s - o) > 230 for o in m180):
            scelte.append((s, z, filo))
    return sorted(scelte), sorted(m180)


def colore(nome):
    n = nome.lower()
    if C.nome_isolante(nome):
        return COLORI[0][1]
    return next(c for p, c in COLORI if p in n)


def pezzi(casa, t):
    """Tutto il disegno della sezione come poligoni e linee in mm, uguale per PDF e DXF."""
    import numpy as np
    o, P = t["inizio"], t["P"]
    fuori = {"tetto": [], "muri": [], "soffitto": [], "vani": [], "pavimento": []}
    # Muri tagliati: dal pavimento al soffitto; dove c'è un vano restano la parte sotto e quella sopra.
    for n, s, e in t["muri"]:
        x = np.array([s, e], float)
        z = np.array([altezza_vicina(casa, t, v)[0] for v in x])
        fuori["muri"].append((n, [(s - o, 0), (e - o, 0), (e - o, z[1]), (s - o, z[0])]))
    for q in t["tratti"]:
        x = np.concatenate([[q["da"]], q["x"], [q["a"]]])
        fuori["soffitto"].append([(float(a) - o, float(b)) for a, b in zip(q["x"], q["z"])])
        # Il pacchetto continua sopra i muri, fino a metà del vuoto con la stanza vicina.
        i = t["tratti"].index(q)
        s0 = t["inizio"] if i == 0 else (t["tratti"][i - 1]["a"] + q["da"]) / 2
        s1 = t["fine"] if i == len(t["tratti"]) - 1 else (t["tratti"][i + 1]["da"] + q["a"]) / 2
        x = np.unique(np.concatenate([np.arange(s0, s1, PASSO), [s1]]))
        giu, tot = casa.soffitto(q["loc"], P(x)), 0.0
        for st in casa.strati_tetto(q["loc"]["nome"]):
            tot += st["spessore_mm"]
            su = casa.soffitto(q["loc"], P(x), tot)
            fuori["tetto"].append((st["nome"], [(float(a) - o, float(b)) for a, b in zip(x, giu)] + [(float(a) - o, float(b)) for a, b in zip(x[::-1], su[::-1])]))
            giu = su
    for s, largo, dav, alt in t["vani"]:
        fuori["vani"].append((s - o, dav, alt))
    y = 0.0
    for p in casa.regole["pacchetti"]:
        if p.get("tipo") == "pavimento":
            for st in p["strati"]:
                if st.get("spessore_mm"):
                    fuori["pavimento"].append((st["nome"], y - st["spessore_mm"], y))
                    y -= st["spessore_mm"]
            break
    fuori["lungo"] = t["fine"] - o
    return fuori


def snella(p, tol=0.5):
    from shapely.geometry import LineString
    return list(LineString(p).simplify(tol).coords)


def pagina_altezze(pdf, plt, casa, tagli, nota):
    import numpy as np
    from shapely import contains_xy
    f = plt.figure(figsize=(11.69, 8.27))
    ax = f.add_axes([0.03, 0.07, 0.68, 0.83])
    for m in casa.muri.values():
        for g in getattr(m, "geoms", [m]):
            ax.fill(*g.exterior.xy, color="#8a8a8a", lw=0, zorder=1)
            for b in g.interiors:
                ax.fill(*b.xy, color="white", lw=0, zorder=1)
    aree, etichette = Counter(), []
    for loc, pol in casa.zone:
        if not loc.get("piani_falda") and loc.get("altezza_mm") is None:
            continue
        x0, y0, x1, y1 = pol.bounds
        # La griglia arriva ai bordi: così le linee non si fermano prima dei muri.
        gx, gy = np.linspace(x0, x1, max(3, int((x1 - x0) / 20))), np.linspace(y0, y1, max(3, int((y1 - y0) / 20)))
        X, Y = np.meshgrid(gx, gy)
        z = casa.soffitto(loc, np.column_stack([X.ravel(), Y.ravel()])).reshape(X.shape)
        dentro = contains_xy(pol, X.ravel(), Y.ravel()).reshape(X.shape)
        for a, b, _, n in FASCE:
            aree[n] += pol.area / 1e6 * float(((z >= a) & (z < b) & dentro).sum()) / max(1, dentro.sum())
        from matplotlib.path import Path
        from matplotlib.patches import PathPatch
        ritaglio = PathPatch(Path(np.array(pol.exterior.coords)), transform=ax.transData, fc="none", ec="#555555", lw=0.5, zorder=4)
        ax.add_patch(ritaglio)
        ax.contourf(X, Y, z, levels=[a - 0.5 for a, *_ in FASCE] + [99999], colors=[c for _, _, c, _ in FASCE], zorder=2).set_clip_path(ritaglio)
        liv = [v for v in (1800, 2200, 2400, 2700) if z.min() + 20 < v < z.max() - 20]
        if liv:
            c = ax.contour(X, Y, z, levels=liv, colors=["#b00000" if v == 1800 else "#333333" for v in liv], linewidths=[1.6 if v == 1800 else 0.8 for v in liv], zorder=3)
            c.set_clip_path(ritaglio)
            etichette.append((pol, c))
    x0, y0, x1, y1 = casa.tutto.bounds
    for t in tagli:
        o = t["P"]([t["inizio"] - 650, t["fine"] + 650])
        ax.plot(o[:, 0], o[:, 1], color="#0050b5", lw=1.3, ls=(0, (9, 3, 2, 3)), zorder=6)
        for p in o:
            ax.text(*p, t["nome"][0], fontsize=12, weight="bold", color="white", ha="center", va="center", zorder=7, bbox=dict(boxstyle="circle,pad=0.25", fc="#0050b5", ec="white"))
        x0, x1, y0, y1 = min(x0, *o[:, 0]), max(x1, *o[:, 0]), min(y0, *o[:, 1]), max(y1, *o[:, 1])
    # Le etichette vanno nel punto della linea più interno alla stanza, lontano dalle altre e dalle linee di sezione.
    from shapely.geometry import LineString, Point
    messe, assi = [], [LineString(t["P"]([t["inizio"], t["fine"]])) for t in tagli]
    for pol, c in etichette:
        for v, segmenti in zip(c.levels, c.allsegs):
            punti = [q for sg in segmenti if len(sg) > 1 for q in (LineString(sg).interpolate(u, normalized=True) for u in np.linspace(0.05, 0.95, 19))]
            punti = [q for q in punti if pol.contains(q) and pol.exterior.distance(q) > 170 and all(q.distance(o) > 420 for o in messe) and all(q.distance(o) > 230 for o in assi)]
            if punti:
                q = max(punti, key=lambda q: min(pol.exterior.distance(q), 600) + min([o.distance(q) for o in messe] + [900]) / 3)
                messe.append(q)
                ax.text(q.x, q.y, numero(v / 1000), fontsize=7.5, ha="center", va="center", color="#b00000" if v == 1800 else "#222222", zorder=6, bbox=dict(fc="white", ec="none", pad=0.6, alpha=0.85))
    m = 350
    ax.set_xlim(x0 - m, x1 + m); ax.set_ylim(y0 - m, y1 + m); ax.set_aspect("equal"); ax.axis("off")
    f.text(0.04, 0.94, "Pianta delle altezze", fontsize=14, weight="bold")
    f.text(0.73, 0.885, "Altezza finita, in metri", fontsize=11, weight="bold")
    y = 0.85
    for a, b, c, n in FASCE:
        if aree[n] > 0.005:
            f.patches.append(plt.Rectangle((0.73, y - 0.006), 0.022, 0.02, transform=f.transFigure, fc=c, ec="#555555", lw=0.5))
            f.text(0.76, y, n, fontsize=9.5); f.text(0.965, y, numero(aree[n]) + " m²", fontsize=9.5, ha="right")
            y -= 0.032
    alte = sum(v for n, v in aree.items() if n != FASCE[0][3])
    f.text(0.73, y - 0.01, f"Sopra 1,80 m: {numero(alte)} m² su {numero(sum(aree.values()))}", fontsize=9.5, weight="bold")
    y -= 0.07
    mm = medie(casa)
    if mm:
        f.text(0.73, y, "Altezza media", fontsize=11, weight="bold"); y -= 0.035
        for n, (v, lim) in mm.items():
            stretto = lim and v - lim < C.MARGINE_MM
            f.text(0.73, y, n, fontsize=9.5, color="#b00000" if stretto else "black")
            f.text(0.965, y, numero(v / 1000, 3 if stretto else 2) + (f"  (min {numero(lim / 1000)})" if lim else ""), fontsize=9.5, ha="right", color="#b00000" if stretto else "black")
            y -= 0.03
    import textwrap
    testo = ["Linea rossa: 1,80 m. Sotto, la superficie non conta per l'altezza media dei sottotetti.", "I minimi di legge sono altezze medie della stanza, non punto per punto."] + casa.note
    f.text(0.73, max(0.09, y - 0.02), "\n".join(r for q in testo for r in textwrap.wrap(q, 44)), fontsize=8, va="top" if y > 0.3 else "bottom", linespacing=1.35)
    f.text(0.04, 0.03, nota, fontsize=7.5)
    pdf.savefig(f); plt.close(f)


def pagina_sezione(pdf, plt, casa, t, nota):
    d = pezzi(casa, t)
    f = plt.figure(figsize=(11.69, 8.27))
    ax = f.add_axes([0.04, 0.20, 0.93, 0.68])
    legenda = {}
    for n, p in d["tetto"]:
        ax.fill(*zip(*p), fc=colore(n), ec="#444444", lw=0.35, zorder=2)
        legenda.setdefault(n, colore(n))
    for n, p in d["muri"]:
        ax.fill(*zip(*p), fc="#e0c069" if n in casa.isolanti else "#6f6f6f", ec="#333333", lw=0.4, zorder=3.5 if n in casa.isolanti else 3)
    for p in d["soffitto"]:
        ax.plot(*zip(*p), color="black", lw=1.6, zorder=5)
    for n, y0, y1 in d["pavimento"]:
        ax.fill([0, d["lungo"], d["lungo"], 0], [y0, y0, y1, y1], fc=colore(n), ec="#444444", lw=0.35, zorder=2)
    ax.plot([0, d["lungo"]], [0, 0], color="black", lw=1.6, zorder=5)
    ax.plot([0, d["lungo"]], [1800, 1800], color="#b00000", lw=0.9, ls="--", zorder=4)
    o = t["inizio"]
    for s, dav, alt in d["vani"]:
        h = altezza_vicina(casa, t, s + o)[0]
        if dav is None or alt is None:
            ax.text(s, h / 2, "vano: altezza\nnon indicata", fontsize=6.5, rotation=90, ha="center", va="center", zorder=6)
        else:
            ax.plot([s, s], [dav, dav + alt], color="#0050b5", lw=3, solid_capstyle="butt", zorder=6)
            ax.text(s + 45, dav + alt / 2, f"apertura h {numero(alt / 1000)}", fontsize=7, rotation=90, ha="left", va="center", color="#0050b5", zorder=6)
    q, m180 = quote(casa, t)
    for s, z, filo in q:
        ax.plot([filo - o, s - o], [z, z], color="#333333", lw=0.6, zorder=6)
        ax.annotate("", (s - o, 0), (s - o, z), arrowprops=dict(arrowstyle="<|-|>", lw=0.6, color="#333333", mutation_scale=7, shrinkA=0, shrinkB=0), zorder=6)
        ax.text(s - o, min(z * 0.45, 1000), numero(z / 1000), fontsize=8.5, rotation=90, ha="center", va="center", zorder=7, bbox=dict(fc="white", ec="none", pad=0.8))
    for s in m180:
        ax.plot([s - o] * 2, [0, 1800], color="#b00000", lw=1.1, zorder=6)
        ax.text(s - o, 850, "1,80", fontsize=8.5, rotation=90, ha="center", va="center", color="#b00000", weight="bold", zorder=7, bbox=dict(fc="white", ec="none", pad=0.8))
    # Nomi delle stanze sotto il pavimento, con la lunghezza tagliata.
    import textwrap
    base = min([y0 for _, y0, _ in d["pavimento"]] + [0])
    alto = max([y for _, p in d["tetto"] for _, y in p] + [y for p in d["soffitto"] for _, y in p])
    # Millimetri per pollice con cui la sezione entra nella pagina: decide quante lettere stanno sotto ogni stanza.
    scala = max((d["lungo"] + 700) / (0.93 * 11.69), (alto + 1300 - base) / (0.68 * 8.27))
    gradino = 0
    for tr in t["tratti"]:
        x0, x1 = tr["da"] - o, tr["a"] - o
        ax.annotate("", (x0, base - 180), (x1, base - 180), arrowprops=dict(arrowstyle="<|-|>", lw=0.6, color="#333333", mutation_scale=7, shrinkA=0, shrinkB=0))
        posto = int((x1 - x0) / scala / 0.066)
        ax.text((x0 + x1) / 2, base - 230, numero((x1 - x0) / 1000), fontsize=8, ha="center", va="top", bbox=dict(fc="white", ec="none", pad=0.4))
        righe, giu = textwrap.wrap(tr["loc"]["nome"], max(9, posto)), 230 + 0.19 * scala
        if max(map(len, righe)) > posto:
            # Stanza troppo stretta per il suo nome: va più in basso, con una riga che la indica.
            giu += (0.36 + 0.4 * gradino) * scala
            gradino = 1 - gradino
            ax.plot([(x0 + x1) / 2] * 2, [base - 230 - 0.17 * scala, base - giu + 20], color="#888888", lw=0.5)
        ax.text((x0 + x1) / 2, base - giu, "\n".join(righe), fontsize=8, ha="center", va="top", linespacing=1.25)
    ax.set_xlim(-350, d["lungo"] + 350); ax.set_ylim(base - 1100, alto + 200, auto=False); ax.set_aspect("equal"); ax.axis("off")
    ax.text(d["lungo"] + 60, 1800, "1,80", color="#b00000", fontsize=8, va="center")
    f.text(0.04, 0.94, f"Sezione {t['nome']}", fontsize=14, weight="bold")
    f.text(0.04, 0.915, "Altezze finite in metri" + (f", già tolti {casa_tolti(casa)} ancora da posare" if casa_tolti(casa) else ""), fontsize=9)
    x, y = 0.04, 0.155
    for n, c in list(legenda.items())[:14]:
        largo = 0.028 + 0.0062 * len(n) + 0.015
        if x + largo > 0.97:
            x, y = 0.04, y - 0.026
        f.patches.append(plt.Rectangle((x, y - 0.005), 0.018, 0.016, transform=f.transFigure, fc=c, ec="#555555", lw=0.5))
        f.text(x + 0.023, y, n, fontsize=8); x += largo
    note = []
    if not d["tetto"]:
        note.append("Pacchetto del tetto non indicato: è disegnato solo il soffitto.")
    if not d["pavimento"]:
        note.append("Solaio di pavimento non disegnato: spessore non indicato.")
    if not t["muri"]:
        note.append("Muri non disegnati: indicarne i layer in \"sezioni\".")
    note.append("Il tetto sopra i muri è prolungato dalla falda della stanza vicina; gronda e sporgenze non sono disegnate.")
    f.text(0.04, 0.062, "  ".join(note), fontsize=8)
    f.text(0.04, 0.03, nota, fontsize=7.5)
    pdf.savefig(f); plt.close(f)


def casa_tolti(casa):
    d = (casa.regole.get("altezze") or {}).get("da_togliere_mm")
    return f"{d / 10:g} cm".replace(".", ",") if d else ""


def scrivi_dxf(casa, tagli, percorso):
    """Le sezioni una sotto l'altra, in mm (quote scritte in cm) e in scala 1:1, con uno strato per layer."""
    import ezdxf
    d = ezdxf.new("R2010", units=4, setup=True)
    for n, c, l in (("SEZ-MURI", 8, 50), ("SEZ-ISOLANTI", 40, 25), ("SEZ-TETTO", 9, 25), ("SEZ-PAVIMENTO", 9, 25), ("SEZ-SOFFITTO", 7, 50), ("SEZ-LINEA-180", 1, 18), ("SEZ-QUOTE", 7, 13), ("SEZ-TESTI", 7, 18), ("SEZ-VANI", 5, 35)):
        d.layers.add(n, color=c, lineweight=l)
    m, giu = d.modelspace(), 0.0
    for t in tagli:
        p = pezzi(casa, t)
        T = lambda q: [(x, y + giu) for x, y in q]
        for n, q in p["muri"]:
            m.add_lwpolyline(T(q), close=True, dxfattribs={"layer": "SEZ-ISOLANTI" if n in casa.isolanti else "SEZ-MURI"})
        for n, q in p["tetto"]:
            i = len(q) // 2
            m.add_lwpolyline(T(snella(q[:i]) + snella(q[i:])), close=True, dxfattribs={"layer": "SEZ-ISOLANTI" if C.nome_isolante(n) else "SEZ-TETTO"})
        for q in p["soffitto"]:
            m.add_lwpolyline(T(snella(q)), dxfattribs={"layer": "SEZ-SOFFITTO"})
        for _, y0, y1 in p["pavimento"]:
            m.add_lwpolyline(T([(0, y0), (p["lungo"], y0), (p["lungo"], y1), (0, y1)]), close=True, dxfattribs={"layer": "SEZ-PAVIMENTO"})
        m.add_line((0, giu), (p["lungo"], giu), dxfattribs={"layer": "SEZ-SOFFITTO"})
        m.add_line((0, giu + 1800), (p["lungo"], giu + 1800), dxfattribs={"layer": "SEZ-LINEA-180", "linetype": "DASHED"})
        for s, dav, alt in p["vani"]:
            if dav is not None and alt is not None:
                m.add_line((s, giu + dav), (s, giu + dav + alt), dxfattribs={"layer": "SEZ-VANI"})
        q, m180 = quote(casa, t)
        for s, z, filo in q + [(a, 1800.0, a) for a in m180]:
            x, f = s - t["inizio"], filo - t["inizio"]
            m.add_linear_dim(base=(x, giu), p1=(f, giu), p2=(f, giu + z), angle=90, dimstyle="EZDXF", override={"dimtxt": 90, "dimasz": 60, "dimexe": 0, "dimexo": 0, "dimlfac": 0.1, "dimdec": 1, "dimtad": 1, "dimscale": 1}, dxfattribs={"layer": "SEZ-QUOTE"}).render()
        for tr in t["tratti"]:
            x = (tr["da"] + tr["a"]) / 2 - t["inizio"]
            largo = tr["a"] - tr["da"]
            # A capo dentro la larghezza della stanza; se è strettissima il nome scende sotto gli altri.
            m.add_mtext(tr["loc"]["nome"], dxfattribs={"layer": "SEZ-TESTI", "char_height": 80, "width": max(600, largo - 60), "attachment_point": 2, "insert": (x, giu - (200 if largo >= 600 else 750))})
        m.add_text(f"SEZIONE {t['nome']}", height=180, dxfattribs={"layer": "SEZ-TESTI"}).set_placement((0, giu - 1500))
        giu -= 7500
    d.saveas(percorso)


def prepara(doc, regole, k):
    """(casa, tagli) oppure None se le altezze sono fisse."""
    if not variabili(regole):
        return None
    casa = Casa(doc, regole, k)
    tagli = [t for t in (taglia(casa, *s) for s in linee_sezione(casa)) if t]
    return casa, tagli


def pagine(pdf, plt, pronto, nota):
    casa, tagli = pronto
    pagina_altezze(pdf, plt, casa, tagli, nota)
    for t in tagli:
        pagina_sezione(pdf, plt, casa, t, nota)


def main():
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("dxf_ingresso"); a.add_argument("regole")
    a.add_argument("--pdf"); a.add_argument("--dxf")
    a.add_argument("--unita", choices=["mm", "cm", "m"])
    a.add_argument("--zona", nargs=4, type=float, metavar=("X0", "Y0", "X1", "Y1"))
    o = a.parse_args()
    import ezdxf
    if any(u and os.path.realpath(u) in map(os.path.realpath, (o.dxf_ingresso, o.regole)) for u in (o.pdf, o.dxf)):
        a.error("il file di uscita non può sostituire l'originale")
    with open(o.regole, encoding="utf-8") as f:
        regole = json.load(f)
    if not variabili(regole):
        print("Altezze fisse: le sezioni non servono. Per averle, indicare piani_falda nelle stanze inclinate.")
        return
    doc = ezdxf.readfile(C.in_dxf(o.dxf_ingresso))
    k = C.scala(doc, o.unita)
    if k is None:
        a.error("unità del disegno non impostate: indicarle con --unita")
    if o.zona:
        C.ZONE[id(doc)] = C.riquadro(o.zona)
    casa, tagli = prepara(doc, regole, k)
    for n, (v, lim) in medie(casa).items():
        print(f"{n}: altezza media {v / 1000:.3f} m" + (f", minimo {lim / 1000:.2f}" if lim else ""))
    for t in tagli:
        print(f"Sezione {t['nome']}: " + "; ".join(f"{q['loc']['nome']} {(q['a'] - q['da']) / 1000:.2f} m, da {q['z'][0] / 1000:.2f} a {q['z'][-1] / 1000:.2f}" for q in t["tratti"]))
    for n in casa.note:
        print("Nota:", n)
    if o.pdf:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        from matplotlib.backends.backend_pdf import PdfPages
        with PdfPages(o.pdf) as pdf:
            pagine(pdf, plt, (casa, tagli), "Disegno ricavato dalle altezze dichiarate, non da misure sul posto. La verifica spetta al tecnico abilitato.")
    if o.dxf:
        scrivi_dxf(casa, tagli, o.dxf)


if __name__ == "__main__":
    main()
