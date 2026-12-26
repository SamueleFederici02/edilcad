#!/usr/bin/env python3
"""Da planimetria (PDF, scansione, screenshot) a DXF, con controllo per sovrapposizione.

  prepara   file immagine.png      raddrizza la pagina e dice se il PDF è vettoriale
  rileva    immagine.png           propone i muri pieni e le linee lunghe, in pixel
  disegna   piano.json uscita.dxf  calcola la scala dalle misure note e disegna
  verifica  immagine.png piano.json disegno.dxf sovrapposizione.png
"""
import argparse, json, math, os, sys
import cv2
import numpy as np


def spiana(img):
    """Toglie macchie, ombre e carta ingiallita: ogni punto è confrontato con la carta che ha intorno."""
    f = max(1, round(max(img.shape) / 700))
    p = cv2.resize(img, None, fx=1 / f, fy=1 / f, interpolation=cv2.INTER_AREA)
    # Il massimo su una zona più larga di un muro è la carta, non l'inchiostro.
    carta = cv2.GaussianBlur(cv2.morphologyEx(cv2.medianBlur(p, 3), cv2.MORPH_CLOSE, np.ones((41, 41), np.uint8)), (0, 0), 9)
    carta = cv2.resize(carta, img.shape[::-1], interpolation=cv2.INTER_LINEAR)
    return cv2.divide(img, np.maximum(carta, 60), scale=255)


def scuro(img, soglia=None):
    """Maschera dell'inchiostro. Con `soglia` su un'immagine già spianata, per esempio ruotata."""
    g = cv2.GaussianBlur(spiana(img) if soglia is None else img, (3, 3), 0)
    return cv2.threshold(g, soglia or 0, 255, cv2.THRESH_BINARY_INV + (cv2.THRESH_OTSU if soglia is None else 0))[1]


def linee(maschera, minimo):
    bordi = cv2.morphologyEx(maschera, cv2.MORPH_GRADIENT, np.ones((2, 2), np.uint8))
    l = cv2.HoughLinesP(bordi, 1, np.pi / 720, 40, minLineLength=int(minimo), maxLineGap=4)
    return [] if l is None else [tuple(map(float, x)) for x in l.reshape(-1, 4)]


def prepara(o):
    dpi = None
    if o.file.lower().endswith(".pdf"):
        import pypdfium2 as pdfium
        pag = pdfium.PdfDocument(o.file)[o.pagina - 1]
        w, h = pag.get_size()
        tipi = [x.type for x in pag.get_objects()]
        img = pag.render(scale=o.dpi / 72).to_numpy()
        img = img if img.ndim == 2 else cv2.cvtColor(img[:, :, :3], cv2.COLOR_BGR2GRAY)
        dpi = o.dpi
        print(f"Pagina {w/72*25.4:.0f} x {h/72*25.4:.0f} mm, {tipi.count(2)} tracciati vettoriali, {tipi.count(3)} immagini")
        if tipi.count(2) > 50:
            print("Il PDF contiene linee vettoriali: importarle nel CAD (PDFIMPORT in AutoCAD) è più preciso del ricalco.")
    else:
        img = cv2.imread(o.file, cv2.IMREAD_GRAYSCALE)
        if img is None:
            sys.exit("immagine non leggibile")
    if o.angoli:
        v = [float(x) for x in o.angoli.split(",")]
        if len(v) != 8 or not o.foglio:
            sys.exit("--angoli richiede 8 numeri (alto-sx, alto-dx, basso-dx, basso-sx) e --foglio LxH in mm")
        fw, fh = (float(x) for x in o.foglio.lower().split("x"))
        k = o.dpi / 25.4
        dst = np.float32([[0, 0], [fw * k, 0], [fw * k, fh * k], [0, fh * k]])
        img = cv2.warpPerspective(img, cv2.getPerspectiveTransform(np.float32(v).reshape(4, 2), dst), (round(fw * k), round(fh * k)), borderValue=255)
        dpi = o.dpi
    ls = linee(scuro(img), max(img.shape) * 0.05)
    peso, ang = [], []
    for x1, y1, x2, y2 in ls:
        a = (math.degrees(math.atan2(y2 - y1, x2 - x1)) + 45) % 90 - 45
        if abs(a) <= 10:
            ang.append(a)
            peso.append(math.hypot(x2 - x1, y2 - y1))
    a = 0.0
    if ang:
        # La direzione con più linee, non la media: un lato storto della casa non deve inclinare tutto il foglio.
        av, pv, cand = np.array(ang), np.array(peso), []
        while len(cand) < 4 and pv.sum() > 0:
            c = float(max(av, key=lambda c: pv[abs(av - c) <= 0.4].sum()))
            q = abs(av - c) <= 0.4
            cand.append((float(np.average(av[q], weights=pv[q])), float(pv[q].sum())))
            pv = np.where(abs(av - c) <= 0.8, 0, pv)
        cand = [c for c, p in cand if p >= 0.4 * cand[0][1]]
        # Affinamento: l'angolo giusto rende più netti i profili di righe e colonne.
        m = scuro(img)
        f = min(1, 1600 / max(m.shape))
        m = cv2.resize(m, None, fx=f, fy=f, interpolation=cv2.INTER_AREA).astype(np.float32)
        h, w = m.shape

        def nitidezza(g):
            q = cv2.warpAffine(m, cv2.getRotationMatrix2D((w / 2, h / 2), g, 1), (w, h))
            return sum(float((np.diff(q.sum(i)) ** 2).sum()) for i in (0, 1))

        a = float(max((x for c in cand for x in np.arange(c - 0.6, c + 0.601, 0.04)), key=nitidezza))
    if abs(a) > 0.03:
        h, w = img.shape
        img = cv2.warpAffine(img, cv2.getRotationMatrix2D((w / 2, h / 2), a, 1), (w, h), flags=cv2.INTER_CUBIC, borderValue=255)
    cv2.imwrite(o.uscita, img)
    print(f"Raddrizzata di {a:.2f} gradi. Immagine {img.shape[1]} x {img.shape[0]} px" + (f", {dpi} dpi" if dpi else ", dpi sconosciuti: servono misure note"))


def doppie(m, smin, smax, lmin, chiudi=5):
    """Muri a due linee, orizzontali e verticali: due tratti sottili paralleli con vuoto in mezzo."""
    fuori = []
    for oriz in (True, False):
        g = m if oriz else m.T
        # Chiude le interruzioni solo lungo la linea, per non fondere le due facce dei muri sottili.
        h = cv2.morphologyEx(cv2.morphologyEx(g, cv2.MORPH_CLOSE, np.ones((1, chiudi), np.uint8)), cv2.MORPH_OPEN, np.ones((1, lmin), np.uint8))
        n, _, st, cen = cv2.connectedComponentsWithStats(h)
        # Conta lo spessore medio del tratto: una scritta o una macchia attaccata in un punto non lo cancella.
        tr = [(int(s[0]), round(c[1] - s[4] / s[2] / 2 + .5), int(s[2]), max(1, round(s[4] / s[2]))) for s, c in zip(st[1:], cen[1:]) if s[3] <= 14 and s[4] / s[2] <= 7]
        pezzi = []
        for i, a in enumerate(tr):
            for b in tr[i + 1:]:
                su, giu = (a, b) if a[1] < b[1] else (b, a)
                ysu, ygiu = su[1] + su[3] / 2, giu[1] + giu[3] / 2
                sp = ygiu - ysu
                x0, x1 = max(a[0], b[0]), min(a[0] + a[2], b[0] + b[2])
                if not smin <= sp <= smax or x1 - x0 < max(lmin * 0.8, 1.5 * sp):
                    continue
                marg = max(4, (x1 - x0) // 10)
                r0, r1 = su[1] + su[3], giu[1]
                q = max(0, (r1 - r0 - 1) // 4)
                dentro = g[r0 + q:r1 - q, x0 + marg:x1 - marg]
                if dentro.size == 0 or (dentro > 0).mean() > 0.12:
                    continue
                # Negli angoli la faccia esterna è più lunga di uno spessore: il muro arriva fin lì.
                e0, e1 = min(a[0], b[0]), max(a[0] + a[2], b[0] + b[2])
                x0 = e0 if x0 - e0 <= 1.3 * smax else x0
                x1 = e1 if e1 - x1 <= 1.3 * smax else x1
                pezzi.append([(ysu + ygiu) / 2, x0, x1, sp])
        pezzi.sort()
        uniti = []
        for c, x0, x1, sp in pezzi:
            for u in uniti:
                # Stesso muro interrotto solo dall'innesto di un altro muro.
                if abs(u[0] - c) > 2 or abs(u[3] - sp) > 3 or x0 - u[2] > smax or u[1] - x1 > smax:
                    continue
                g0, g1 = sorted((u[2], x0)) if x0 > u[1] else sorted((x1, u[1]))
                faccia = lambda y: g1 - g0 < 1 or (g[max(0, round(y) - 2):round(y) + 2, g0:g1].max(0) > 0).mean() > 0.9
                # Se nessuna delle due facce prosegue è un passaggio, non un innesto.
                if faccia(c - sp / 2) or faccia(c + sp / 2):
                    u[1], u[2] = min(u[1], x0), max(u[2], x1)
                    break
            else:
                uniti.append([c, x0, x1, sp])
        # Un'anta parallela a un muro sembra un secondo muro che ne condivide una faccia.
        def doppione(q):
            if any(w is not q and abs(w[0] - q[0]) <= 2.5 and abs(w[3] - q[3]) <= 4 for w in uniti):
                return False  # allineato ad altri tratti: è un muro
            lung = {}
            for w in uniti:
                stessa = any(abs(q[0] + i * q[3] / 2 - (w[0] + j * w[3] / 2)) <= 3 for i in (-1, 1) for j in (-1, 1))
                if w is not q and stessa:
                    lung[round(w[0] / 5)] = lung.get(round(w[0] / 5), 0) + max(0, min(q[2], w[2]) - max(q[1], w[1]))
            return bool(lung) and max(lung.values()) >= 0.6 * (q[2] - q[1])

        scarti = [q for q in uniti if doppione(q)]
        for q in scarti:
            print(f"Scartato un tratto affiancato a un muro ({'orizzontale' if oriz else 'verticale'}, a {q[0]:.0f} px, da {q[1]} a {q[2]}): probabile anta di porta, controllare")
        for c, x0, x1, sp in (q for q in uniti if q not in scarti):
            fuori.append({"da": [float(x0), c] if oriz else [c, float(x0)], "a": [float(x1), c] if oriz else [c, float(x1)],
                          "spessore_px": round(float(sp), 1), "pieno": 0.0})
    return fuori


def trova_aperture(m, muri, vmin, vmax):
    """Vuoti tra tratti allineati dello stesso muro: finestra se una linea li attraversa, porta se c'è l'arco dell'anta."""
    scura = cv2.dilate(m, np.ones((3, 3), np.uint8)) > 0
    H, W = m.shape

    def quota(pts, campo=scura):
        q = [(round(x), round(y)) for x, y in pts]
        return sum(0 <= x < W and 0 <= y < H and bool(campo[y, x]) for x, y in q) / len(q)

    fuori = []
    for oriz in (True, False):
        i, j = (0, 1) if oriz else (1, 0)
        tr = sorted((w["da"][j], w["da"][i], w["a"][i], w["spessore_px"]) for w in muri if abs(w["da"][j] - w["a"][j]) < 1e-6)
        for n, (c, a0, a1, s) in enumerate(tr):
            dopo = [q for q in tr if abs(q[0] - c) <= 2.5 and abs(q[3] - s) <= 4 and q[1] > a1]
            if not dopo:
                continue
            b = min(dopo, key=lambda q: q[1])
            g = b[1] - a1
            if not vmin <= g <= vmax:
                continue
            P = (lambda u, v: (u, v)) if oriz else (lambda u, v: (v, u))
            lungo = np.linspace(a1 + 0.15 * g, b[1] - 0.15 * g, 40)
            linea = max(quota([P(u, c + dv) for u in lungo]) for dv in np.linspace(-s / 2 + 1.5, s / 2 - 1.5, 7))
            migliore, punti = (0, None), 0
            for lato in (-1, 1):
                for perno, verso in ((a1, 1), (b[1], -1)):
                    for r in np.arange(g * 0.9, g * 1.1, 0.5):
                        for base in (c, c + lato * s / 2):
                            ang = np.radians(np.linspace(12, 78, 34))
                            arco = [P(perno + verso * r * math.cos(t), base + lato * r * math.sin(t)) for t in ang]
                            q = quota(arco)
                            # A parità di riscontro vince l'arco centrato sul tratto.
                            v = q + quota(arco, m) if q > 0.5 else q
                            if v > punti:
                                punti, migliore = v, (q, (perno, lato, verso, base, float(r)))
            x = {"da": list(map(float, P(a1, c))), "a": list(map(float, P(b[1], c))), "larghezza_px": round(float(g), 1), "spessore_px": s}
            if migliore[0] >= 0.85:
                perno, lato, verso, base, r = migliore[1]
                x.update(tipo="porta", perno=list(map(float, P(perno, base))), anta=list(map(float, P(perno, base + lato * r))),
                         fine=list(map(float, P(perno + verso * r, base))))
            elif linea >= 0.85:
                x["tipo"] = "finestra"
            else:
                x["tipo"] = "passaggio"
            x["certezza"] = round(max(migliore[0], linea) if x["tipo"] != "passaggio" else 1 - max(migliore[0], linea), 2)
            fuori.append(x)
    return fuori


def pieni_dritti(m, s, lmin):
    """Muri pieni orizzontali e verticali di una maschera."""
    pieni = cv2.morphologyEx(m, cv2.MORPH_OPEN, np.ones((s, s), np.uint8))
    muri = []
    for oriz in (True, False):
        k = np.ones((s, lmin) if oriz else (lmin, s), np.uint8)
        n, comp, st, _ = cv2.connectedComponentsWithStats(cv2.morphologyEx(pieni, cv2.MORPH_OPEN, k))
        for q, (x, y, w, h, area) in enumerate(st[1:], 1):
            lung, sp = (w, h) if oriz else (h, w)
            if lung < 1.5 * sp:
                continue
            x, y, w, h, area = map(int, (x, y, w, h, area))
            c = (y + h / 2) if oriz else (x + w / 2)
            muri.append({"_m": comp == q, "da": [float(x), c] if oriz else [c, float(y)], "a": [float(x + w), c] if oriz else [c, float(y + h)],
                         "spessore_px": round(area / lung, 1), "pieno": round(area / (w * h), 2)})
    return muri


def direzioni_oblique(m, lmin, soglia=2.0):
    """Angoli (gradi, tra -45 e 45) delle linee lunghe che non sono né orizzontali né verticali, i più presenti per primi."""
    peso = np.zeros(360)
    for x1, y1, x2, y2 in linee(m, lmin):
        a = (math.degrees(math.atan2(y2 - y1, x2 - x1)) + 45) % 90 - 45
        if abs(a) > soglia:
            peso[int((a + 45) * 4) % 360] += math.hypot(x2 - x1, y2 - y1)
    fuori = []
    while len(fuori) < 10:
        # Finestra di un grado: le due facce di un muro non danno mai lo stesso identico angolo.
        somma = sum(np.roll(peso, d) for d in (-2, -1, 0, 1, 2))
        i = int(somma.argmax())
        if somma[i] < 1.6 * lmin:
            break
        vicini = [(i + d) % 360 for d in (-2, -1, 0, 1, 2)]
        tot = sum(peso[q] for q in vicini)
        a = i + sum(d * peso[(i + d) % 360] for d in (-2, -1, 0, 1, 2)) / tot
        fuori.append((a + 0.5) / 4 - 45)
        for d in range(-2, 3):
            peso[(i + d) % 360] = 0
    return [affina(m, a) for a in fuori]


def affina(m, gradi):
    """Angolo che rende più nette le righe e le colonne: le linee trovate prima sono precise solo a un quarto di grado."""
    h, w = m.shape
    d = math.ceil(math.hypot(h, w))
    p = m.astype(np.float32)

    def netta(a):
        R = cv2.getRotationMatrix2D((w / 2, h / 2), a, 1)
        R[:, 2] += ((d - w) / 2, (d - h) / 2)
        q = cv2.warpAffine(p, R, (d, d))
        return max(float((np.diff(q.sum(i)) ** 2).sum()) for i in (0, 1))

    a = max(np.arange(gradi - 0.5, gradi + 0.51, 0.1), key=netta)
    return float(max(np.arange(a - 0.08, a + 0.081, 0.04), key=netta))


def ruotata(img, gradi):
    """Immagine ruotata senza tagliare gli angoli, e la matrice per tornare indietro."""
    h, w = img.shape
    R = cv2.getRotationMatrix2D((w / 2, h / 2), gradi, 1)
    c, s = abs(R[0, 0]), abs(R[0, 1])
    W, H = math.ceil(w * c + h * s), math.ceil(h * c + w * s)
    R[:, 2] += ((W - w) / 2, (H - h) / 2)
    return cv2.warpAffine(img, R, (W, H), flags=cv2.INTER_CUBIC, borderValue=255), cv2.invertAffineTransform(R)


def sagoma(forma, w, piu=0):
    """Maschera del rettangolo di un muro."""
    f = np.zeros(forma, np.uint8)
    (x1, y1), (x2, y2) = w["da"], w["a"]
    l = math.hypot(x2 - x1, y2 - y1)
    nx, ny = -(y2 - y1) / l * (w["spessore_px"] / 2 + piu), (x2 - x1) / l * (w["spessore_px"] / 2 + piu)
    cv2.fillPoly(f, [np.array([[x1 + nx, y1 + ny], [x2 + nx, y2 + ny], [x2 - nx, y2 - ny], [x1 - nx, y1 - ny]]).round().astype(np.int32)], 255)
    return f > 0


def tratto(o):
    """Interruzione massima dentro una linea. Nei fogli a mano il tratto è spezzato: chiuderlo di più trova più muri, ma ne inventa anche."""
    return max(5, o.lunghezza_min // 4) if o.a_mano else 5


def obliqui(img, m, dritti, o):
    """Muri inclinati: per ogni direzione trovata si ruota il foglio e si cerca come per quelli dritti.
    Restituisce i muri inclinati, quelli dritti rimasti e le aperture nei muri inclinati."""
    lung = lambda w: math.dist(w["da"], w["a"])
    trovati = []
    # Soglia presa sul foglio dritto: girandolo si aggiungono angoli bianchi che la falserebbero.
    piana = spiana(img)
    soglia = cv2.threshold(cv2.GaussianBlur(piana, (3, 3), 0), 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)[0]
    for gradi in direzioni_oblique(m, max(o.lunghezza_min, 20)):
        giro, R = ruotata(piana, gradi)
        g = scuro(giro, soglia)
        cand = [{k: v for k, v in w.items() if k != "_m"} for w in pieni_dritti(g, o.spessore_min, o.lunghezza_min) if w["pieno"] >= 0.6 and lung(w) >= 2.5 * w["spessore_px"]]
        if o.doppia_linea:
            cand += [dict(w, doppia=True) for w in doppie(g, *o.doppia_linea, o.lunghezza_min, tratto(o))]
        P = lambda q: [float(v) for v in R @ (q[0], q[1], 1)]
        for w in cand:
            trovati.append({**w, "da": P(w["da"]), "a": P(w["a"]), "gradi": round(gradi, 2), "_giro": (w, gradi)})
    # Il muro vero, nella sua direzione, è più lungo dei pezzi che se ne vedono nelle direzioni sbagliate.
    presi, occupato = [], np.zeros(m.shape, bool)
    for w in dritti:
        w.setdefault("_m", sagoma(m.shape, w))
    # A lunghezza simile vince la direzione in cui il muro riempie meglio il suo rettangolo.
    for w in sorted(trovati, key=lambda w: lung(w) * (w["pieno"] or 1) ** 2, reverse=True):
        f = sagoma(m.shape, w)
        if not f.any() or (f & occupato).sum() > 0.4 * f.sum():
            continue
        rivali = [d for d in dritti if (d["pieno"] >= 0.8 or not d["pieno"]) and lung(d) >= lung(w) and (d["_m"] & f).any()]
        if rivali and (f & np.logical_or.reduce([d["_m"] for d in rivali])).sum() > 0.4 * f.sum():
            continue
        occupato |= sagoma(m.shape, w, 2)
        presi.append(w)
    # Un pezzo dritto che sta quasi tutto dentro un muro inclinato è un suo gradino, non un muro.
    restano = [d for d in dritti if (d["_m"] & occupato).sum() <= 0.6 * d["_m"].sum()]
    ap = []
    if o.aperture:
        for gradi in {w["_giro"][1] for w in presi}:
            giro, R = ruotata(piana, gradi)
            for x in trova_aperture(scuro(giro, soglia), [w["_giro"][0] for w in presi if w["_giro"][1] == gradi], *o.aperture):
                ap.append({k: [float(q) for q in R @ (v[0], v[1], 1)] if isinstance(v, list) else v for k, v in x.items()})
    for w in presi:
        w.pop("_giro")
    return presi, restano, ap


def rileva(o):
    img = cv2.imread(o.immagine, cv2.IMREAD_GRAYSCALE)
    m = scuro(img)
    muri = pieni_dritti(m, o.spessore_min, o.lunghezza_min)
    z = o.zona
    if z:
        muri = [w for w in muri if z[0] <= min(w["da"][0], w["a"][0]) and z[1] <= min(w["da"][1], w["a"][1]) and max(w["da"][0], w["a"][0]) <= z[2] and max(w["da"][1], w["a"][1]) <= z[3]]
    doppi = []
    zm, zi = m, img
    if z:
        zm, zi = np.zeros_like(m), np.full_like(img, 255)
        zm[z[1]:z[3], z[0]:z[2]] = m[z[1]:z[3], z[0]:z[2]]
        zi[z[1]:z[3], z[0]:z[2]] = img[z[1]:z[3], z[0]:z[2]]
    if o.doppia_linea:
        doppi = doppie(zm, *o.doppia_linea, o.lunghezza_min, tratto(o))
    inclinati, ap_incl = [], []
    if not o.solo_dritti:
        inclinati, dritti, ap_incl = obliqui(zi, zm, muri + doppi, o)
        tenuti = {id(w) for w in dritti}
        muri, doppi = [w for w in muri if id(w) in tenuti], [w for w in doppi if id(w) in tenuti]
    # Una faccia un po' spessa di un muro a due linee sembra un muretto pieno: è già contata.
    due = [w for w in doppi + inclinati if not w["pieno"]]
    aree = [(math.dist(w["da"], w["a"]), sagoma(m.shape, w, 4)) for w in due]
    def faccia(w):
        f = w["_m"] if "_m" in w else sagoma(m.shape, w)
        return any(l > 1.5 * math.dist(w["da"], w["a"]) and (f & g).sum() > 0.8 * f.sum() for l, g in aree)
    muri = [w for w in muri if not faccia(w)]
    inclinati = [w for w in inclinati if not w["pieno"] or not faccia(w)]
    for w in muri + doppi:
        w.pop("_m", None)
    ap = (trova_aperture(m, muri + doppi, *o.aperture) if o.aperture else []) + ap_incl
    ris = {"muri_pieni": muri, "muri_doppia_linea": doppi, "muri_inclinati": inclinati, "aperture": ap, "linee": [[round(v, 1) for v in l] for l in linee(m, o.lunghezza_min * 2)]}
    if o.json:
        json.dump(ris, open(o.json, "w"), indent=1)
    print(f"{len(muri)} muri pieni, {len(doppi)} a doppia linea e {len(inclinati)} inclinati proposti, {len(ris['linee'])} linee lunghe. Sono proposte: guardare l'immagine e confermarle.")
    for i, x in enumerate(ap):
        print(f"apertura {i}: {x['tipo']} larga {x['larghezza_px']} px tra {[round(v) for v in x['da']]} e {[round(v) for v in x['a']]}, certezza {x['certezza']}")
    for i, x in enumerate(muri + doppi + inclinati):
        nota = "  (doppia linea: può essere anche una finestra o un arredo)" if x in doppi or x.get("doppia") else "  <- forma irregolare, controllare" if x["pieno"] < 0.9 else ""
        dove = f"  inclinato di {x['gradi']} gradi" if x in inclinati else ""
        print(f"{i}: {[round(v, 1) for v in x['da']]} -> {[round(v, 1) for v in x['a']]} spessore {x['spessore_px']} px{dove}{nota}")


def taratura(p, stampa=True, ferma=False):
    """Ritorna (mm per px in x, in y). Minimi quadrati su L^2 = (sx dx)^2 + (sy dy)^2."""
    # "esclusa": misura ricontrollata sul posto, giusta, ma il foglio è diverso dalla casa.
    fuori = [m for m in p.get("misure", []) if m.get("esclusa")]
    mis = [m for m in p.get("misure", []) if not m.get("esclusa")]
    if fuori and len(mis) < 3:
        sys.exit("con meno di 3 misure concordi non si può dire che sbaglia il foglio: servono altre misure")
    if not mis:
        if not (p.get("scala") and p.get("dpi")):
            sys.exit("servono misure note, oppure scala nominale e dpi")
        s = 25.4 / p["dpi"] * p["scala"]
        if stampa:
            print("AVVISO: scala solo nominale, NESSUNA misura di controllo. Il disegno è indicativo.")
        return s, s
    A = np.array([[(m["a"][0] - m["da"][0]) ** 2, (m["a"][1] - m["da"][1]) ** 2] for m in mis], float)
    L = np.array([m["mm"] for m in mis], float)

    def adatta(i):
        # Ogni riga divisa per L^2: gli errori contano in proporzione.
        B = A[i] / (L[i] ** 2)[:, None]
        if (A[i][:, 0] > 4 * A[i][:, 1]).any() and (A[i][:, 1] > 4 * A[i][:, 0]).any():
            q = np.linalg.lstsq(B, np.ones(len(i)), rcond=None)[0]
            return tuple(np.sqrt(q)) if (q > 0).all() else None
        s = math.sqrt(1 / np.mean(B.sum(1)))
        return s, s

    def buona(s, i):
        d = np.sqrt(A[i] @ np.square(s)) if s else None
        return s is not None and abs(s[0] / s[1] - 1) < 0.05 and (abs(d - L[i]) <= np.maximum(50, 0.02 * L[i])).all()

    tutte = np.arange(len(L))
    s, errata = adatta(tutte), False
    if not buona(s, tutte):
        errata = True
        colpevoli = [j for j in tutte if len(L) > 2 and buona(adatta(np.delete(tutte, j)), np.delete(tutte, j))]
        if p.get("scala") and p.get("dpi") and len(colpevoli) > 1:
            nom = 25.4 / p["dpi"] * p["scala"]
            colpevoli.sort(key=lambda j: abs(np.mean(adatta(np.delete(tutte, j))) / nom - 1))
            if abs(np.mean(adatta(np.delete(tutte, colpevoli[0]))) / nom - 1) < 0.05 < abs(np.mean(adatta(np.delete(tutte, colpevoli[1]))) / nom - 1):
                colpevoli = colpevoli[:1]
        if stampa:
            if len(colpevoli) == 1:
                print(f"ERRORE  le altre misure concordano: ricontrollare '{mis[colpevoli[0]].get('nome', colpevoli[0])}' (valore o punti). Se è giusta, il foglio non corrisponde alla casa in quel punto: aggiungere \"esclusa\": \"motivo\" alla misura")
            else:
                print("ERRORE  misure in contrasto tra loro: servono altre misure per capire quale è sbagliata")
        if len(colpevoli) == 1:
            s = adatta(np.delete(tutte, colpevoli[0]))
    if s is None:
        sys.exit("misure incoerenti: ricontrollare punti e valori")
    sx, sy = s
    if stampa and not ((A[:, 0] > 4 * A[:, 1]).any() and (A[:, 1] > 4 * A[:, 0]).any()):
        print("AVVISO: misure in una sola direzione, la deformazione della scansione non è controllata.")
    if stampa:
        print(f"Scala: {sx:.3f} mm/px in orizzontale, {sy:.3f} in verticale (deformazione {abs(sx/sy-1)*100:.1f}%)")
        if len(mis) < 3:
            print("AVVISO: meno di 3 misure, un errore di battitura non si può scoprire.")
        for m, a, l in zip(mis, A, L):
            d = math.sqrt(a[0] * sx ** 2 + a[1] * sy ** 2)
            stato = "ERRORE" if abs(d - l) > max(50, 0.02 * l) else "OK"
            print(f"{stato:7} {m.get('nome', 'misura')}: nota {l:.0f} mm, sul disegno {d:.0f} mm, scarto {d-l:+.0f}")
        for m in fuori:
            d = math.hypot((m["a"][0] - m["da"][0]) * sx, (m["a"][1] - m["da"][1]) * sy)
            print(f"AVVISO  {m.get('nome', 'misura')}: il foglio NON corrisponde alla casa, {d:.0f} mm contro {m['mm']} misurati ({d-m['mm']:+.0f}). Il disegno segue il foglio: correggere questa zona. Motivo: {m['esclusa']}")
        if p.get("scala") and p.get("dpi"):
            nom = 25.4 / p["dpi"] * p["scala"]
            sc = (sx + sy) / 2 / nom - 1
            print(f"{'AVVISO' if abs(sc) > 0.02 else 'OK':7} rispetto alla scala nominale 1:{p['scala']}: {sc*100:+.1f}%")
    if errata and ferma:
        sys.exit("Disegno non creato: correggere prima le misure.")
    return float(sx), float(sy)


def disegna(o):
    import ezdxf
    from shapely.geometry import Polygon
    from shapely.ops import unary_union
    p = json.load(open(o.piano, encoding="utf-8"))
    sx, sy = taratura(p, ferma=True)
    alt = p["altezza_px"]
    T = lambda q: (q[0] * sx, (alt - q[1]) * sy)
    doc = ezdxf.new(units=4, setup=True)
    msp = doc.modelspace()
    gruppi, snap = {}, 0
    for m in p["muri"]:
        (x1, y1), (x2, y2) = T(m["da"]), T(m["a"])
        ang = math.degrees(math.atan2(y2 - y1, x2 - x1))
        fuori = (ang + 45) % 90 - 45
        if 0 < abs(fuori) <= p.get("raddrizza_gradi", 1.0):
            snap += 1
            if abs(x2 - x1) > abs(y2 - y1):
                y1 = y2 = (y1 + y2) / 2
            else:
                x1 = x2 = (x1 + x2) / 2
        l = math.hypot(x2 - x1, y2 - y1)
        nx, ny = -(y2 - y1) / l, (x2 - x1) / l
        sp = m.get("spessore_mm") or m["spessore_px"] * math.hypot(nx * sx, ny * sy)
        h = sp / 2
        gruppi.setdefault(m.get("layer", "A-MURO-DA-VERIFICARE"), []).append(
            Polygon([(x1 + nx * h, y1 + ny * h), (x2 + nx * h, y2 + ny * h), (x2 - nx * h, y2 - ny * h), (x1 - nx * h, y1 - ny * h)]))
    if snap:
        print(f"{snap} muri quasi ortogonali raddrizzati: segnalarli all'utente se l'edificio può essere fuori squadro.")
    for lay, pol in gruppi.items():
        doc.layers.add(lay, color=7, lineweight=35)
        # Chiude le fessure fino a 1 cm nate dal ricalco, senza spostare le facce.
        u = unary_union(pol).buffer(5, join_style=2).buffer(-5, join_style=2)
        for g in getattr(u, "geoms", [u]):
            for an in [g.exterior, *g.interiors]:
                msp.add_lwpolyline(list(an.simplify(1).coords)[:-1], close=True, dxfattribs={"layer": lay})
    for nome, col in (("A-LOCALI", 8), ("A-INFISSI", 4)):
        doc.layers.add(nome, color=col, lineweight=18)
    for a in p.get("aperture", []):
        att = {"layer": a.get("layer", "A-INFISSI")}
        if a.get("tipo") == "passaggio":
            continue
        if a.get("tipo") == "porta" and a.get("perno"):
            c, an, fi = T(a["perno"]), T(a["anta"]), T(a["fine"])
            msp.add_line(c, an, dxfattribs=att)
            g1, g2 = (math.degrees(math.atan2(q[1] - c[1], q[0] - c[0])) % 360 for q in (an, fi))
            if (g2 - g1) % 360 > 180:
                g1, g2 = g2, g1
            msp.add_arc(c, math.dist(c, fi), g1, g2, dxfattribs=att)
        else:
            msp.add_line(T(a["da"]), T(a["a"]), dxfattribs=att)
    for l in p.get("locali", []):
        v = [T(q) for q in l["contorno"]]
        msp.add_lwpolyline(v, close=True, dxfattribs={"layer": "A-LOCALI"})
        c = Polygon(v).representative_point()
        msp.add_text(l["nome"], height=150, dxfattribs={"layer": "A-LOCALI"}).set_placement((c.x, c.y))
    doc.saveas(o.uscita)
    print(f"Creato {o.uscita} in mm, scala 1:1, con {len(p['muri'])} muri. 1 px = circa {max(sx, sy):.0f} mm: dettagli più fini non sono affidabili.")


def verifica(o):
    import ezdxf
    img = cv2.imread(o.immagine, cv2.IMREAD_GRAYSCALE)
    p = json.load(open(o.piano, encoding="utf-8"))
    if img.shape[0] != p["altezza_px"]:
        sys.exit("altezza_px diversa dall'immagine")
    sx, sy = taratura(p, False)
    doc = ezdxf.readfile(o.dxf)
    segs, archi = [], []
    for e in doc.modelspace():
        if e.dxf.layer in ("A-LOCALI",) or e.dxf.layer.startswith("CONTROLLO"):
            continue
        for v in e.virtual_entities() if e.dxftype() == "LWPOLYLINE" else [e]:
            if v.dxftype() == "ARC":
                q = [(w.x / sx, img.shape[0] - w.y / sy) for w in v.flattening(20)]
                archi += [(*a, *b) for a, b in zip(q, q[1:])]
            if v.dxftype() == "LINE":
                a, b = v.dxf.start, v.dxf.end
                segs.append((a.x / sx, img.shape[0] - a.y / sy, b.x / sx, img.shape[0] - b.y / sy, e.dxf.layer))
    m = scuro(img)
    if p.get("zona"):
        x0, y0, x1, y1 = p["zona"]
        z = np.zeros_like(m)
        z[y0:y1, x0:x1] = m[y0:y1, x0:x1]
        m = z
    else:
        print("AVVISO: 'zona' non indicata, cornice e testi del foglio compariranno tra i segni da spiegare.")
    for q in p.get("ignora", []):
        x0, y0, x1, y1 = q["riquadro"]
        m[y0:y1, x0:x1] = 0
        print(f"Ignorato: {q.get('nome', 'senza nome')} {q['riquadro']}")
    bordi = cv2.morphologyEx(m, cv2.MORPH_GRADIENT, np.ones((3, 3), np.uint8))
    tol = max(2.0, o.tolleranza_mm / max(sx, sy))
    dist_img = cv2.distanceTransform(255 - bordi, cv2.DIST_L2, 5)
    dis = np.full(img.shape, 255, np.uint8)
    for x1, y1, x2, y2, _ in segs:
        cv2.line(dis, (round(x1), round(y1)), (round(x2), round(y2)), 0, 1)
    for x1, y1, x2, y2 in archi:
        cv2.line(dis, (round(x1), round(y1)), (round(x2), round(y2)), 0, 1)
    dist_dis = cv2.distanceTransform(dis, cv2.DIST_L2, 5)

    def tratti(x1, y1, x2, y2, campo):
        """Quota del segmento lontana oltre tolleranza dal campo e scarto mediano, in px."""
        n = max(2, int(math.hypot(x2 - x1, y2 - y1)))
        xs = np.clip(np.linspace(x1, x2, n).round().astype(int), 0, img.shape[1] - 1)
        ys = np.clip(np.linspace(y1, y2, n).round().astype(int), 0, img.shape[0] - 1)
        d = campo[ys, xs]
        return float((d > tol).mean()), d

    ov = cv2.cvtColor(cv2.addWeighted(img, 0.45, np.full_like(img, 255), 0.55, 0), cv2.COLOR_GRAY2BGR)
    err, tutti, num = 0, [], 0
    for x1, y1, x2, y2 in archi:
        ok = tratti(x1, y1, x2, y2, dist_img)[0] <= 0.5
        err += not ok
        cv2.line(ov, (round(x1), round(y1)), (round(x2), round(y2)), (200, 120, 0) if ok else (0, 0, 230), 2)
    print(f"Tolleranza {tol*max(sx, sy):.0f} mm ({tol:.1f} px)")
    for x1, y1, x2, y2, lay in segs:
        q, d = tratti(x1, y1, x2, y2, dist_img)
        tutti.append(d)
        male = q > 0.15
        cv2.line(ov, (round(x1), round(y1)), (round(x2), round(y2)), (0, 0, 230) if male else (200, 120, 0), 2)
        if male:
            err += 1
            num += 1
            cv2.putText(ov, str(num), (round((x1 + x2) / 2) + 4, round((y1 + y2) / 2) - 4), 0, 0.7, (0, 0, 230), 2)
            print(f"ERRORE  {num}. lato disegnato senza riscontro nella planimetria per il {q*100:.0f}% ({lay}), pixel ({(x1+x2)/2:.0f}, {(y1+y2)/2:.0f})")
    # Tutto ciò che è scuro sul foglio e lontano dal disegno va spiegato, anche se piccolo.
    pieno = np.zeros_like(m)
    for e in doc.modelspace().query("LWPOLYLINE"):
        if e.dxf.layer != "A-LOCALI" and not e.dxf.layer.startswith("CONTROLLO"):
            v = np.array([[q[0] / sx, img.shape[0] - q[1] / sy] for q in e.get_points("xy")]).round().astype(np.int32)
            una = np.zeros_like(m)
            cv2.fillPoly(una, [v], 255)
            pieno = cv2.bitwise_xor(pieno, una)
    resto = m.copy()
    resto[(dist_dis <= tol + 2) | (pieno > 0)] = 0
    resto = cv2.morphologyEx(resto, cv2.MORPH_OPEN, np.ones((2, 2), np.uint8))
    n, _, st, _ = cv2.connectedComponentsWithStats(cv2.dilate(resto, np.ones((7, 7), np.uint8)))
    visti = []
    for x, y, w, h, _ in sorted(st[1:].tolist(), key=lambda q: -q[2] * q[3]):
        w, h = max(1, w - 6), max(1, h - 6)
        if max(w * sx, h * sy) < o.lunghezza_mm:
            continue
        visti.append((x, y))
        num += 1
        cv2.rectangle(ov, (x, y), (x + w + 6, y + h + 6), (200, 0, 200), 2)
        cv2.putText(ov, str(num), (x + w + 10, y + 4), 0, 0.7, (200, 0, 200), 2)
        print(f"MANCA?  {num}. segno sul foglio non disegnato, {w*sx/1000:.2f} x {h*sy/1000:.2f} m, pixel ({x+3+w/2:.0f}, {y+3+h/2:.0f}): muro dimenticato, infisso, scritta o arredo?")
    d = np.concatenate(tutti) if tutti else np.array([0.0])
    print(f"Lati disegnati: {len(segs)}, senza riscontro: {err}. Segni da spiegare: {len(visti)}. Scarto mediano {np.median(d)*max(sx, sy):.0f} mm, 95% entro {np.percentile(d, 95)*max(sx, sy):.0f} mm")
    print("La sovrapposizione confronta con il foglio, non con la casa reale.")
    cv2.imwrite(o.uscita, ov)
    sys.exit(1 if err or visti else 0)


def main():
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    s = a.add_subparsers(dest="cmd", required=True)
    x = s.add_parser("prepara"); x.add_argument("file"); x.add_argument("uscita")
    x.add_argument("--dpi", type=int, default=300); x.add_argument("--pagina", type=int, default=1)
    x.add_argument("--angoli", help="foto: angoli del foglio x,y in pixel, 8 numeri"); x.add_argument("--foglio", help="es. 210x297")
    x.set_defaults(f=prepara)
    x = s.add_parser("rileva"); x.add_argument("immagine"); x.add_argument("--json")
    x.add_argument("--zona", type=int, nargs=4, metavar=("X0", "Y0", "X1", "Y1"), help="solo il riquadro della pianta, senza cornice e testi")
    x.add_argument("--doppia-linea", type=int, nargs=2, metavar=("MIN", "MAX"), help="cerca muri a due linee con spessore esterno tra MIN e MAX pixel")
    x.add_argument("--aperture", type=int, nargs=2, metavar=("MIN", "MAX"), help="cerca porte e finestre larghe tra MIN e MAX pixel")
    x.add_argument("--a-mano", action="store_true", help="foglio disegnato a mano o sbiadito: unisce i tratti spezzati, ma propone anche più falsi muri")
    x.add_argument("--solo-dritti", action="store_true", help="non cerca muri inclinati")
    x.add_argument("--spessore-min", type=int, default=5); x.add_argument("--lunghezza-min", type=int, default=25); x.set_defaults(f=rileva)
    x = s.add_parser("disegna"); x.add_argument("piano"); x.add_argument("uscita"); x.set_defaults(f=disegna)
    x = s.add_parser("verifica"); x.add_argument("immagine"); x.add_argument("piano"); x.add_argument("dxf"); x.add_argument("uscita")
    x.add_argument("--tolleranza-mm", type=float, default=50); x.add_argument("--lunghezza-mm", type=float, default=150); x.set_defaults(f=verifica)
    o = a.parse_args()
    usc = getattr(o, "uscita", None)
    if usc and any(isinstance(v, str) and k != "uscita" and os.path.realpath(v) == os.path.realpath(usc) for k, v in vars(o).items()):
        a.error("il file di uscita non può sostituire un file di partenza")
    o.f(o)


if __name__ == "__main__":
    main()
