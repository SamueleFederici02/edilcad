#!/usr/bin/env python3
"""Confronta un DXF con le regole di capitolato. Uscita: 0 ok, 1 problemi o parti non verificate, 2 uso errato."""
import argparse, copy, json, math, os, re, sys
from collections import Counter

MM = {1: 25.4, 2: 304.8, 4: 1.0, 5: 10.0, 6: 1000.0}
SERIE = {13, 18, 25, 35, 50, 70, 100, 140, 200}
MIN_PORTANTE = {"pieni": 150, "semipieni": 200, "forati": 240,
                "pietra squadrata": 240, "pietra listata": 400, "pietra non squadrata": 500}
SOGLIE_AL = "24/12/2026"  # aggiornare insieme ai valori e a references/edilizia-italia.md
STRUTTURA, LEGGE, CAPITOLATO, DISEGNO = "STRUTTURA", "LEGGE", "CAPITOLATO", "DISEGNO"
RIF_STRUTTURA = "Serve progetto strutturale: NTC 2018, cap. 8; DPR 380/2001, art. 65, 93, 94, 94-bis"
NTC = "NTC 2018 (DM 17/1/2018), § 4.5.4"
NTC_SISMA = "NTC 2018 (DM 17/1/2018), § 7.8.1.2"
DM_TERMICO = "DM 28/10/2025 (requisiti minimi), Allegato 1, App. B"
DM75 = "DM Sanità 5/7/1975, art. {}"
DM236 = "DM 236/1989, punto 8.1.1"
# tipo di locale: (superficie minima m2, altezza minima mm, serve la finestra apribile)
LOCALI = {"soggiorno": (14, 2700, True), "camera singola": (9, 2700, True), "camera doppia": (14, 2700, True),
          "cucina": (None, 2700, True), "cucinino": (None, 2700, True), "bagno": (None, 2400, False), "corridoio": (None, 2400, False),
          "disimpegno": (None, 2400, False), "ripostiglio": (None, 2400, False)}
U_MAX = {"parete": dict(A=.40, B=.40, C=.36, D=.32, E=.28, F=.26),
         "copertura": dict(A=.32, B=.32, C=.32, D=.26, E=.24, F=.22),
         "pavimento": dict(A=.42, B=.42, C=.38, D=.32, E=.29, F=.28)}
R_SUP = {"parete": .17, "copertura": .14, "pavimento": .21}
esiti = []
ESTERO = {"si": False}
STANZE = []  # (nome, contorno) dei locali riconosciuti, in unità del disegno
rimossi = []  # contorni di ciò che manca rispetto al disegno precedente


def dico(livello, testo, punto=None, raggio=0.0, tipo=DISEGNO, rif="", tratti=()):
    """tipo: da dove nasce la regola. rif: legge e articolo, oppure voce di capitolato."""
    if ESTERO["si"] and tipo == LEGGE:
        return  # le soglie italiane non si applicano
    esiti.append((livello, testo, punto, raggio, tipo, rif, tuple(tratti)))
    print(f"{livello:15} {testo}" + (f"  [{tipo}: {rif}]" if rif else ""))


def minimo_portante(p, regole):
    """(spessore minimo in mm, riferimento) per un pacchetto portante; (None, "") se non determinabile."""
    m = MIN_PORTANTE.get(p.get("blocco"))
    if not p.get("portante") or m is None:
        return None, ""
    ag = regole.get("ags_slv_g")
    if ag is not None and ag > 0.075 and p["blocco"] in ("pieni", "semipieni") and m < 240:
        return 240, NTC_SISMA
    return m, NTC


def strato_portante(p):
    nome = p.get("strato_portante")
    cand = [s for s in p["strati"] if s.get("spessore_mm") and (nome is None or s["nome"] == nome)]
    return max(cand, key=lambda s: s["spessore_mm"], default=None)


def trasmittanza(p, regole, cambio=None):
    """(U, limite) oppure None. cambio = {indice strato: spessore misurato}."""
    lim = U_MAX.get(p.get("tipo"), {}).get(regole.get("zona_climatica"))
    if lim is None or (regole.get("intervento_energetico") or regole.get("intervento")) != "riqualificazione":
        return None
    tot = R_SUP[p["tipo"]]
    for i, s in enumerate(p["strati"]):
        sp = (cambio or {}).get(i, s.get("spessore_mm"))
        if s.get("resistenza"):
            tot += s["resistenza"]
        elif sp is not None and s.get("lambda"):
            tot += sp / 1000 / s["lambda"]
        else:
            return None
    return 1 / tot, lim


def u_strati(p):
    """Trasmittanza della sola stratigrafia, W/m2K, o None se mancano dati."""
    # Verso un altro alloggio riscaldato entrambe le facce sono interne.
    tot = 0.26 if p.get("verso_riscaldato") else R_SUP.get(p.get("tipo"))
    for s in p["strati"]:
        if tot is None:
            return None
        if s.get("resistenza"):
            tot += s["resistenza"]
        elif s.get("spessore_mm") is not None and s.get("lambda"):
            tot += s["spessore_mm"] / 1000 / s["lambda"]
        else:
            return None
    return 1 / tot


def ponti_termici(p):
    """Aumento di U in W/m2K dovuto ai ponti termici: somma(psi x lunghezza x quota) / area. None se non calcolabile."""
    pt, area = p.get("ponti_termici"), p.get("area_intervento_m2")
    if not pt or not area:
        return None
    tot = 0.0
    for x in pt:
        if any(not isinstance(x.get(c), (int, float)) for c in ("psi", "lunghezza_m")) or not x.get("fonte") or x.get("posizione") not in ("interno", "perimetro"):
            return None
        # Quelli sul perimetro si dividono tra le due strutture che si incontrano.
        tot += x["psi"] * x["lunghezza_m"] * (0.5 if x["posizione"] == "perimetro" else 1)
    return tot / area


def u_locale(p, regole, u, extra="", punto=None, raggio=0.0):
    for n in regole.get("norme_locali", []):
        if n.get("oggetto") != "trasmittanza" or not completa(n) or n["tipo"] != p.get("tipo") or regole.get("zona_climatica") not in str(n["zona"]).split(","):
            continue
        lim, nota = n["massimo"], ""
        if p.get("posizione_isolante") in ("interno", "intercapedine") and n.get("maggiorazione_isolamento_interno"):
            lim, nota = lim * (1 + n["maggiorazione_isolamento_interno"]), f", aumentato del {n['maggiorazione_isolamento_interno']:.0%} per isolamento ({p['posizione_isolante']})"
        testo = f"{p['codice']}: {extra}U stimata {u:.3f}, limite regionale {lim:.3f} W/m2K{nota}"
        delta = ponti_termici(p) if n.get("comprende_ponti_termici") else None
        if delta is not None:
            tot = u + delta
            manca = "" if p.get("ponti_termici_completi") else ". Elenco dei ponti termici non dichiarato completo"
            liv = "AVVISO" if tot > lim else "OK" if not manca else "NON VERIFICATO"
            dico(liv, f"{p['codice']}: {extra}U media con ponti termici {tot:.3f} ({u:.3f} + {delta:.3f}), limite regionale {lim:.3f} W/m2K{nota}{manca}", punto, raggio, LEGGE, f"{n['ente']}, {n['articolo']}")
        elif u > lim:
            dico("AVVISO", testo, punto, raggio, LEGGE, f"{n['ente']}, {n['articolo']}")
        elif n.get("comprende_ponti_termici"):
            dico("NON VERIFICATO", testo + ": rientra nella sezione corrente, ma il limite comprende i ponti termici, non calcolati", punto, raggio, LEGGE, f"{n['ente']}, {n['articolo']}")
        else:
            dico("OK", testo, punto, raggio, LEGGE, f"{n['ente']}, {n['articolo']}")


def controlla_pacchetti(regole):
    ignoti, energia = [], regole.get("intervento_energetico")
    for p in regole["pacchetti"]:
        cod, strati = p["codice"], p["strati"]
        spess = [s.get("spessore_mm") for s in strati]
        for s in strati:
            if s.get("spessore_mm") is None:
                dico("NON VERIFICATO", f"{cod}: manca lo spessore di '{s['nome']}'")
            if not s.get("fonte"):
                dico("AVVISO", f"{cod}: '{s['nome']}' senza fonte")
            if s.get("lambda") and s["lambda"] > 0.065 and nome_isolante(s.get("nome", "")):
                dico("AVVISO", f"{cod}: '{s['nome']}' ha lambda {s['lambda']:g}, alto per un isolante. Controllare il valore", tipo=CAPITOLATO, rif=s.get("fonte") or cod)
        tot = p.get("spessore_totale_mm")
        if tot is not None and None not in spess:
            diff = abs(sum(spess) - tot)
            # Le differenze piccole nascono spesso da arrotondamenti o da membrane sottili.
            dico("OK" if diff <= 1 else "AVVISO" if diff <= 5 else "ERRORE", f"{cod}: somma strati {sum(spess):g} mm, totale dichiarato {tot:g} mm", tipo=CAPITOLATO, rif=p.get("fonte") or cod)
        if p.get("portante") is None:
            ignoti.append(cod)
        elif p["portante"]:
            (minimo, rif), s = minimo_portante(p, regole), strato_portante(p)
            if minimo is None or s is None:
                dico("NON VERIFICATO", f"{cod}: portante, soglia o strato resistente non disponibili", tipo=LEGGE, rif=NTC)
            else:
                t = s["spessore_mm"]
                dico("OK" if t >= minimo else "ERRORE",
                     f"{cod}: portante '{s['nome']}' previsto {t:g} mm, minimo {minimo} mm", tipo=LEGGE, rif=rif)
                h = p.get("altezza_mm")
                if h:
                    dico("OK" if h / t <= 20 else "AVVISO", f"{cod}: altezza/spessore {h/t:.1f}, massimo 20 (stima)", tipo=LEGGE, rif=NTC)
                if regole.get("ags_slv_g") is None:
                    dico("NON VERIFICATO", f"{cod}: manca ags_slv_g, minimo sismico non controllato", tipo=LEGGE, rif=NTC_SISMA)
                dico("NON VERIFICATO", f"{cod}: verifiche strutturali e sismiche, spettano allo strutturista", tipo=LEGGE, rif="NTC 2018, § 4.5 e § 7.8")
        lim = p.get("u_max")
        if lim:
            # Limite preso da un documento del lavoro, per esempio la Legge 10 per le pareti verso altri alloggi.
            u = u_strati(p)
            if u is None:
                dico("NON VERIFICATO", f"{cod}: trasmittanza non calcolabile, mancano spessori o lambda", tipo=LEGGE, rif=lim["fonte"])
            else:
                dico("OK" if u <= lim["valore"] else "ERRORE", f"{cod}: U stimata {u:.3f}, limite {lim['valore']:.2f} W/m2K (senza ponti termici)", tipo=LEGGE, rif=lim["fonte"])
        if p.get("verifica_termica") and energia in (None, "riqualificazione"):
            u = trasmittanza(p, regole)
            if u is None:
                dico("NON VERIFICATO", f"{cod}: trasmittanza, mancano tipo, zona, spessori o lambda (per le intercapedini: resistenza), o l'intervento non è una riqualificazione", tipo=LEGGE, rif=DM_TERMICO)
            else:
                dico("OK" if u[0] <= u[1] else "AVVISO",
                     f"{cod}: U stimata {u[0]:.3f}, limite {u[1]:.2f} W/m2K (zona {regole['zona_climatica']}, senza ponti termici)", tipo=LEGGE, rif=DM_TERMICO)
                u_locale(p, regole, u[0])
    if ignoti:
        dico("NON VERIFICATO", f"{', '.join(ignoti)}: non è indicato se {'è portante' if len(ignoti) == 1 else 'sono portanti'}")
    if energia not in (None, "riqualificazione") and any(p.get("verifica_termica") for p in regole["pacchetti"]):
        dico("NON VERIFICATO", f"intervento energetico '{energia}': i limiti di trasmittanza per singolo elemento non si applicano, conta il coefficiente globale H'T, che non viene calcolato. Vedere la Legge 10", tipo=LEGGE, rif=DM_TERMICO)


PER_COLORE = set()  # layer da dividere per colore: "cappotto" diventa "cappotto#43"


def colore(e):
    c = e.dxf.get("color", 256)
    lay = e.doc.layers.get(e.dxf.layer) if c in (0, 256) and e.doc and e.dxf.layer in e.doc.layers else None
    return abs(lay.dxf.color) if lay else c


CONTEGGI = {}
ZONE = {}  # id(documento) -> (x0, y0, x1, y1) in unità del disegno


def in_zona(e, z):
    """Vero se l'oggetto ha almeno un punto nel riquadro."""
    t = e.dxftype()
    try:
        if t == "LINE":
            pt = [e.dxf.start, e.dxf.end]
        elif t == "LWPOLYLINE":
            pt = list(e.vertices_in_wcs())
        elif t == "POLYLINE":
            pt = list(e.points_in_wcs())
        elif t in ("ARC", "CIRCLE"):
            pt = [e.ocs().to_wcs(e.dxf.center)]
        elif t in ("TEXT", "MTEXT", "ATTRIB"):
            pt = [e.dxf.insert]
        elif t == "DIMENSION":
            pt = [e.dxf.defpoint]
        elif t == "HATCH":
            pt = [(x[0], x[1]) for x in bordo_campitura(e)]
        else:
            return True
    except AttributeError:
        return True
    x0, y0, x1, y1 = z
    return any(x0 <= p[0] <= x1 and y0 <= p[1] <= y1 for p in pt)


def espandi(entita, layer_padre=None, liv=0, zona=None):
    if liv == 0:
        zona = ZONE.get(id(getattr(entita, "doc", None)))
    for e in entita:
        lay = e.dxf.layer
        if lay == "0" and layer_padre:
            lay = layer_padre
        if e.dxftype() == "INSERT" and liv < 8:
            for sub in (e.multi_insert() if e.mcount > 1 else [e]):
                yield from espandi(sub.virtual_entities(), lay, liv + 1, zona)
        elif zona is None or in_zona(e, zona):
            yield (f"{lay}#{colore(e)}" if PER_COLORE and lay.lower() in PER_COLORE else lay), e


def oggetti(doc):
    """Oggetti del modello non esplosi, solo quelli nel riquadro scelto."""
    z = ZONE.get(id(doc))
    return [e for e in doc.modelspace() if z is None or in_zona(e, z)]


def geometria(e):
    """Restituisce (segmenti, archi, numero di elementi non misurabili)."""
    t = e.dxftype()
    if t == "LINE":
        return [(e.dxf.start.x, e.dxf.start.y, e.dxf.end.x, e.dxf.end.y)], [], 0
    if t == "ARC":
        c = e.ocs().to_wcs(e.dxf.center)
        a, b = e.dxf.start_angle, e.dxf.end_angle
        if e.dxf.extrusion.z < 0:
            a, b = 180 - b, 180 - a
        return [], [(c.x, c.y, e.dxf.radius, a % 360, (b - a) % 360 or 360)], 0
    if t in ("LWPOLYLINE", "POLYLINE"):
        segs, archi, altri = [], [], 0
        for v in e.virtual_entities():
            s, a, n = geometria(v)
            segs += s
            archi += a
            altri += n
        return segs, archi, altri
    return [], [], int(t in ("CIRCLE", "ELLIPSE", "SPLINE", "MLINE", "SOLID", "HATCH"))


def isolante(s):
    """Vero se lo strato è un isolante: dichiarato, per conducibilità o per nome."""
    if isinstance(s.get("isolante"), bool):
        return s["isolante"]
    if s.get("lambda") and s["lambda"] <= 0.065:
        return True
    # Un lambda sbagliato non deve far sparire l'isolante dagli altri controlli; un blocco "isolante" invece è muratura.
    return nome_isolante(s.get("nome", ""))


def nome_isolante(nome):
    return bool(re.search(r"isol|sughero|\beps\b|\bxps\b|polisti|poliuret|stifer|stiffer|lana|fibra di legno|aerogel", nome, re.I)) and not re.search(r"blocc|matton|laterizi|forat|intonac|malta|calcestruzz|cemento cellul|barriera", nome, re.I)


def misura_segmenti(segs, k):
    """Per ogni segmento: (distanza in mm dal parallelo affacciato più vicino o None, x, y, lunghezza mm)."""
    import numpy as np
    v = np.array(segs, float).reshape(-1, 4) * k
    l = np.hypot(v[:, 2] - v[:, 0], v[:, 3] - v[:, 1])
    v, l = v[l > 1], l[l > 1]
    if not len(v):
        return []
    # Ordinati per direzione: si confrontano solo i quasi paralleli, così reggono anche i disegni con decine di migliaia di linee.
    ang = np.arctan2(v[:, 3] - v[:, 1], v[:, 2] - v[:, 0]) % math.pi
    ordine = np.argsort(ang, kind="stable")
    giro = np.concatenate([ang[ordine] - math.pi, ang[ordine], ang[ordine] + math.pi])
    chi = np.concatenate([ordine] * 3)
    da, a = np.searchsorted(giro, ang - 0.0021), np.searchsorted(giro, ang + 0.0021, side="right")
    mx, my = (v[:, 0] + v[:, 2]) / 2, (v[:, 1] + v[:, 3]) / 2
    mis = []
    for i, (x1, y1, x2, y2) in enumerate(v):
        c = chi[da[i]:a[i]]
        ux, uy = (x2 - x1) / l[i], (y2 - y1) / l[i]
        d = np.abs(ux * (my[c] - y1) - uy * (mx[c] - x1))
        p, q = ux * (v[c, 0] - x1) + uy * (v[c, 1] - y1), ux * (v[c, 2] - x1) + uy * (v[c, 3] - y1)
        sovr = np.minimum(l[i], np.maximum(p, q)) - np.maximum(0, np.minimum(p, q))
        par = np.abs(ux * (v[c, 3] - v[c, 1]) - uy * (v[c, 2] - v[c, 0])) <= 0.002 * l[c]
        # Se il tratto affacciato è più corto della distanza è una testata, non uno spessore.
        buoni = d[par & (d > 0.5) & (sovr > d) & (c != i)]
        mis.append((float(buoni.min()) if len(buoni) else None, mx[i] / k, my[i] / k, float(l[i])))
    return mis


def misura_archi(archi, k):
    """Come misura_segmenti, per archi concentrici con angoli sovrapposti."""
    mis = []
    for i, (cx, cy, r, a, w) in enumerate(archi):
        best = None
        for j, (px, py, q, b, z) in enumerate(archi):
            if i == j or math.hypot(cx - px, cy - py) * k > 1:
                continue
            fase = (b - a) % 360
            sovrapposti = fase < w or (a - b) % 360 < z
            d = abs(r - q) * k
            if sovrapposti and d > 0.5 and (best is None or d < best):
                best = d
        m = math.radians(a + w / 2)
        mis.append((best, cx + r * math.cos(m), cy + r * math.sin(m), r * math.radians(w) * k))
    return mis


def bordo_campitura(e):
    """Segmenti del contorno di un tratteggio o riempimento."""
    segs = []
    for p in e.paths:
        if hasattr(p, "vertices"):
            v = [(x[0], x[1]) for x in p.vertices]
            segs += [(*a, *b) for a, b in zip(v, v[1:] + v[:1])]
        else:
            segs += [(ed.start[0], ed.start[1], ed.end[0], ed.end[1]) for ed in p.edges if type(ed).__name__ == "LineEdge"]
    return segs


def leggi_layer(doc):
    per, altri, campi = {}, Counter(), {}
    for lay, e in espandi(doc.modelspace()):
        v = per.setdefault(lay.lower(), ([], []))
        if e.dxftype() == "HATCH":
            campi.setdefault(lay.lower(), []).append(bordo_campitura(e))
            continue
        s, a, n = geometria(e)
        v[0].extend(s)
        v[1].extend(a)
        altri[lay.lower()] += n
    # Un isolante è spesso disegnato solo come riempimento: allora si misura il suo bordo.
    lung = lambda segs: sum(math.hypot(x[2] - x[0], x[3] - x[1]) for x in segs)
    for lay, h in campi.items():
        bordi = [x for b in h for x in b]
        if bordi and lung(per[lay][0]) < 0.5 * lung(bordi):
            per[lay][0].extend(bordi)
        else:
            altri[lay] += len(h)
    return per, altri


def in_dxf(percorso):
    """Accetta anche un DWG: lo converte in una copia temporanea e restituisce il DXF."""
    if not percorso.lower().endswith(".dwg"):
        return percorso
    from converti_dwg import converti
    dxf, nome = converti(percorso)
    print(f"DWG convertito con {nome}: {os.path.basename(percorso)}")
    return dxf


def scala(doc, unita):
    return {"mm": 1.0, "cm": 10.0, "m": 1000.0}.get(unita) or MM.get(doc.units)


def unita_probabile(doc, k):
    """Se con l'unità dichiarata i muri hanno spessori impossibili, propone quella giusta. None se va bene o non si capisce."""
    per, _ = leggi_layer(doc)
    muri = [n for n in per if re.search(r"mur[oi]|wall|parete|pareti|tramezz", n)]
    minimo, muri = (70, muri) if muri else (30, list(per))
    mis = [(d, l) for n in muri for d, _, _, l in misura_segmenti(per[n][0], k) if d is not None]

    def quota(f):
        lunghi = [(d * f, l * f) for d, l in mis if l * f >= 400]
        tot = sum(l for _, l in lunghi)
        return sum(l for d, l in lunghi if minimo <= d <= 600) / tot if tot else 0
    if not mis:
        return None
    nomi = {1.0: "mm", 10.0: "cm", 1000.0: "m"}
    prove = sorted(((quota(u / k), n) for u, n in nomi.items() if u != k), reverse=True)
    return prove[0][1] if prove[0][0] >= 0.5 and prove[0][0] > 1.5 * quota(1) else None


def inventario(doc, k):
    """Spessori presenti per layer, senza regole: utile per capire un disegno altrui."""
    per, _ = leggi_layer(doc)
    for lay in sorted(per):
        c = Counter()
        for d, _, _, l in misura_segmenti(per[lay][0], k) + misura_archi(per[lay][1], k):
            if d is not None and d <= 1000:
                c[round(d)] += l / 2000
        if c:
            print(f"{lay}: " + ", ".join(f"{d} mm (circa {m:.1f} m)" for d, m in c.most_common(8)))


def dentro(x, y, v):
    si = False
    for (x1, y1), (x2, y2) in zip(v, v[1:] + v[:1]):
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
            si = not si
    return si


TRATTATI = ("altezza", "superficie", "porta_interna", "porta_ingresso", "aerante", "illuminante", "lato_minimo", "trasmittanza",
            "ricambi_bagno_cieco", "sottotetto_altezza_media", "sottotetto_altezza_media_servizi", "sottotetto_aeroilluminante")
SERVIZI = ("bagno", "corridoio", "disimpegno", "ripostiglio")


def locali_norme(regole, oggetto, tipo=None):
    """Regole di Regione o Comune complete di fonte: [(minimo, riferimento)]."""
    return [(n["minimo"], f"{n['ente']}, {n['articolo']}") for n in regole.get("norme_locali", [])
            if n.get("oggetto") == oggetto and completa(n) and (n.get("locale") == tipo or
               n.get("locale") is None and (tipo is None or LOCALI.get(tipo, (0, 0, False))[2]))]


def completa(n):
    if n.get("oggetto") == "trasmittanza":
        return (all(n.get(c) for c in ("ente", "articolo", "url", "letto_il")) and n.get("tipo") in U_MAX
                and n.get("zona") and isinstance(n.get("massimo"), (int, float)) and n["massimo"] > 0)
    return all(n.get(c) for c in ("ente", "articolo", "url", "letto_il")) and isinstance(n.get("minimo"), (int, float)) and n["minimo"] > 0


def controlla_progetto(regole):
    pr = regole.get("progetto") or {}
    val = lambda c: (pr.get(c) or {}).get("valore") if isinstance(pr.get(c), dict) else pr.get(c)
    if val("nazione") not in (None, "Italia"):
        dico("NON VERIFICATO", f"immobile in {val('nazione')}: le soglie di legge italiane non valgono e non sono state applicate", tipo=DISEGNO, rif="Norme del luogo da ricercare")
        ESTERO["si"] = True
        return
    if not val("comune"):
        dico("NON VERIFICATO", "Comune non indicato: regole regionali e comunali non controllate", tipo=LEGGE, rif="Da indicare nella scheda progetto")
    elif not any(completa(n) for n in regole.get("norme_locali", [])):
        dico("NON VERIFICATO", f"nessuna regola locale inserita per {val('comune')}", tipo=LEGGE, rif="Regolamento edilizio e norme regionali da ricercare")
    if not regole.get("intervento"):
        dico("NON VERIFICATO", "tipo di intervento non indicato: i limiti applicabili possono cambiare", tipo=LEGGE, rif="Da indicare nella scheda progetto")
    nazionali = {"altezza": lambda t: LOCALI[t][1], "superficie": lambda t: LOCALI[t][0], "porta_interna": lambda t: 750,
                 "porta_ingresso": lambda t: 800, "aerante": lambda t: 1 / 8}
    for n in regole.get("norme_locali", []):
        nome = f"{n.get('ente', 'ente?')}: {n.get('oggetto', 'oggetto?')}" + (f" per {n['locale']}" if n.get("locale") else "")
        if not completa(n):
            dico("NON VERIFICATO", f"{nome}: regola locale incompleta, non applicata (servono ente, minimo, articolo, url, letto_il)", tipo=LEGGE, rif=n.get("articolo") or "fonte mancante")
        elif n["oggetto"] not in TRATTATI:
            dico("NON VERIFICATO", f"{nome}: da controllare a mano", tipo=LEGGE, rif=f"{n['ente']}, {n['articolo']}")
        elif n["oggetto"] == "trasmittanza":
            continue
        elif n["oggetto"] in nazionali and (n.get("locale") in LOCALI or n.get("locale") is None and n["oggetto"] not in ("altezza", "superficie")):
            naz = nazionali[n["oggetto"]](n.get("locale"))
            if naz and n["minimo"] < naz - 1e-9:
                dico("AVVISO", f"{nome}: limite {n['minimo']:g} meno severo di quello nazionale {naz:g}, che resta applicato. Deroga da confermare", tipo=LEGGE, rif=f"{n['ente']}, {n['articolo']}")


def controlla_locali(doc, regole, k):
    """Superfici misurate sulle polilinee chiuse; altezze e finestre sono dati dichiarati nelle regole."""
    conf = regole.get("locali")
    if not conf:
        dico("NON VERIFICATO", "locali non descritti: superfici, altezze e finestre non controllate", tipo=LEGGE, rif=DM75.format("1, 2, 5"))
        return
    lay = conf["layer"].lower()
    ent = [e for e in oggetti(doc) if e.dxf.layer.lower() == lay]
    testi = [(e.dxf.insert.x, e.dxf.insert.y, (e.plain_text() if e.dxftype() == "MTEXT" else e.dxf.text).strip().lower())
             for e in ent if e.dxftype() in ("TEXT", "MTEXT")]
    aree = [list(e.vertices()) for e in ent if e.dxftype() == "LWPOLYLINE" and (e.closed or len(e) > 3 and math.dist(e[0][:2], e[-1][:2]) * k < 1) and not e.has_arc]
    dico("NON VERIFICATO", "fattore medio di luce diurna (minimo 2%) non calcolato: dipende da vetri, ostruzioni esterne e pareti", tipo=LEGGE, rif=DM75.format("5"))
    muri = None
    try:
        from shapely.geometry import Polygon
        unary_union = unione_sicura
        # Un muretto basso dentro una stanza non la divide: resta nella sua superficie.
        nomi = {s["layer"].lower() for p in regole["pacchetti"] if (p.get("altezza_mm") or 9999) >= 2000 for s in p["strati"] if s.get("layer")}
        muri = unary_union([g for v in ingombri(doc, k, lambda n: n in nomi).values() for g, _ in v]).buffer(0)
    except ImportError:
        dico("NON VERIFICATO", "manca shapely: non controllato se i muri attraversano i locali", tipo=DISEGNO)
    aree_ok, deboli, stanze = [], [], prepara_altezze(regole)
    for loc in stanze:
        nome, tipo = loc["nome"], loc["tipo"]
        if loc.get("punto"):
            # Contorni senza nome dentro: basta un punto interno, in unità del disegno.
            trov = [v for v in aree if dentro(*loc["punto"], v)]
        else:
            trov = [v for v in aree if any(t == nome.lower() and dentro(x, y, v) for x, y, t in testi)]
        if tipo not in LOCALI or len(trov) != 1:
            dico("NON VERIFICATO", f"{nome}: tipo sconosciuto o contorno non trovato in modo univoco su {conf['layer']}", tipo=LEGGE, rif=DM75.format("2"))
            continue
        v, (smin, hmin, fin) = trov[0], LOCALI[tipo]
        STANZE.append((nome, [tuple(q[:2]) for q in v]))
        area = abs(sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(v, v[1:] + v[:1]))) / 2 * k * k / 1e6
        aree_ok.append(area)
        c = (sum(a[0] for a in v) / len(v), sum(a[1] for a in v) / len(v))
        rag = 400 / k
        if muri is not None:
            dentro_m2 = muri.intersection(Polygon([(q[0] * k, q[1] * k) for q in v]).buffer(-5)).area / 1e6
            if dentro_m2 > 0.02:
                dico("ERRORE", f"{nome}: un muro occupa {dentro_m2:.2f} m2 dentro il contorno del locale. Aggiornare i contorni: superficie e rapporti sono sbagliati", c, rag, DISEGNO, "Coerenza tra muri e locali")
        if smin:
            liv, coda = con_margine_sup(area, smin)
            dico(liv, f"{nome}: {area:.2f} m2, minimo {smin} m2 per {tipo}{coda}", c, rag, LEGGE, DM75.format("2"))
        for m, r in locali_norme(regole, "superficie", tipo):
            liv, coda = con_margine_sup(area, m)
            dico(liv, f"{nome}: {area:.2f} m2, minimo locale {m:g} m2{coda}", c, rag, LEGGE, r)
        lato = lato_corto(v) * k
        for m, r in locali_norme(regole, "lato_minimo", tipo):
            dico("OK" if lato >= m - 1 else "ERRORE", f"{nome}: lato minore {lato/1000:.2f} m, minimo locale {m/1000:.2f} m", c, rag, LEGGE, r)
        if loc.get("sottotetto") and sottotetto(loc, area, tipo, regole, c, rag, v, k):
            continue
        h = loc.get("altezza_mm")
        if h is None and loc.get("piani_falda"):
            altezza_tetto(loc, v, k, hmin, [(hmin, DM75.format("1"))] + locali_norme(regole, "altezza", tipo), c, rag)
        for m, r in locali_norme(regole, "altezza", tipo) if h is not None else []:
            liv, coda = con_margine(h, m, nome, deboli=deboli)
            dico(liv, f"{nome}: altezza dichiarata {h/1000:.2f} m, minimo locale {m/1000:.2f} m{coda}", c, rag, LEGGE, r)
        if h is None and loc.get("piani_falda"):
            pass
        elif h is None:
            dico("NON VERIFICATO", f"{nome}: altezza non indicata", tipo=LEGGE, rif=DM75.format("1"))
        else:
            liv, coda = con_margine(h, hmin, nome, deboli=deboli)
            dico(liv, f"{nome}: altezza dichiarata {h/1000:.2f} m, minimo {hmin/1000:.2f} m{coda}", c, rag, LEGGE, DM75.format("1"))
        if fin:
            aeroilluminante(loc, area, regole.get("aeroilluminante", {}), c, rag, {o: locali_norme(regole, o, tipo) for o in ("aerante", "illuminante")})
        elif tipo == "bagno":
            bagno_locale(loc, area, regole, c, rag)
            if loc.get("accessibile"):
                bagno_accessibile(loc, c, rag)
            if loc.get("ventilazione_meccanica") or loc.get("finestre") or loc.get("finestra_m2"):
                dico("OK", f"{nome}: finestra o aspirazione meccanica dichiarata", c, rag, LEGGE, DM75.format("7"))
            else:
                dico("NON VERIFICATO", f"{nome}: indicare una finestra o l'aspirazione meccanica", c, rag, LEGGE, DM75.format("7"))
    controlla_abitanti(regole, aree_ok)
    stato_altezze(regole, deboli)


def altezza_tetto(loc, v, k, hmin, minimi, c, rag):
    """Stanza ordinaria con il tetto a vista: altezza media e punto più basso, dalle falde dichiarate."""
    import quantita as Q
    from shapely.geometry import Polygon
    import numpy as np
    pol = Polygon([(q[0] * k, q[1] * k) for q in v])
    media = Q.altezza_vera(loc, pol, k)
    basso = float(Q.altezze_falda(loc, np.array(pol.exterior.coords)[:, :2], k)[0].min())
    for m, r in minimi:
        liv = "OK" if basso >= m else "AVVISO" if media >= m else "ERRORE"
        coda = "" if liv != "AVVISO" else ". La media basta, il punto più basso no: chiedere al Comune come si misura"
        dico(liv, f"{loc['nome']}: tetto inclinato, altezza media {media/1000:.2f} m, punto più basso {basso/1000:.2f} m, minimo {m/1000:.2f} m{coda}", c, rag, LEGGE, r)


def controlla_abitanti(regole, aree):
    """DM 5/7/1975, art. 2: 14 m2 per i primi quattro abitanti, 10 per ognuno dei successivi."""
    n = regole.get("abitanti")
    if n and aree:
        serve = 14 * min(n, 4) + 10 * max(0, n - 4)
        dico("OK" if sum(aree) >= serve else "ERRORE", f"alloggio per {n} persone: {sum(aree):.1f} m2 nelle stanze disegnate, minimo {serve} m2", tipo=LEGGE, rif=DM75.format("2"))


def lato_corto(v):
    """Lato minore del più piccolo rettangolo che contiene il locale."""
    m = float("inf")
    for (x0, y0), (x1, y1) in zip([q[:2] for q in v], [q[:2] for q in v[1:] + v[:1]]):
        l = math.hypot(x1 - x0, y1 - y0)
        if l:
            ux, uy = (x1 - x0) / l, (y1 - y0) / l
            a, b = [q[0] * ux + q[1] * uy for q in v], [q[1] * ux - q[0] * uy for q in v]
            m = min(m, max(a) - min(a), max(b) - min(b))
    return m


def apribile(loc):
    """Superficie apribile in m2, None se i dati mancano."""
    if loc.get("finestre") is None:
        return loc.get("finestra_m2")
    try:
        return sum(w["larghezza_mm"] * w["altezza_mm"] * w["quota_apribile"] for w in loc["finestre"]) / 1e6
    except (KeyError, TypeError):
        return None


def bagno_accessibile(loc, c, rag):
    """Misure del servizio igienico accessibile dichiarate nelle regole (mm), lette dal disegno dei sanitari."""
    b, nome, rif = loc["accessibile"], loc["nome"], "DM 236/1989, punto 8.1.6"
    for chiave, testo, lo, hi in (("asse_wc_parete_mm", "asse del WC dalla parete laterale", 400, None), ("accostamento_wc_mm", "spazio di fianco al WC, dal suo asse", 1000, None),
                                  ("bordo_wc_mm", "bordo anteriore del WC dalla parete dietro", 750, 800), ("fronte_lavabo_mm", "spazio davanti al lavabo", 800, None)):
        v = b.get(chiave)
        lim = f"minimo {lo / 10:g} cm" if hi is None else f"previsti {lo / 10:g}-{hi / 10:g} cm"
        if v is None:
            dico("NON VERIFICATO", f"{nome}: {testo} non indicato, {lim}", c, rag, LEGGE, rif)
        else:
            # Un simbolo di blocco mostra dove sta il sanitario, non le sue misure vere: lo scarto va chiarito.
            simbolo = b.get("da_simbolo")
            dico("OK" if v >= lo and (hi is None or v <= hi) else "AVVISO" if simbolo else "ERRORE", f"{nome}: {testo} {v / 10:g} cm, {lim}" + (" (misurato sul simbolo del sanitario)" if simbolo else ""), c, rag, LEGGE, rif)
    dico("NON VERIFICATO", f"{nome}: spazio di manovra della carrozzina, maniglioni e altezze dei sanitari da controllare a mano", c, rag, LEGGE, rif)


def bagno_locale(loc, area, regole, c, rag):
    nome, a = loc["nome"], apribile(loc)
    if a:
        for m, r in locali_norme(regole, "aerante", "bagno"):
            if a >= area * m:
                dico("OK", f"{nome}: finestra apribile {a:.2f} m2, minimo locale {area*m:.2f} m2", c, rag, LEGGE, r)
            else:
                dico("NON VERIFICATO" if loc.get("ventilazione_meccanica") else "ERRORE", f"{nome}: finestra apribile {a:.2f} m2, minimo locale {area*m:.2f} m2" + (", vale solo con l'aspirazione meccanica" if loc.get("ventilazione_meccanica") else ""), c, rag, LEGGE, r)
        return
    for m, r in locali_norme(regole, "ricambi_bagno_cieco", "bagno"):
        ric = loc.get("ricambi_ora")
        if ric is None:
            dico("NON VERIFICATO", f"{nome}: senza finestra, indicare i ricambi d'aria dell'aspirazione (minimo {m:g} l'ora)", c, rag, LEGGE, r)
        else:
            dico("OK" if ric >= m else "ERRORE", f"{nome}: aspirazione {ric:g} ricambi l'ora, minimo locale {m:g}", c, rag, LEGGE, r)


MARGINE_MM, MARGINE_SUP = 30, 0.02


def prepara_altezze(regole):
    """Toglie dalle altezze gli strati ancora da posare. `altezze`: {"stato": "finite" o "grezze", "da_togliere_mm": n, "fonte": ...};
    una stanza può avere il suo "da_togliere_mm". Restituisce le stanze da controllare, senza toccare le regole."""
    elenco = copy.deepcopy(regole["locali"]["elenco"])
    a = regole.get("altezze") or {}
    for loc in elenco:
        d = loc.get("da_togliere_mm", a.get("da_togliere_mm")) or 0
        for n in ("altezza_mm", "altezza_media_mm"):
            if loc.get(n) is not None:
                loc[n] -= d
        for f in loc.get("piani_falda") or []:
            for q in ("alta", "bassa"):
                if isinstance(f.get(q), dict) and f[q].get("h_mm") is not None:
                    f[q]["h_mm"] -= d
        for f in loc.get("falde") or []:
            for n in ("altezza_min_mm", "altezza_max_mm"):
                if f.get(n) is not None:
                    f[n] -= d
    return elenco


def stato_altezze(regole, deboli):
    """Una sola riga su che cosa rappresentano le altezze scritte."""
    a = regole.get("altezze") or {}
    d, fonte = a.get("da_togliere_mm") or 0, a.get("fonte") or "Indicare la fonte delle altezze"
    if a.get("stato") == "finite" or d:
        dico("OK", "altezze finite" + (f", tolti {d / 10:g} cm di strati ancora da posare" if d else ""), rif=fonte)
    else:
        coda = " Meno di 3 cm di margine: " + ", ".join(deboli) + "." if deboli else ""
        dico("NON VERIFICATO", ("altezze al grezzo: indicare quanti centimetri tolgono soffitto, isolante e pavimento." if a.get("stato") == "grezze"
             else "non è indicato se le altezze sono finite o al grezzo, prima di isolante, cartongesso e pavimento.") + coda, rif="Altezze da confermare")


def con_margine(valore, minimo, nome=None, deboli=None):
    """Livello e coda per un'altezza in mm. Un valore uguale al minimo è normale (2,70 m) se l'altezza è quella finita."""
    if valore < minimo:
        return "ERRORE", ""
    m = valore - minimo
    if m < MARGINE_MM:
        if deboli is not None and nome not in deboli:
            deboli.append(nome)
        if m >= 0.5:
            return "AVVISO", f". Passa per soli {m / 10:.1f} cm: misurare sul posto prima di chiudere il soffitto"
    return "OK", ""


def con_margine_sup(valore, minimo):
    """Come sopra per superfici e finestre: sotto il 2% bastano l'intonaco o un telaio più grosso."""
    if valore < minimo:
        return "ERRORE", ""
    if valore < minimo * (1 + MARGINE_SUP):
        return "AVVISO", ". Margine sotto il 2%: intonaco, rivestimenti o telaio possono bastare a non rientrare"
    return "OK", ""


def perdita_ammessa(loc, minimo, contorno, k):
    """Quanti mm di altezza si possono perdere prima che la media sulle falde scenda sotto il minimo (al massimo 300)."""
    giu, su = 0, 300
    if media_piani(loc["piani_falda"], contorno, k, su)[0] >= minimo:
        return su
    while su - giu > 1:
        q = (giu + su) / 2
        giu, su = (q, su) if media_piani(loc["piani_falda"], contorno, k, q)[0] >= minimo else (giu, q)
    return giu


def media_piani(piani, contorno, k, meno=0):
    """Media sul contorno reale quando più falde si incontrano: in ogni punto vale la falda più bassa.
    Ogni piano: "alta" e "bassa" con {"punto": [x, y], "h_mm": ...}, uno di fronte all'altro lungo la pendenza."""
    import numpy as np
    from shapely import contains_xy
    from shapely.geometry import Polygon
    pol = Polygon([q[:2] for q in contorno])
    x0, y0, x1, y1 = pol.bounds
    passo = max(20 / k, math.sqrt((x1 - x0) * (y1 - y0) / 400000))
    x, y = np.meshgrid(np.arange(x0 + passo / 2, x1, passo), np.arange(y0 + passo / 2, y1, passo))
    x, y = x.ravel(), y.ravel()
    q = contains_xy(pol, x, y)
    x, y, h = x[q], y[q], None
    try:
        for f in piani:
            (ax, ay), (bx, by) = f["alta"]["punto"], f["bassa"]["punto"]
            l2 = (bx - ax) ** 2 + (by - ay) ** 2
            t = np.maximum(0, ((x - ax) * (bx - ax) + (y - ay) * (by - ay)) / l2)
            z = f["alta"]["h_mm"] - (f["alta"]["h_mm"] - f["bassa"]["h_mm"]) * t
            h = z if h is None else np.minimum(h, z)
    except (KeyError, TypeError, ValueError, ZeroDivisionError):
        return None, ""
    h = h - meno
    h = h[h >= 1800]
    return (float(h.mean()) if len(h) else 0), "calcolata sulle falde oltre 1,80 m"


def altezza_media(loc, contorno=None, k=1.0):
    """Altezza media della parte più alta di 1,80 m: volume / superficie. Le falde hanno pendenza costante."""
    if loc.get("piani_falda"):
        return media_piani(loc["piani_falda"], contorno, k)
    falde = loc.get("falde")
    if not falde:
        return loc.get("altezza_media_mm"), "dichiarata"
    vol = sup = 0.0
    for f in falde:
        a, b, l = f.get("altezza_min_mm"), f.get("altezza_max_mm"), f.get("larghezza_mm")
        if None in (a, b, l) or b < a or l <= 0:
            return None, ""
        prof = f.get("lunghezza_mm") or 1000
        if b <= 1800:
            continue
        basso = max(a, 1800)
        utile = l if a >= 1800 else l * (b - 1800) / (b - a)
        sup += utile * prof
        vol += utile * prof * (basso + b) / 2
    return (vol / sup, "calcolata oltre 1,80 m") if sup else (0, "calcolata oltre 1,80 m")


def sottotetto(loc, area, tipo, regole, c, rag, contorno=None, k=1.0):
    """Recupero di sottotetti esistenti con regole locali. Falso se non ce ne sono: valgono i limiti ordinari."""
    nome = loc["nome"]
    norme = locali_norme(regole, "sottotetto_altezza_media" + ("_servizi" if tipo in SERVIZI else ""), "sottotetto")
    if not norme:
        return False
    fonte = (regole.get("recupero_sottotetto") or {}).get("fonte")
    if not regole.get("_regime_detto"):
        regole["_regime_detto"] = True
        if fonte:
            dico("OK", "applicato il regime del recupero dei sottotetti, indicato dal tecnico nella pratica", tipo=LEGGE, rif=fonte)
        else:
            dico("NON VERIFICATO", "applicato il regime del recupero dei sottotetti. Confermare con il Comune che edificio, data e intervento vi rientrino", tipo=LEGGE, rif=norme[0][1])
    h, come = altezza_media(loc, contorno, k)
    for m, r in norme:
        if h is None:
            dico("NON VERIFICATO", f"{nome}: indicare le falde (altezza minima, massima e larghezza) o altezza_media_mm", c, rag, LEGGE, r)
        else:
            liv, coda = con_margine(h, m)
            if h >= m and loc.get("piani_falda"):
                # La media scende meno dell'altezza: conta quanti centimetri si possono perdere davvero.
                q = perdita_ammessa(loc, m, contorno, k)
                liv, coda = ("AVVISO", f". Margine minimo: basta perdere {q / 10:.1f} cm tra soffitto e pavimento per non rientrare. Misurare sul posto prima di chiudere") if q < MARGINE_MM else ("OK", "")
            dico(liv, f"{nome}: altezza media {come} {h/1000:.2f} m, minimo {m/1000:.2f} m{coda}", c, rag, LEGGE, r)
    if tipo in LOCALI and LOCALI[tipo][2]:
        a = apribile(loc)
        falda = locali_norme(regole, "sottotetto_aeroilluminante", "sottotetto") if loc.get("finestre_in_falda") else []
        for m, r in falda or [(1 / 8, DM75.format("5"))]:
            if a is None:
                dico("NON VERIFICATO", f"{nome}: finestre non indicate", c, rag, LEGGE, r)
            else:
                liv, coda = con_margine_sup(a, area * m)
                dico(liv, f"{nome}: apertura {a:.2f} m2, minimo 1/{1/m:g} = {area*m:.2f} m2{coda}", c, rag, LEGGE, r)
    elif tipo == "bagno":
        bagno_locale(loc, area, regole, c, rag)
    return True


def aeroilluminante(loc, area, conf, c, rag, norme):
    """Rapporto illuminante (luce) e aerante (parte apribile) rispetto al pavimento misurato."""
    nome, lista = loc["nome"], loc.get("finestre")
    rif = DM75.format("5")
    if lista is None:
        f = loc.get("finestra_m2")
        if f is None:
            dico("NON VERIFICATO", f"{nome}: finestre non indicate, rapporto aeroilluminante non calcolato", c, rag, LEGGE, rif)
            return
        luce = aria = f
    else:
        luce = aria = 0.0
        taglio = conf.get("escludi_sotto_mm", 0)
        for w in lista:
            if w.get("larghezza_mm") is None or w.get("altezza_mm") is None or (taglio and w.get("davanzale_mm") is None):
                dico("NON VERIFICATO", f"{nome}: misure incomplete della finestra '{w.get('nome', '?')}', rapporto non calcolato", c, rag, LEGGE, rif)
                return
            lorda = w["larghezza_mm"] * w["altezza_mm"] / 1e6
            # Alcuni regolamenti locali non contano la parte bassa delle portefinestre.
            utile = w["larghezza_mm"] * max(0, w["altezza_mm"] - max(0, taglio - w.get("davanzale_mm", 0))) / 1e6
            # Il vetro è minore del vano: senza dato si usa il vano e lo si dichiara.
            luce += min(utile, w["vetro_m2"]) if w.get("vetro_m2") is not None else utile
            apre = w.get("quota_apribile")
            if apre is None:
                dico("NON VERIFICATO", f"{nome}: indicare quota_apribile (da 0 a 1) della finestra '{w.get('nome', '?')}'", c, rag, LEGGE, rif)
                return
            aria += lorda * apre
        if any(w.get("vetro_m2") is None for w in lista):
            dico("AVVISO", f"{nome}: luce stimata sul vano della finestra, il vetro reale è minore", c, rag, DISEGNO, "Misurare la superficie vetrata")

    def esito(cosa, valore, minimo, fonte, livello="ERRORE", tipo=LEGGE):
        rapp = f"1/{area/valore:.1f}" if valore else "0"
        liv, coda = con_margine_sup(valore + 1e-9, area * minimo)
        dico(livello if liv == "ERRORE" else liv,
             f"{nome}: {cosa} {rapp} ({valore:.2f} m2 su {area:.2f}), minimo 1/{1/minimo:g} = {area*minimo:.2f} m2{coda}", c, rag, tipo, fonte)

    esito("superficie finestrata apribile", aria, 1 / 8, rif)
    for m, r in norme["aerante"]:
        esito("rapporto aerante locale", aria, m, r)
    for m, r in norme["illuminante"]:
        esito("rapporto illuminante locale", luce, m, r)
    if not norme["illuminante"]:
        esito("rapporto illuminante", luce, 1 / 8, "Valore di riferimento: verificare il regolamento edilizio comunale", "AVVISO", DISEGNO)


def controlla_porte(doc, regole, k):
    """Ogni LINE sui layer indicati rappresenta la luce netta di una porta."""
    conf = regole.get("porte")
    if conf and conf.get("layer_ante"):
        # Porte disegnate con l'arco dell'anta: il raggio è circa la luce, non la luce netta misurata.
        n = Counter()
        for lay, e in espandi(doc.modelspace()):
            if lay.lower() != conf["layer_ante"].lower() or e.dxftype() != "ARC":
                continue
            x, y, r0, _, giro = geometria(e)[1][0]
            r = r0 * k
            if 450 <= r <= 1300 and 70 <= giro <= 100:
                n[round(r)] += 1
                if r < 749.5:
                    dico("AVVISO", f"porta con anta di {r:.0f} mm: luce netta sotto 750 mm, vicino a ({x:.3f}, {y:.3f})", (x, y), 300 / k, LEGGE, DM236)
        if n:
            dico("NON VERIFICATO", "porte riconosciute dall'arco: " + ", ".join(f"{q} da {r} mm" for r, q in sorted(n.items())) + ". Misurare la luce netta", tipo=LEGGE, rif=DM236)
        else:
            dico("NON VERIFICATO", f"nessun arco di porta su {conf['layer_ante']}", tipo=LEGGE, rif=DM236)
        if not (conf.get("layer_ingresso") or conf.get("layer_interne")):
            return
    if not conf:
        dico("NON VERIFICATO", "porte non descritte: luce netta non controllata", tipo=LEGGE, rif=DM236)
        return
    for chiave, minimo, nome in (("layer_ingresso", 800, "porta di ingresso"), ("layer_interne", 750, "porta interna")):
        linee = [e for e in oggetti(doc) if e.dxftype() == "LINE" and e.dxf.layer.lower() == str(conf.get(chiave)).lower()]
        if not linee:
            dico("NON VERIFICATO", f"{nome}: nessuna luce netta disegnata", tipo=LEGGE, rif=DM236)
        for e in linee:
            l, m = e.dxf.start.distance(e.dxf.end) * k, e.dxf.start.lerp(e.dxf.end)
            dico("OK" if l >= minimo - 0.5 else "ERRORE", f"{nome}: luce netta {l:.0f} mm, minimo {minimo} mm, vicino a ({m.x:.3f}, {m.y:.3f})", (m.x, m.y), 300 / k, LEGGE, DM236)
            for lim, r in locali_norme(regole, "porta_ingresso" if minimo == 800 else "porta_interna"):
                dico("OK" if l >= lim - 0.5 else "ERRORE", f"{nome}: luce netta {l:.0f} mm, minimo locale {lim:g} mm, vicino a ({m.x:.3f}, {m.y:.3f})", (m.x, m.y), 300 / k, LEGGE, r)


def controlla_quote(doc, k, tol):
    n = 0
    for e in oggetti(doc):
        if e.dxftype() != "DIMENSION" or e.dimtype not in (0, 1):
            continue
        n += 1
        p = e.dxf.get("text_midpoint") or e.dxf.defpoint
        reale = abs(e.get_measurement()) * k
        fattore = abs(e.override().get("dimlfac", 1) or 1)
        # Una potenza di dieci serve di solito a mostrare cm o m: è lecita.
        if abs(math.log10(fattore) - round(math.log10(fattore))) > 1e-6:
            dico("AVVISO", f"quota con fattore di scala {fattore:g} (misura reale {reale:.1f} mm)", (p.x, p.y), 200 / k)
        testo = e.dxf.get("text", "")
        if testo in ("", "<>") or "<>" in testo:
            continue
        num = re.fullmatch(r"\s*(\d+(?:[.,]\d+)?)\s*(mm|cm|m)?\s*", testo)
        if not num:
            dico("NON VERIFICATO", f"quota con testo '{testo}', misura reale {reale:.1f} mm", (p.x, p.y), 200 / k)
            continue
        s = num[1].replace(",", ".")
        mezzo = 0.5 * 10 ** -(len(s.split(".")[1]) if "." in s else 0)
        fatt = {"mm": [1], "cm": [10], "m": [1000]}.get(num[2], [1, 10, 1000])
        # Una quota intera in centimetri è arrotondata: 402 per 402,4 cm è giusta.
        if not any(abs(float(s) * f - reale) <= max(tol, mezzo * f + 0.1 if f == 10 or f > 1 and "." in s else 0) for f in fatt):
            dico("ERRORE", f"quota scritta '{testo}', misura reale {reale:.1f} mm", (p.x, p.y), 200 / k, DISEGNO, "Coerenza tra quota e geometria")
    CONTEGGI["quote"] = n
    print(f"Quote lineari esaminate: {n}")


def lati_uniti(doc, k, layer, segs):
    """Muri disegnati a pezzi che si toccano: restituisce i lati del contorno unito, senza le giunte interne.
    Una giunta non è una faccia: contarla fa misurare spessori che non esistono."""
    try:
        from shapely.geometry import Polygon
        from shapely.strtree import STRtree
    except ImportError:
        return segs
    pezzi, resto = [], []
    for lay, e in espandi(doc.modelspace()):
        if lay.lower() != layer or e.dxftype() == "HATCH":
            continue
        s, a, _ = geometria(e)
        if e.dxftype() == "LWPOLYLINE" and not a and len(s) >= 3 and (e.closed or math.dist(s[0][:2], s[-1][2:]) * k < 1):
            pol = Polygon([(x[0] * k, x[1] * k) for x in s])
            # Un contorno largo più di 60 cm è un perimetro o una stanza, non un pezzo di muro.
            if pol.is_valid and pol.area and pol.buffer(-300).is_empty:
                pezzi.append((pol, s))
                continue
        resto += s
    if len(pezzi) < 2:
        return segs
    pol = [q for q, _ in pezzi]
    albero, vicini = STRtree(pol), {i: set() for i in range(len(pol))}
    for i, q in enumerate(pol):
        for j in albero.query(q):
            if j > i:
                comune = q.boundary.intersection(pol[j].boundary).length
                sopra = q.intersection(pol[j]).area
                # Contatto lungo un lato, senza sovrapposizione vera: i muri doppi restano visibili agli altri controlli.
                if comune > 1 and sopra < 0.02 * min(q.area, pol[j].area):
                    vicini[i].add(int(j)); vicini[int(j)].add(i)
    visti = set()
    for i in vicini:
        if i in visti:
            continue
        gruppo, coda = set(), [i]
        while coda:
            n = coda.pop()
            if n not in gruppo:
                gruppo.add(n); coda += vicini[n] - gruppo
        visti |= gruppo
        if len(gruppo) == 1:
            resto += pezzi[i][1]
            continue
        u = unione_sicura([pol[n] for n in gruppo]).simplify(0.5)
        for g in getattr(u, "geoms", [u]):
            for an in [g.exterior, *g.interiors]:
                c = list(an.coords)
                resto += [(a[0] / k, a[1] / k, b[0] / k, b[1] / k) for a, b in zip(c, c[1:])]
    return resto


def controlla_dxf(doc, regole, k):
    print(f"Unità: 1 = {k:g} mm")
    for nome, r in regole.get("layer", {}).items():
        if nome not in doc.layers:
            dico("ERRORE", f"layer {nome} assente")
            continue
        atteso, lw = round(r["linea_mm"] * 100), doc.layers.get(nome).dxf.lineweight
        testo = "Predefinito" if lw < 0 else f"{lw/100:.2f} mm"
        dico("OK" if lw == atteso else "ERRORE", f"layer {nome}: linea {testo}, prevista {atteso/100:.2f} mm", tipo=DISEGNO, rif=r.get("fonte", "Convenzione di studio, serie UNI EN ISO 128"))
        if atteso not in SERIE:
            dico("AVVISO", f"layer {nome}: {atteso/100:.2f} mm non è nella serie ISO 128")
    forzati, zero = Counter(), 0
    for e in oggetti(doc):
        zero += e.dxf.layer == "0" and e.dxftype() != "INSERT"
        if e.dxf.lineweight != -1:
            forzati[e.dxf.layer] += 1
    per_layer, altri = leggi_layer(doc)
    for lay, n in forzati.items():
        dico("AVVISO", f"layer {lay}: {n} oggetti con spessore di linea non DaLayer")
    if zero:
        dico("AVVISO", f"{zero} oggetti sul layer 0")
    tol = regole.get("tolleranza_mm", 2)
    attesi = {}
    mancano = []
    for p in regole["pacchetti"]:
        if p.get("demolito"):
            continue  # sta nel disegno dello stato di fatto
        senza = [s["nome"] for s in p["strati"] if not s.get("layer")]
        for s in p["strati"]:
            if s.get("layer") and s.get("spessore_mm") is not None:
                attesi.setdefault(s["layer"], []).append((p, s))
        if senza:
            mancano.append(f"{p['codice']} ({', '.join(senza)})")
    if mancano:
        dico("NON VERIFICATO", "strati senza layer, spessore non misurato nel disegno: " + "; ".join(mancano))
    infissi = None
    telai = [q for n, (sg, _) in per_layer.items() if re.search(r"infiss|serrament|finestr|window|glaz", n) for q in sg]
    if telai:
        try:
            from shapely.geometry import MultiLineString
            infissi = MultiLineString([(q[:2], q[2:]) for q in telai])
        except ImportError:
            pass
    for lay, voci in attesi.items():
        previsti = sorted({s["spessore_mm"] for _, s in voci})
        eti = ", ".join(f"{p['codice']} '{s['nome']}'" for p, s in voci) + f" ({lay})"
        fonte = "; ".join(sorted({s.get("fonte") or "fonte non indicata" for _, s in voci}))
        testo = " o ".join(f"{p:g}" for p in previsti)
        segs, archi = per_layer.get(lay.lower(), ([], []))
        segs = lati_uniti(doc, k, lay.lower(), segs)
        massimo = max(3 * previsti[-1], previsti[-1] + 200)
        buoni, diversi, soli = Counter(), {}, []
        # Dal punto medio al segmento, per evidenziare sulla pianta tutto il muro e non un punto solo.
        lato = {(round((a[0] + a[2]) / 2 * k), round((a[1] + a[3]) / 2 * k)): tuple(a) for a in segs}
        evidenzia = lambda gruppo: [lato[q] for q in ((round(g[1] * k), round(g[2] * k)) for g in gruppo) if q in lato]
        tutte = misura_segmenti(segs, k) + misura_archi(archi, k)
        # Spessore più frequente sui lati lunghi: serve a riconoscere i pezzi corti anche quando è diverso dal previsto.
        lunghi = Counter()
        for d, _, _, l in tutte:
            if d is not None and l > 3 * d:
                lunghi[round(d)] += l
        noti = [*previsti, *([lunghi.most_common(1)[0][0]] if lunghi else [])]
        for d, x, y, l in tutte:
            # Pezzo di muro più corto del suo spessore: si misura la sua lunghezza, non lo spessore, che è l'altro lato ed è giusto.
            if d is not None and d < l and any(abs(p - l) <= tol for p in noti) and sum(abs(l2 - d) <= tol and math.hypot(x2 - x, y2 - y) * k < l for _, x2, y2, l2 in tutte) >= 2:
                continue
            if d is None or d > massimo:
                # Le testate sono lunghe quanto lo spessore: un lato più lungo senza faccia opposta va segnalato.
                if l > 1.5 * previsti[-1]:
                    soli.append((l, x, y))
                continue
            vicino = min(previsti, key=lambda p: abs(p - d))
            if abs(vicino - d) <= tol:
                buoni[vicino] += 1
            else:
                diversi.setdefault(round(d), []).append((d, x, y, l))
            if len(voci) == 1:
                p, s = voci[0]
                m, rif = minimo_portante(p, regole)
                if m and s is strato_portante(p) and d < m - 0.5:
                    dico("ERRORE", f"{p['codice']}: muro portante disegnato {d:.0f} mm, minimo {m} mm, vicino a ({x:.3f}, {y:.3f})", (x, y), 2 * previsti[-1] / k, LEGGE, rif)
                if p.get("verifica_termica") and vicino - d > tol:
                    u = trasmittanza(p, regole, {p["strati"].index(s): d})
                    if u and u[0] > u[1]:
                        dico("AVVISO", f"{p['codice']}: con '{s['nome']}' a {d:.0f} mm, U stimata {u[0]:.3f}, limite {u[1]:.2f} W/m2K, vicino a ({x:.3f}, {y:.3f})", (x, y), 2 * previsti[-1] / k, LEGGE, DM_TERMICO)
        if len(soli) > 3:
            l, x, y = max(soli)
            soli = []
            dico("NON VERIFICATO", f"{eti}: più lati senza faccia opposta, il più lungo di {l:.0f} mm vicino a ({x:.3f}, {y:.3f})", (x, y), previsti[-1] / k)
        for l, x, y in soli:
            dico("NON VERIFICATO", f"{eti}: lato di {l:.0f} mm senza faccia opposta, vicino a ({x:.3f}, {y:.3f})", (x, y), previsti[-1] / k)
        # Accanto a finestre e porte l'isolante gira verso il telaio ed è più sottile per forza:
        # lo spessore del muro lì non vale. Sono lati corti che toccano quasi un infisso.
        risvolti = []
        if infissi is not None and all(isolante(s) for _, s in voci):
            from shapely.geometry import LineString
            corti = []
            for gruppo in diversi.values():
                for g in gruppo:
                    q = lato.get((round(g[1] * k), round(g[2] * k)))
                    if g[0] < previsti[0] and g[3] <= 400 and q:
                        corti.append((g, LineString([(q[0], q[1]), (q[2], q[3])])))
            presi = [(g, l) for g, l in corti if l.distance(infissi) * k <= 60]
            # Lo spigolo dove il risvolto gira sul muro: stesso spessore e a contatto.
            presi += [(g, l) for g, l in corti if l.distance(infissi) * k > 60
                      and any(abs(g[0] - h[0]) <= 1 and l.distance(m) * k <= 1 for h, m in presi)]
            risvolti = [g for g, _ in presi]
            tolti = {id(g) for g in risvolti}
            diversi = {ch: r for ch, gruppo in diversi.items() if (r := [g for g in gruppo if id(g) not in tolti])}
        if risvolti:
            d, x, y, l = max(risvolti, key=lambda g: g[3])
            sp = sorted({round(g[0]) for g in risvolti})
            dico("NON VERIFICATO", f"{eti}: risvolti accanto agli infissi, {' - '.join(f'{v}' for v in (sp[:1] + sp[-1:] if len(sp) > 1 else sp))} mm, vicino a ({x:.3f}, {y:.3f})", (x, y), previsti[-1] / k, CAPITOLATO, fonte, evidenzia(risvolti))
        for gruppo in diversi.values():
            # Più isolante del previsto isola meglio: è da segnalare, non è un errore. Meno isolante resta un errore.
            piu = all(isolante(s) for _, s in voci) and min(g[0] for g in gruppo) > previsti[-1]
            liv, coda = ("AVVISO", ". Isolante più spesso del previsto") if piu else ("ERRORE", "")
            if len(gruppo) == 1:
                for d, x, y, l in gruppo:
                    dico(liv, f"{eti}: misurati {d:.1f} mm, previsti {testo} mm, vicino a ({x:.3f}, {y:.3f}){coda}", (x, y), previsti[-1] / k, CAPITOLATO, fonte, evidenzia([(d, x, y, l)]))
                continue
            # Lo stesso scarto ripetuto è un solo problema: una riga, con il punto più lungo.
            d, x, y, l = max(gruppo, key=lambda g: g[3])
            dico(liv, f"{eti}: misurati {d:.1f} mm, previsti {testo} mm, su {len(gruppo)} lati (circa {sum(g[3] for g in gruppo)/2000:.1f} m), per esempio vicino a ({x:.3f}, {y:.3f}){coda}", (x, y), previsti[-1] / k, CAPITOLATO, fonte, evidenzia(gruppo))
        for p, n in buoni.items():
            dico("OK", f"{eti}: {p:g} mm su {n} lati misurati", tipo=CAPITOLATO, rif=fonte)
        for p in previsti:
            if p not in buoni:
                dico("NON VERIFICATO", f"{eti}: nessun lato da {p:g} mm trovato")
        if len(previsti) > 1:
            dico("AVVISO", f"layer {lay}: spessori diversi insieme, non si distingue quale pacchetto sia nel posto giusto")
        if altri[lay.lower()]:
            dico("NON VERIFICATO", f"{eti}: {altri[lay.lower()]} oggetti non misurabili (retini, spline, cerchi...)")
    controlla_quote(doc, k, tol)
    controlla_locali(doc, regole, k)
    controlla_porte(doc, regole, k)


COLORI = {"ERRORE": 1, "AVVISO": 30, "NON VERIFICATO": 6}


def ingombri(doc, k, scegli):
    """Ingombro in mm di muri e pilastri: {layer: [(poligono, spessore)]}. Riempie lo spazio tra facce affacciate."""
    from shapely.geometry import Point, Polygon
    from shapely.ops import polygonize
    facce, archi, fuori = {}, {}, {}
    for lay, e in espandi(doc.modelspace()):
        lay = lay.lower()
        if not scegli(lay):
            continue
        if e.dxftype() == "CIRCLE" and e.dxf.radius * k <= 600:
            c = e.ocs().to_wcs(e.dxf.center)
            fuori.setdefault(lay, []).append((Point(c.x * k, c.y * k).buffer(e.dxf.radius * k), 2 * e.dxf.radius * k))
            continue
        s, a, _ = geometria(e)
        s = [tuple(v * k for v in x) for x in s]
        if e.dxftype() == "LWPOLYLINE" and not a and len(s) >= 3:
            pol = Polygon([x[:2] for x in s])
            x0, y0, x1, y1 = pol.bounds
            chiusa = e.closed or math.dist(s[0][:2], s[-1][2:]) < 1
            # Pilastri e tratti tozzi: la figura chiusa piccola è tutta piena.
            tozza = max(x1 - x0, y1 - y0) <= 600 or pol.area > 0.8 * (x1 - x0) * (y1 - y0)
            if chiusa and pol.is_valid and tozza and max(x1 - x0, y1 - y0) <= 1200:
                fuori.setdefault(lay, []).append((pol, min(x1 - x0, y1 - y0)))
                continue
            # Sagoma chiusa di uno o più muri: è tutta piena, angoli e incroci compresi.
            # Se resta qualcosa togliendo 60 cm di spessore è un locale o un perimetro, non un muro.
            if chiusa and pol.is_valid and pol.buffer(-300).is_empty:
                spesso = pol.buffer(-74.7, join_style=2).buffer(75.2, join_style=2).intersection(pol)
                for zona, minimo in ((spesso, True), (pol.difference(spesso), False)):
                    for g in getattr(zona, "geoms", [zona]):
                        if g.geom_type == "Polygon" and g.area > 100:
                            sp = 2 * g.area / g.length
                            fuori.setdefault(lay, []).append((g, max(sp, 150) if minimo else min(sp, 149)))
                continue
        facce.setdefault(lay, []).extend(s)
        archi.setdefault(lay, []).extend(tuple(v * k for v in x[:3]) + x[3:] for x in a)
    for lay, segs in facce.items():
        segs = [(*s, math.hypot(s[2] - s[0], s[3] - s[1])) for s in segs]
        segs = [s for s in segs if s[4] > 1]
        # Pilastri disegnati con linee sciolte: riquadri chiusi, quasi quadrati, da 15 a 80 cm.
        corti = {tuple(sorted(((round(s[0]), round(s[1])), (round(s[2]), round(s[3]))))) for s in segs if 149 <= s[4] <= 801}
        for pol in polygonize([list(c) for c in corti]):
            v = list(pol.minimum_rotated_rectangle.exterior.coords)
            lati = sorted((math.dist(v[0], v[1]), math.dist(v[1], v[2])))
            if lati[0] >= 149 and lati[1] <= 801 and lati[1] <= 1.5 * lati[0] and pol.area > 0.8 * lati[0] * lati[1]:
                fuori.setdefault(lay, []).append((pol, lati[0]))
        for i, (x1, y1, x2, y2, l) in enumerate(segs):
            ux, uy = (x2 - x1) / l, (y2 - y1) / l
            cand = []
            for j, (a1, b1, a2, b2, m) in enumerate(segs):
                if i == j or abs(ux * (b2 - b1) - uy * (a2 - a1)) / m > 0.002:
                    continue
                d = ux * ((b1 + b2) / 2 - y1) - uy * ((a1 + a2) / 2 - x1)
                q = sorted((ux * (a1 - x1) + uy * (b1 - y1), ux * (a2 - x1) + uy * (b2 - y1)))
                da, a = max(0, q[0]), min(l, q[1])
                if 0.5 < abs(d) <= 1000 and a - da > abs(d):
                    cand.append((abs(d), d, da, a))
            if not cand:
                continue
            minimo = min(cand)[0]
            for ad, d, da, a in cand:
                if ad <= minimo * 1.2:
                    pt = lambda s, h: (x1 + ux * s - uy * h, y1 + uy * s + ux * h)
                    fuori.setdefault(lay, []).append((Polygon([pt(da, 0), pt(a, 0), pt(a, d), pt(da, d)]), ad))
    for lay, elenco in archi.items():
        for i, (cx, cy, r, a, w) in enumerate(elenco):
            for px, py, q, b, z in elenco:
                if q <= r or q - r > 1000 or math.hypot(cx - px, cy - py) > 1:
                    continue
                ini = 0 if (a - b) % 360 < z else (b - a) % 360
                fine = min(w, ((b + z - a - ini) % 360 or 360) + ini)
                if fine <= ini:
                    continue
                ang = [math.radians(a + ini + (fine - ini) * n / 32) for n in range(33)]
                pol = Polygon([(cx + r * math.cos(x), cy + r * math.sin(x)) for x in ang] +
                              [(cx + q * math.cos(x), cy + q * math.sin(x)) for x in reversed(ang)])
                fuori.setdefault(lay, []).append((pol, q - r))
    return fuori


def allinea(doc0, z0, doc1, z1, scegli, k0, k1):
    """Spostamento più votato tra lati di muro uguali nei due riquadri: (dx, dy in mm, quota di lati ritrovati)."""
    def lati(doc, z, k):
        vecchia = ZONE.pop(id(doc), None)
        if z:
            ZONE[id(doc)] = z
        out = []
        for lay, e in espandi(doc.modelspace()):
            if scegli(lay.lower()):
                for x in geometria(e)[0]:
                    a, b = sorted(((x[0] * k, x[1] * k), (x[2] * k, x[3] * k)))
                    if math.dist(a, b) >= 400:
                        out.append((a, (b[0] - a[0], b[1] - a[1])))
        ZONE.pop(id(doc), None)
        if vecchia:
            ZONE[id(doc)] = vecchia
        return out
    a, b = lati(doc0, z0, k0), lati(doc1, z1, k1)
    indice = {}
    for p, d in b:
        indice.setdefault((round(d[0] / 10), round(d[1] / 10)), []).append(p)
    voti = Counter((round(q[0] - p[0]), round(q[1] - p[1])) for p, d in a for q in indice.get((round(d[0] / 10), round(d[1] / 10)), []))
    if not voti:
        return 0, 0, 0
    (dx, dy), n = voti.most_common(1)[0]
    return dx, dy, n / len(a)


def confronta(prima, dopo, regole, k0, k1, zona_prima=None, sposta=None):
    """Segnala gli elementi portanti, o forse portanti, presenti in 'prima' e assenti in 'dopo'."""
    unary_union = unione_sicura
    portanti, leggeri, esclusi = set(), set(), set()
    for x in regole.get("layer_portanti", []):
        portanti.add(x.lower())
    for p in regole["pacchetti"]:
        s0 = strato_portante(p)
        for s in p["strati"]:
            if s.get("layer"):
                if p.get("portante") is False:
                    leggeri.add(s["layer"].lower())
                elif s is s0:
                    # portante non indicato: nel dubbio vale come portante
                    portanti.add(s["layer"].lower())
                else:
                    esclusi.add(s["layer"].lower())
    nomi = [l.dxf.name.lower() for d in (prima, dopo) for l in d.layers]
    portanti |= {n for n in nomi if n not in leggeri and re.search(r"pilas|colonn|column|\bcol\b|strutt|struct|trav[ei]|beam|setto|setti", n)}
    muri = {n for n in nomi if re.search(r"mur[oi]|wall|parete|pareti|tramezz", n)} | leggeri
    interesse = portanti | muri
    esclusi -= portanti
    scegli = lambda n: n in interesse and n not in esclusi and not n.startswith("controllo-")
    b = ingombri(dopo, k1, scegli)
    vecchia = ZONE.pop(id(prima), None)
    if zona_prima:
        ZONE[id(prima)] = zona_prima
    a = ingombri(prima, k0, scegli)
    ZONE.pop(id(prima), None)
    if vecchia:
        ZONE[id(prima)] = vecchia
    if sposta is None and zona_prima:
        dx, dy, quota = allinea(prima, zona_prima, dopo, ZONE.get(id(dopo)), scegli, k0, k1)
        if quota < 0.3:
            dico("NON VERIFICATO", f"confronto: le due piante non si allineano da sole (solo {quota:.0%} dei lati). Indicare --sposta-prima", tipo=STRUTTURA, rif=RIF_STRUTTURA)
            return
        print(f"Piante allineate: spostamento {dx/k0:.1f}, {dy/k0:.1f} unità, ritrovato il {quota:.0%} dei lati di muro")
        sposta = (dx / k0, dy / k0)
    # Lati di muro nei due stati: se il bordo di una zona è ancora tutto disegnato, lì non è cambiato nulla.
    def tratti(doc, zona, k, d=(0, 0), scegli=scegli):
        prec = ZONE.pop(id(doc), None)
        if zona:
            ZONE[id(doc)] = zona
        t = [((x[0] * k + d[0], x[1] * k + d[1]), (x[2] * k + d[0], x[3] * k + d[1]))
             for lay, e in espandi(doc.modelspace()) if scegli(lay.lower()) for x in geometria(e)[0] if math.dist(x[:2], x[2:]) * k > 1]
        ZONE.pop(id(doc), None)
        if prec:
            ZONE[id(doc)] = prec
        return MultiLineString(t)
    from shapely.geometry import MultiLineString
    d0 = (sposta[0] * k0, sposta[1] * k0) if sposta else (0, 0)
    linee0, linee1 = tratti(prima, zona_prima, k0, d0), tratti(dopo, ZONE.get(id(dopo)), k1).buffer(8)
    # Dove nello stato precedente c'era già un infisso non è stato tolto un muro: è il vano di una finestra o porta.
    infissi0 = tratti(prima, zona_prima, k0, d0, lambda n: re.search(r"infiss|serrament|finestr|window|glaz", n))
    if sposta and any(sposta):
        from shapely.affinity import translate
        a = {n: [(translate(g, sposta[0] * k0, sposta[1] * k0), d) for g, d in v] for n, v in a.items()}
    unione = lambda d, lay: unary_union([g for n in lay for g, _ in d.get(n, [])]).buffer(0)
    b_port, b_tutto = unione(b, portanti), unione(b, b)
    a_port = unione(a, portanti)
    if a_port.is_empty:
        dico("NON VERIFICATO", "confronto: nessun elemento portante riconosciuto nel disegno precedente. Indicare i layer in 'layer_portanti'", tipo=STRUTTURA, rif=RIF_STRUTTURA)
    elif a_port.difference(b_port.buffer(5)).area > 0.7 * a_port.area:
        dico("ERRORE", "FERMARSI: oltre il 70% delle strutture non si ritrova. O è una demolizione estesa, o il disegno è stato spostato, ruotato o ha altri layer: riallinearlo e ripetere", tipo=STRUTTURA, rif=RIF_STRUTTURA)
        return

    def segnala(zona, livello, frase, insieme=None):
        gruppo = []
        # Toglie le scaglie sottili dovute ad arrotondamenti.
        zona = zona.buffer(-4, join_style=2).buffer(4, join_style=2)
        for g in getattr(zona, "geoms", [zona]):
            if g.is_empty or g.area < 2000:
                continue
            bordo = linee0.intersection(g.buffer(8))
            if bordo.length and bordo.intersection(linee1).length > 0.95 * bordo.length:
                continue
            x, y = g.minimum_rotated_rectangle.exterior.coords.xy
            lati = sorted(math.hypot(x[i + 1] - x[i], y[i + 1] - y[i]) for i in (0, 1))
            if lati[0] < 50 and lati[1] < 200:
                continue  # scheggia alla giunta tra due pezzi, più piccola di un mattone
            if max(lati[1], 1) < 6000 and infissi0.intersection(g).length > 1.6 * lati[1]:
                vani.append(lati[1])
                continue
            c = g.representative_point()
            rimossi.append([(u / k1, v / k1) for u, v in g.exterior.coords])
            if insieme:
                gruppo.append((g.length / 2000, c))
                continue
            dico(livello, f"{frase}: circa {lati[1]/1000:.2f} x {lati[0]/1000:.2f} m, vicino a ({c.x/k1:.3f}, {c.y/k1:.3f})",
                 (c.x / k1, c.y / k1), 250 / k1, STRUTTURA, RIF_STRUTTURA)
        if gruppo:
            # Tanti pezzetti dello stesso tipo: una voce sola, sul tratto più lungo. In rosso restano tutti.
            c = max(gruppo, key=lambda q: q[0])[1]
            n = f"{len(gruppo)} tratti, circa {sum(q[0] for q in gruppo):.1f} m in tutto" if len(gruppo) > 1 else f"1 tratto, circa {gruppo[0][0]:.1f} m"
            dico(livello, f"{frase} ({n}), il più lungo vicino a ({c.x/k1:.3f}, {c.y/k1:.3f}){insieme[0]}", (c.x / k1, c.y / k1), 250 / k1, STRUTTURA, insieme[1])

    vani = []
    n0 = len(esiti)
    manca = a_port.difference(b_port.buffer(5, join_style=2))
    segnala(manca.difference(b_tutto.buffer(5, join_style=2)), "ERRORE", "FERMARSI: elemento portante rimosso o ridotto")
    segnala(manca.intersection(b_tutto), "ERRORE", "elemento portante passato a un layer non portante, il muro non è cambiato")
    altri = [(g, d) for n in a if n not in portanti for g, d in a[n]]
    tolti = lambda l: unary_union(l).buffer(0).difference(b_tutto.buffer(5, join_style=2)).difference(a_port)
    # Muri che le regole dichiarano da demolire: contano anche se nello stesso posto se ne disegna uno nuovo.
    dichiarati = {s["layer"].lower() for p in regole["pacchetti"] if p.get("demolito") for s in p["strati"] if s.get("layer")}
    for p in regole["pacchetti"]:
        for s in p["strati"] if p.get("demolito") else []:
            g = [q for q, d in a.get((s.get("layer") or "").lower(), []) if d >= 149.5]
            if g:
                u = max(g, key=lambda q: q.area)
                c = u.representative_point()
                dico("AVVISO", f"FERMARSI: {p['codice']} '{s['nome']}' è da demolire ed è spesso almeno 150 mm, potrebbe essere portante, vicino a ({c.x/k1:.3f}, {c.y/k1:.3f})", (c.x / k1, c.y / k1), 250 / k1, STRUTTURA, RIF_STRUTTURA)
    altri = [(g, d) for n in a if n not in portanti for g, d in a[n] if n not in dichiarati or d < 149.5]
    spessi = tolti([g for g, d in altri if d >= 149.5])
    segnala(spessi, "AVVISO", "FERMARSI: muro da almeno 150 mm rimosso, potrebbe essere portante")
    sottili = tolti([g for g, d in altri if d < 149.5]).difference(spessi)
    fonte = (regole.get("pareti_non_portanti") or {}).get("fonte")
    if fonte:
        # Vale solo per le pareti sottili e solo con il documento del tecnico: i muri spessi restano segnalati.
        segnala(sottili, "OK", "pareti sottili rimosse, dichiarate non portanti dal tecnico", (". Dichiarazione riportata, non verificata: se in cantiere emerge altro, fermarsi", fonte))
    else:
        segnala(sottili, "NON VERIFICATO", "pareti sottili rimosse o ridotte, il tecnico confermi che non siano portanti", ("", RIF_STRUTTURA))
    if len(esiti) == n0 and not a_port.is_empty:
        dico("OK", "confronto: nessuna rimozione rilevata tra gli elementi riconosciuti", tipo=STRUTTURA, rif="Confronto prima/dopo")
    if vani:
        print(f"Vani di finestre o porte già esistenti, non contati come muri tolti: {len(vani)}")
    print("Layer trattati come portanti: " + (", ".join(sorted(portanti & set(a))) or "nessuno"))


ORDINE = [STRUTTURA, LEGGE, CAPITOLATO, DISEGNO]


def problemi():
    """Esiti diversi da OK: prima le soglie di legge, poi il capitolato, poi il disegno."""
    liv = list(COLORI)
    return sorted((e for e in esiti if e[0] != "OK"), key=lambda e: (liv.index(e[0]), ORDINE.index(e[4])))


def lettera(n):
    """1 -> A, 26 -> Z, 27 -> AA."""
    t = ""
    while n:
        n, q = divmod(n - 1, 26)
        t = chr(65 + q) + t
    return t


SEMPLICI = [
    (r"FERMARSI: elemento portante rimosso o ridotto: circa ([\d.]+) x ([\d.]+) m", "FERMARSI. Manca un elemento portante di circa {0} x {1} m."),
    (r"FERMARSI: \S+ '(.+?)' è da demolire ed è spesso almeno 150 mm.*", "FERMARSI. Il muro '{0}' è da demolire ed è spesso almeno 15 cm: potrebbe essere portante. Prima di toccarlo serve lo strutturista."),
    (r"FERMARSI: muro da almeno 150 mm rimosso, potrebbe essere portante: circa ([\d.]+) x ([\d.]+) m", "FERMARSI. Qui c'era un muro o un blocco spesso, circa {0} x {1} m, che nel nuovo disegno manca. Potrebbe essere portante."),
    (r"(\S+) '(.+?)' \((.+?)\): misurati ([\d.]+) mm, previsti ([\d. o]+) mm(?:, su \d+ lati \(circa ([\d.]+) m\))?", None),
    (r"\S+ '(.+?)' \(.+?\): risvolti accanto agli infissi, (.+?) mm", "{0}, risvolti accanto a finestre e porte: spessore {1} mm. È normale che siano più sottili del muro. Chiedere solo se il punto freddo attorno al telaio è stato verificato."),
    (r"pareti sottili rimosse o ridotte, il tecnico confermi che non siano portanti \((.+?)\)", "Pareti sottili tolte ({0}). Il tecnico confermi che non reggono nulla."),
    (r"porte riconosciute dall'arco: (.+)\. Misurare la luce netta", "Porte: misurare sul posto il passaggio libero. Ante lette dal disegno: {0}."),
    (r"fattore medio di luce diurna.*", "Luce diurna media non calcolata: servono i dati dei vetri e degli edifici di fronte."),
    (r"(.+?): luce stimata sul vano della finestra.*", "{0}: la luce è calcolata sul foro della finestra, ma il vetro è più piccolo. Misurare il vetro."),
    (r"(.+?): senza finestra, indicare i ricambi d'aria dell'aspirazione \(minimo ([\d.]+) l'ora\)", "{0} senza finestra: indicare la portata dell'aspiratore, almeno {1} ricambi d'aria l'ora."),
    (r"confronto: nessun elemento portante riconosciuto.*", "Nel disegno i muri portanti non sono distinti dagli altri: serve una pianta strutturale."),
    (r"(.+): non è indicato se (?:è portante|sono portanti)", "Non è indicato se sono portanti: {0}."),
    (r"strati senza layer, spessore non misurato nel disegno: (.+)", "Strati non disegnati, quindi non misurabili: {0}."),
    (r"(.+?): portante, soglia o strato resistente non disponibili", "{0}: è portante, ma manca il tipo di muratura. Lo spessore minimo di legge non è controllato."),
    (r"(.+?): manca ags_slv_g.*", "{0}: manca il valore sismico del terreno, lo spessore minimo per i terremoti non è controllato. Chiederlo allo strutturista."),
    (r"\S+ '(.+?)' \(.+?\): nessun lato da ([\d.]+) mm trovato", "{0}: nel disegno nessun tratto ha lo spessore previsto di {1} mm."),
    (r"layer (.+): spessori diversi insieme.*", "Sul layer {0} ci sono muri di spessore diverso: non si può dire se ognuno è al posto giusto."),
    (r"(\d+) oggetti sul layer 0", "{0} oggetti del disegno non assegnati a un layer."),
    (r"layer (.+): (\d+) oggetti con spessore di linea non DaLayer", "{1} linee del layer {0} hanno uno spessore impostato a mano."),
    (r"\S+ '(.+?)' \(.+?\): (?:più lati|lato di \d+ mm) senza faccia opposta.*", "Isolante o strato {0}: alcuni bordi non si riescono a misurare, guardarli a mano."),
]


def semplice(testo, regole):
    """Frase per chi non usa il CAD: niente codici di layer né coordinate."""
    corto = re.split(r",? (?:per esempio |il più lungo )?vicino a \(", testo)[0]
    # "M1: ..." diventa "Muro esistente: ..." se il pacchetto ha una descrizione.
    m = re.match(r"(\S+): ", corto)
    nome = next((p.get("descrizione") for p in regole.get("pacchetti", []) if m and p["codice"] == m[1]), None)
    if nome:
        corto = nome + corto[len(m[1]):]
    for modello, frase in SEMPLICI:
        m = re.match(modello, corto if frase is None or "{" in frase else testo)
        if not m:
            continue
        if frase:
            return frase.format(*m.groups())
        cod, nome, _, mis, prev, lung = m.groups()
        dove = next((p.get("descrizione") for p in regole.get("pacchetti", []) if p["codice"] == cod), None) or f"Muro {cod}"
        cm = lambda v: f"{float(v) / 10:.1f}".rstrip("0").rstrip(".").replace(".", ",")
        nota = " Più isolante del previsto: di solito non è un problema, ma toglie spazio alla stanza. Confermare il valore." if "Isolante più spesso" in testo else ""
        return f"{dove}, {nome}: disegnato {cm(mis)} cm, previsti {' o '.join(cm(v) for v in prev.split(' o '))} cm" + (f", per circa {lung.replace('.', ',')} m." if lung else ".") + nota
    return corto[0].upper() + corto[1:]


def stanza(p, k):
    """Nome del locale che contiene il punto o, entro 60 cm, del più vicino."""
    try:
        from shapely.geometry import Point, Polygon
    except ImportError:
        return ""
    vicine = sorted((Polygon(v).distance(Point(p)) * k, n) for n, v in STANZE)
    return vicine[0][1] if vicine and vicine[0][0] < 600 else ""


def segna(doc, k=1.0):
    """Aggiunge i segni in memoria; restituisce (lettera, esito, [stanze]) per ogni problema distinto."""
    msp, righe, visti = doc.modelspace(), {}, []
    from ezdxf import bbox
    est = bbox.extents(msp, fast=True)
    # Lettere tutte uguali e leggibili a pagina intera.
    h = max(est.size.x, est.size.y) * 0.016 if est.has_data else 1
    if id(doc) in ZONE:
        z = ZONE[id(doc)]
        h = max(z[2] - z[0], z[3] - z[1]) * 0.016
    for liv, col in COLORI.items():
        nome = "CONTROLLO-" + liv.replace(" ", "-")
        if nome not in doc.layers:
            doc.layers.add(nome, color=col, lineweight=50)
    if rimossi and "CONTROLLO-RIMOSSI" not in doc.layers:
        doc.layers.add("CONTROLLO-RIMOSSI", color=1, lineweight=70)
    for contorno in rimossi:
        msp.add_lwpolyline(contorno, close=True, dxfattribs={"layer": "CONTROLLO-RIMOSSI"})
    for e in problemi():
        liv, testo, p, r = e[:4]
        # Stesso problema in più punti: stessa lettera sul disegno, una sola riga nel report.
        base = re.split(r",? (?:per esempio )?vicino a \(", testo)[0]
        chiave = (liv, re.sub(r"([\d.]+) mm, previsti", lambda m: f"{float(m[1]):.0f} mm, previsti", base))
        riga = righe.setdefault(chiave, [lettera(len(righe) + 1), e, []])
        if p is None:
            continue
        att = {"layer": "CONTROLLO-" + liv.replace(" ", "-")}
        for t in e[6]:
            msp.add_line(t[:2], t[2:], dxfattribs={**att, "lineweight": 100})
        # Un richiamo ogni tratto di muro lontano dagli altri, al massimo sei.
        punti = [p]
        for t in sorted(e[6], key=lambda t: -math.dist(t[:2], t[2:])):
            q = ((t[0] + t[2]) / 2, (t[1] + t[3]) / 2)
            if len(punti) < 6 and all(math.dist(q, u) > 9 * h for u in punti):
                punti.append(q)
        for q in punti:
            # Le due facce dello stesso muro danno lo stesso esito: un solo segno.
            if any(c == chiave and math.dist(q, u) <= max(1.5 * r, 2 * h) for c, u in visti):
                continue
            # Problemi diversi nello stesso punto: lettere affiancate.
            spost = sum(math.dist(q, u) <= max(r, h) for _, u in visti)
            visti.append((chiave, q))
            riga[2].append(stanza(q, k))
            raggio = min(max(r, h * 0.6), 1.5 * h)
            msp.add_circle(q, raggio, dxfattribs=att)
            msp.add_text(riga[0], height=h, dxfattribs=att).set_placement((q[0] + raggio + spost * 1.6 * h, q[1] + raggio))
    return list(righe.values())


def controlla_legge10(percorso):
    """Riporta nel report le tabelle lette da legge10.py: valori scritti nella relazione, non ricalcolati."""
    import legge10
    with open(percorso) as f:
        d = json.load(f)
    buone, na = 0, 0
    for s in d["strutture"]:
        for liv, t in legge10.coerenza(s):
            buone += liv == "OK"
            if liv != "OK":
                dico(liv, f"Legge 10, {t}", tipo=CAPITOLATO, rif=f"{s['file']}, pag. {s['pagina']}")
    for v in d["verifiche"]:
        e = legge10.esito(v)
        na += e is None
        buone += bool(e) and e[0] == "OK"
        if e and e[0] != "OK":
            dico(e[0], f"Legge 10, {e[1]}", tipo=LEGGE, rif=f"{v['file']}, pag. {v['pagina']}, {v['sezione'][:70]}")
    file = ", ".join(sorted({x["file"] for x in d["strutture"] + d["verifiche"]}))
    dico("OK", f"Legge 10: {buone} righe coerenti con i limiti scritti nella relazione, {na} dichiarate non applicabili. Calcolo energetico non rifatto", tipo=LEGGE, rif=file)


def copertura(regole, confronto, legge10):
    """Cosa è stato guardato e cosa no: [(voce, stato, nota)]."""
    SI, PARTE, NO, FUORI = "Controllato", "In parte", "Non controllato", "Fuori portata"
    testi = [(e[0], e[1]) for e in esiti]
    c = lambda m, liv=None: [t for l, t in testi if re.search(m, t) and (liv is None or l in liv)]
    pac, loc = regole.get("pacchetti", []), (regole.get("locali") or {}).get("elenco", [])
    v = []
    mis = sorted({s["nome"] for p in pac for s in p["strati"] if s.get("layer")})
    v.append(("Spessori disegnati", (PARTE if c("strati senza layer") else SI) if mis else NO, "misurati: " + ", ".join(mis) + (". Gli altri strati non sono disegnati" if c("strati senza layer") else "") if mis else "nessuno strato collegato a un layer"))
    v.append(("Stratigrafie", SI if pac else NO, f"somma degli strati per {len(pac)} pacchetti" if pac else "nessun pacchetto indicato"))
    if not confronto:
        v.append(("Demolizioni, prima e dopo", NO, "manca il disegno precedente"))
    else:
        muto = c("non si allineano|oltre il 70%")
        v.append(("Demolizioni, prima e dopo", NO if muto else SI, "le due piante non si sovrappongono" if muto else "confrontati i muri dei due disegni; travi e solai non si vedono"))
    noti = regole.get("layer_portanti") or [p for p in pac if p.get("portante") is not None]
    v.append(("Quali muri sono portanti", PARTE if noti or regole.get("pareti_non_portanti") else NO, "usate le indicazioni fornite, non verificate" if noti or regole.get("pareti_non_portanti") else "il disegno non lo dice e nessun documento è stato indicato"))
    if loc:
        v.append(("Superfici e altezze delle stanze", SI if len(STANZE) == len(loc) else PARTE if STANZE else NO, f"{len(STANZE)} stanze su {len(loc)}; le altezze sono quelle dichiarate, non misurate sul posto"))
        fin = [x for x in loc if x.get("finestre") or x.get("finestra_m2")]
        v.append(("Finestre e luce", PARTE if fin else NO, f"rapporto finestra/pavimento in {len(fin)} stanze; luce diurna media non calcolata" if fin else "finestre non indicate"))
    else:
        v += [("Superfici e altezze delle stanze", NO, "stanze non indicate"), ("Finestre e luce", NO, "stanze non indicate")]
    v.append(("Porte", PARTE if c("porte riconosciute") else SI if c("luce netta .* minimo") else NO, "lette dall'arco dell'anta, da misurare sul posto" if c("porte riconosciute") else "luce netta dal disegno" if c("luce netta .* minimo") else "non indicate"))
    nq = CONTEGGI.get("quote", 0)
    v.append(("Quote scritte a mano", SI if nq else NO, f"{nq} quote esaminate" if nq else "nessuna quota nel riquadro"))
    v.append(("Energia", PARTE if legge10 or c("U stimata") else NO, ("letti i valori della Legge 10; " if legge10 else "") + "calcolo energetico completo non rifatto" if legge10 or c("U stimata") else "nessuna relazione letta"))
    n = regole.get("norme_locali") or []
    com = (regole.get("progetto") or {}).get("comune")
    com = com.get("valore") if isinstance(com, dict) else com
    v.append(("Regole di Regione e Comune", PARTE if n else NO, f"{len(n)} regole raccolte" + (f" per {com}" if com else "") + "; non è tutto il regolamento" if n else "Comune o regole non indicati"))
    v += [("Calcolo strutturale e sismico", FUORI, "spetta allo strutturista"), ("Acustica e antincendio", FUORI, "nessun controllo"),
          ("Impianti", FUORI, "nessun controllo"), ("Deroghe e vincoli", FUORI, "vincoli paesaggistici, storici e deroghe da chiedere al tecnico"),
          ("Stato legittimo e catasto", FUORI, "non si verifica che la casa corrisponda ai titoli depositati")]
    return v


def disegna_pianta(doc, ax):
    from ezdxf.addons.drawing import Frontend, RenderContext, config
    from ezdxf.addons.drawing.matplotlib import MatplotlibBackend
    cfg = config.Configuration(background_policy=config.BackgroundPolicy.WHITE)
    Frontend(RenderContext(doc), MatplotlibBackend(ax), config=cfg).draw_layout(
        doc.modelspace(), finalize=True, filter_func=lambda e: id(doc) not in ZONE or in_zona(e, ZONE[id(doc)]))
    z = ZONE.get(id(doc))
    if z:
        # Riquadro intero anche se la pagina ha altre proporzioni.
        ax.set_aspect("equal", adjustable="box")
        ax.set_xlim(z[0], z[2])
        ax.set_ylim(z[1], z[3])


def scrivi_domande(doc, percorso, regole):
    """Una pagina da allegare a un messaggio: pianta con i punti numerati e, accanto, le domande.
    regole["domande"] = [{"titolo", "testo", "punti": [[x, y]], "tratti": [[x0, y0, x1, y1]]}], in unità del disegno."""
    import textwrap
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    voci = regole.get("domande") or []
    if not voci:
        sys.exit("nessuna domanda: compilare 'domande' nel file delle regole")
    tinta = "#c00000"
    fig = plt.figure(figsize=(16.54, 11.69))
    ax = fig.add_axes([0.02, 0.05, 0.66, 0.86])
    disegna_pianta(doc, ax)
    fig.set_size_inches(16.54, 11.69)
    for n, v in enumerate(voci, 1):
        for a in v.get("tratti", []):
            ax.plot([a[0], a[2]], [a[1], a[3]], color=tinta, lw=5, alpha=0.45, solid_capstyle="butt", zorder=9e5)
        for q in v.get("punti", []):
            ax.text(*q, str(n), fontsize=15, weight="bold", color="white", ha="center", va="center", zorder=1e6,
                    bbox={"boxstyle": "circle,pad=0.3", "fc": tinta, "ec": "white", "lw": 1.5})
    fig.text(0.02, 0.95, regole.get("titolo") or "Punti da chiarire", fontsize=20, weight="bold")
    y = 0.91
    for n, v in enumerate(voci, 1):
        fig.text(0.708, y - 0.007, str(n), fontsize=13, weight="bold", color="white", ha="center", va="center", bbox={"boxstyle": "circle,pad=0.3", "fc": tinta, "ec": "none"})
        fig.text(0.73, y, v["titolo"], fontsize=13, weight="bold", va="top")
        righe = textwrap.wrap(v["testo"], 52)
        fig.text(0.73, y - 0.022, "\n".join(righe), fontsize=11.5, va="top", linespacing=1.35)
        y -= 0.022 + len(righe) * 0.0192 + 0.02
    fig.text(0.02, 0.025, "Confronto tra documenti fatto con EdilCad: segnala differenze da chiarire, non errori accertati. La verifica spetta al tecnico.", fontsize=10)
    fig.savefig(percorso)
    plt.close(fig)
    if y < 0.04:
        print("ATTENZIONE  troppe domande per una pagina sola: accorciare i testi")


def scrivi_pdf(doc, percorso, titolo, righe, regole, coperto=(), dati=None, sezioni=None):
    import textwrap
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.backends.backend_pdf import PdfPages
    tinte = {"ERRORE": "#c00000", "AVVISO": "#b35900", "NON VERIFICATO": "#a000a0"}
    conta = Counter((x[1][0], x[1][4]) for x in righe)
    sintesi = "   ".join(f"{nome}: {conta[('ERRORE', t)]} errori, {conta[('AVVISO', t)]} avvisi"
                         for t, nome in ((STRUTTURA, "Strutture"), (LEGGE, "Soglie di legge"), (CAPITOLATO, "Capitolato"), (DISEGNO, "Disegno")))
    nota = f"Soglie di legge raccolte il {SOGLIE_AL}: verificare che siano ancora in vigore. Non attesta la conformità alla legge; deroghe non considerate, regole locali solo se elencate. La verifica spetta al tecnico abilitato."
    ok = [("", e, []) for e in esiti if e[0] == "OK"]
    with PdfPages(percorso) as pdf:
        fig = plt.figure(figsize=(11.69, 8.27))
        ax = fig.add_axes([0.03, 0.05, 0.94, 0.83])
        disegna_pianta(doc, ax)
        fig.set_size_inches(11.69, 8.27)
        fig.text(0.03, 0.95, regole.get("titolo") or f"EdilCad - controllo di {titolo}", fontsize=14, weight="bold")
        fig.text(0.03, 0.915, sintesi, fontsize=9)
        fig.text(0.03, 0.02, nota, fontsize=7.5)
        pdf.savefig(fig)
        plt.close(fig)
        stato = {"fig": None, "y": 0}

        def pagina(tit):
            if stato["fig"]:
                pdf.savefig(stato["fig"])
                plt.close(stato["fig"])
            f = stato["fig"] = plt.figure(figsize=(11.69, 8.27))
            f.text(0.04, 0.94, tit, fontsize=14, weight="bold")
            for x, s in ((0.04, "Punto"), (0.09, "Esito"), (0.20, "Cosa risulta"), (0.62, "Regola"), (0.71, "Riferimento")):
                f.text(x, 0.90, s, fontsize=9, weight="bold")
            f.text(0.04, 0.03, nota, fontsize=7.5)
            stato["y"] = 0.875

        for tit, elenco in (("Problemi e punti da verificare", righe), ("Controlli superati", ok)):
            if not elenco:
                continue
            pagina(tit)
            for n, e, dove in elenco:
                liv, testo, punto, _, tipo, rif = e[:6]
                frase, tecnico = semplice(testo, regole), []
                if n:
                    luoghi = list(dict.fromkeys(x for x in dove if x and not frase.startswith(x)))
                    frase += "" if frase.endswith((".", "?")) else "."
                    frase += (" Dove: " + ", ".join(luoghi) + "." if luoghi else "") + ("" if punto else " (Vale per tutto il disegno.)")
                    # Riga tecnica solo se aggiunge qualcosa: codici, layer o coordinate.
                    if "vicino a (" in testo or re.match(r"\S+ '", testo):
                        tecnico = textwrap.wrap("Per il tecnico: " + testo, 100)[:3]
                a, b = textwrap.wrap(frase, 78), textwrap.wrap(rif or "-", 46)
                alt = max(len(a) * 0.0205 + len(tecnico) * 0.0155, len(b) * 0.0205) + 0.012
                if stato["y"] - alt < 0.06:
                    pagina(tit + " (segue)")
                y, c = stato["y"], tinte.get(liv, "#207020")
                for x, s in ((0.04, n), (0.09, liv), (0.20, "\n".join(a)), (0.62, tipo.capitalize()), (0.71, "\n".join(b))):
                    stato["fig"].text(x, y, s, fontsize=8.5, va="top", linespacing=1.3, color=c if x < 0.2 else "black")
                if tecnico:
                    stato["fig"].text(0.20, y - len(a) * 0.0205, "\n".join(tecnico), fontsize=6.3, va="top", linespacing=1.3, color="#777777")
                stato["y"] -= alt
        if stato["fig"]:
            pdf.savefig(stato["fig"])
            plt.close(stato["fig"])
        if dati:
            pagina_zone(pdf, plt, dati, nota, doc, dati.get("k", 1.0))
            pagine_misure(pdf, plt, dati, regole, nota)
        if sezioni:
            import sezioni as S
            S.pagine(pdf, plt, sezioni, nota)
        if coperto:
            f = plt.figure(figsize=(11.69, 8.27))
            f.text(0.04, 0.94, "Cosa è stato controllato e cosa no", fontsize=14, weight="bold")
            f.text(0.04, 0.905, "Se una voce non compare tra i problemi, guardare qui prima di considerarla a posto.", fontsize=9.5)
            y, colori = 0.86, {"Controllato": "#207020", "In parte": "#b35900", "Non controllato": "#c00000", "Fuori portata": "#666666"}
            for voce, st, nt in coperto:
                rn = textwrap.wrap(nt[:1].upper() + nt[1:], 78)[:3]
                f.text(0.04, y, voce, fontsize=9.5, va="top", weight="bold")
                f.text(0.32, y, st, fontsize=9.5, va="top", weight="bold", color=colori[st])
                f.text(0.46, y, "\n".join(rn), fontsize=9, va="top", linespacing=1.3)
                y -= 0.024 + len(rn) * 0.0215
            f.text(0.04, 0.03, nota, fontsize=7.5)
            pdf.savefig(f)
            plt.close(f)


def controlla_coerenza(doc, regole, k):
    """Isolante mancante, muri staccati, doppi o storti, finestre diverse dal disegno."""
    try:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import coerenza_disegno as D
    except ImportError:
        dico("NON VERIFICATO", "manca shapely: non controllato se i muri sono completi e collegati", tipo=DISEGNO)
        return
    D.Q.C.ZONE.update(ZONE)
    D.Q.C.PER_COLORE.update(PER_COLORE)
    try:
        import contextlib, io
        with contextlib.redirect_stdout(io.StringIO()):
            trovati = D.controlla(doc, regole, k, isolante)
    except Exception as e:
        dico("NON VERIFICATO", f"controllo dei muri incompleti non riuscito: {type(e).__name__}", tipo=DISEGNO)
        return
    for testo, p, tipo in trovati:
        if p is None:
            dico("NON VERIFICATO", testo, tipo=CAPITOLATO)
        else:
            x, y = p[0] / k, p[1] / k
            dico("AVVISO", f"{testo}, vicino a ({x:.3f}, {y:.3f})", (x, y), 300 / k, CAPITOLATO if tipo == "CAPITOLATO" else DISEGNO)


def misure(doc, regole, k, prima):
    """Stanze e quantità per il report. Un problema qui non deve impedire il resto del controllo."""
    try:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import quantita as Q
        # quantita.py usa una sua copia di questo modulo: stesse zone e stessi layer divisi per colore.
        Q.C.ZONE.update(ZONE)
        Q.C.PER_COLORE.update(PER_COLORE)
        return {**Q.per_report(doc, k, regole, prima), "k": k}
    except Exception as e:
        return {"errore": f"{type(e).__name__}: {e}"}


def pagina_zone(pdf, plt, dati, nota, doc, k):
    """Pianta con le stanze o zone misurate, numerate come nella tabella."""
    zone = dati.get("zone") or []
    if not zone:
        return
    f = plt.figure(figsize=(11.69, 8.27))
    ax = f.add_axes([0.03, 0.06, 0.66, 0.84])
    tinte = plt.get_cmap("tab20").colors
    for lay, e in espandi(doc.modelspace()):
        if re.search(r"testi|quot|cartigl|text|controllo-", lay, re.I):
            continue
        s, archi, _ = geometria(e)
        for a in s:
            ax.plot([a[0] * k, a[2] * k], [a[1] * k, a[3] * k], color="#777777", lw=0.5, zorder=1)
    f.text(0.71, 0.885, "Zone misurate", fontsize=11, weight="bold")
    from shapely.geometry import Polygon
    for i, (n, c) in enumerate(zone):
        ax.fill(*zip(*c), color=tinte[(2 * i + 1) % 20], alpha=0.75, zorder=2, lw=0)
        ax.plot(*zip(*c), color="#444444", lw=0.6, zorder=3)
        p = Polygon(c).representative_point()
        ax.text(p.x, p.y, str(i + 1), fontsize=11, weight="bold", ha="center", va="center", zorder=4)
        f.text(0.71, 0.85 - i * 0.026, f"{i + 1}   {n}", fontsize=9)
    xs, ys = [q[0] for _, c in zone for q in c], [q[1] for _, c in zone for q in c]
    ax.set_xlim(min(xs) - 900, max(xs) + 900)
    ax.set_ylim(min(ys) - 900, max(ys) + 900)
    ax.set_aspect("equal")
    ax.axis("off")
    f.text(0.04, 0.94, "Cosa è stato misurato", fontsize=14, weight="bold")
    f.text(0.04, 0.03, nota, fontsize=7.5)
    pdf.savefig(f)
    plt.close(f)


def pagine_misure(pdf, plt, dati, regole, nota):
    import textwrap
    it = lambda v, n=2: "-" if v is None else f"{v:.{n}f}".replace(".", ",")
    st = {"f": None, "y": 0}

    def nuova(tit="Misure e quantità"):
        if st["f"]:
            pdf.savefig(st["f"])
            plt.close(st["f"])
        st["f"] = plt.figure(figsize=(11.69, 8.27))
        st["f"].text(0.04, 0.94, tit, fontsize=14, weight="bold")
        st["f"].text(0.04, 0.03, nota, fontsize=7.5)
        st["y"] = 0.90

    def tabella(titolo, colonne, righe, fondo=None):
        """colonne: (nome, x, destra?, caratteri per riga)."""
        def testata(seg=""):
            st["f"].text(0.04, st["y"], titolo + seg, fontsize=11, weight="bold", va="top")
            st["y"] -= 0.034
            for n, x, dx, _ in colonne:
                st["f"].text(x, st["y"], n, fontsize=8.5, weight="bold", va="top", ha="right" if dx else "left", color="#555555")
            st["y"] -= 0.026
        if st["y"] < 0.135 + 0.0265 * min(len(righe), 4):
            nuova("Misure e quantità (segue)")
        testata()
        for r in righe + ([fondo] if fondo else []):
            celle = [textwrap.wrap(str(c), w) or [""] for c, (_, _, _, w) in zip(r, colonne)]
            alt = max(map(len, celle)) * 0.0195 + 0.007
            if st["y"] - alt < 0.07:
                nuova("Misure e quantità (segue)")
                testata(" (segue)")
            for c, (_, x, dx, _) in zip(celle, colonne):
                st["f"].text(x, st["y"], "\n".join(c), fontsize=8.8, va="top", linespacing=1.25, ha="right" if dx else "left", weight="bold" if r is fondo else "normal")
            st["y"] -= alt
        st["y"] -= 0.028

    nuova()
    if "errore" in dati:
        st["f"].text(0.04, 0.88, "Non calcolate: " + dati["errore"][:150], fontsize=9.5)
    else:
        s = dati["stanze"]
        if s:
            vol = [a * h / 1000 if h else None for _, a, h, *_ in s]
            tabella("Stanze", [("Stanza", .04, 0, 40), ("Superficie m²", .44, 1, 12), ("Altezza m", .56, 1, 12), ("Volume m³", .68, 1, 12), ("Perimetro m", .80, 1, 12)],
                    [(f"{i}. {n}", it(a), it(h / 1000 if h else None) + (" media" if m else ""), it(v), it(p)) for i, ((n, a, h, p, m), v) in enumerate(zip(s, vol), 1)],
                    ("Totale delle stanze indicate", it(sum(x[1] for x in s)), "", it(sum(vol)) if None not in vol else "", ""))
        nomi = {p["codice"]: p.get("descrizione") or p["codice"] for p in regole.get("pacchetti", [])}
        q = dati["righe"]
        if q:
            tabella("Quantità", [("Parete", .04, 0, 46), ("Materiale", .36, 0, 42), ("Spessore cm", .69, 1, 10), ("Lunghezza m", .78, 1, 10), ("Superficie m²", .88, 1, 12), ("Volume m³", .96, 1, 10)],
                    [("Stanze" if c == "LOCALI" else nomi.get(c, c if not n.startswith("Demolizione") else "Demolizioni"), n + ("" if o == "misurato" else " (stimato)"), it(sp / 10 if sp else None, 1), it(l), it(a), it(v))
                     for c, n, sp, l, a, v, _, o in q])
        conf = []
        for x in regole.get("confronto_quantita", []):
            col = {"m2": 4, "m3": 5, "m": 3}[x["unita"]]
            v = [r[col] for r in q if any(r[0] == c and (not n or r[1] == n) for c, n in x["righe"])]
            if v and None not in v and x.get("valore"):
                conf.append((x["voce"], f"{it(sum(v))} {x['unita'].replace('2', '²').replace('3', '³')}", it(x["valore"]), f"{(sum(v) / x['valore'] - 1) * 100:+.0f}%", x.get("nota") or "Da chiarire"))
        if conf:
            tabella(f"Confronto con {regole.get('fonte_confronto') or 'il computo'}", [("Voce", .04, 0, 38), ("Dal disegno", .40, 1, 14), ("Documento", .50, 1, 12), ("Differenza", .60, 1, 10), ("Perché", .63, 0, 58)], conf)
        note = (["Altezza media: è calcolata su tutta la superficie e serve per il volume. Quella richiesta dalla legge conta solo le parti oltre 1,80 m ed è più alta."] if any(x[4] for x in s) else []) + ["Misure prese dal disegno, senza sfridi, spallette e prezzi. Le altezze sono quelle dichiarate, non misurate sul posto."]
        if dati.get("catastale"):
            note.append(f"Superficie catastale stimata: {it(dati['catastale'], 0)} m² (DPR 138/1998). Quella ufficiale è in visura.")
        if regole.get("nota_misure"):
            note.insert(0, regole["nota_misure"])
        for n in dati["avvisi"]:
            # "M1: ..." o "M1 Isolante: ..." diventano il nome della parete.
            c = re.match(r"([^\s:]+)(?=[:\s])", n)
            note.append(nomi[c[1]] + (", " if n[len(c[1])] == " " else "") + n[len(c[1]):].lstrip(" ") if c and c[1] in nomi else n)
        tabella("Avvertenze", [("", .04, 0, 150)], [(n,) for n in dict.fromkeys(note)])
    pdf.savefig(st["f"])
    plt.close(st["f"])


def unione_sicura(geometrie):
    """Unione su una griglia di un centesimo di mm. Senza, con lati quasi coincidenti (piante ruotate) un pezzo di muro può sparire."""
    from shapely import set_precision, union_all
    from shapely.geometry import Polygon
    g = [set_precision(x, 0.01) for x in geometrie if x is not None and not x.is_empty]
    return union_all(g, grid_size=0.01) if g else Polygon()


def riquadro(z):
    return min(z[0], z[2]), min(z[1], z[3]), max(z[0], z[2]), max(z[1], z[3])


def main():
    a = argparse.ArgumentParser(description=__doc__)
    a.add_argument("file", nargs="+", help="disegno.dxf regole.json; solo regole.json con --solo-regole; solo disegno.dxf con --inventario")
    a.add_argument("--solo-regole", action="store_true")
    a.add_argument("--inventario", action="store_true", help="elenca gli spessori trovati per layer, senza regole")
    a.add_argument("--per-colore", nargs="+", metavar="LAYER", help="con --inventario: distingue per colore gli oggetti di questi layer")
    a.add_argument("--unita", choices=["mm", "cm", "m"])
    a.add_argument("--segna", metavar="COPIA.dxf", help="salva una copia con i problemi cerchiati")
    a.add_argument("--confronta", metavar="PRIMA.dxf", help="segnala muri e pilastri presenti prima e assenti ora")
    a.add_argument("--pdf", metavar="REPORT.pdf")
    a.add_argument("--legge10", metavar="LEGGE10.json", help="uscita di legge10.py: aggiunge al report i valori della relazione")
    a.add_argument("--domande", metavar="TAVOLA.pdf", help="una pagina con pianta, punti numerati e domande, da allegare a un messaggio")
    a.add_argument("--zona", nargs=4, type=float, metavar=("X0", "Y0", "X1", "Y1"), help="considera solo questo riquadro del disegno, in unità del disegno")
    a.add_argument("--zona-prima", nargs=4, type=float, metavar=("X0", "Y0", "X1", "Y1"), help="riquadro dello stato precedente, anche nello stesso file")
    a.add_argument("--sposta-prima", nargs=2, type=float, metavar=("DX", "DY"), help="spostamento che porta il disegno precedente sopra quello nuovo; con --zona-prima, se manca, viene trovato da solo")
    o = a.parse_args()
    if len(o.file) != (1 if o.solo_regole or o.inventario else 2):
        a.error("numero di file errato, vedi --help")
    for uscita in (o.segna, o.pdf, o.domande):
        if uscita and any(os.path.realpath(uscita) == os.path.realpath(f) for f in o.file + [o.confronta or ""]):
            a.error("il file di uscita non può sostituire l'originale")
    doc = None
    if not o.solo_regole:
        import ezdxf
        doc = ezdxf.readfile(in_dxf(o.file[0]))
        k = scala(doc, o.unita)
        if k is None:
            a.error("unità del disegno non impostate: verificarle e indicarle con --unita")
        if o.zona:
            ZONE[id(doc)] = riquadro(o.zona)
        if o.per_colore:
            PER_COLORE.update(x.lower() for x in o.per_colore)
        if not o.unita:
            u = unita_probabile(doc, k)
            if u:
                msg = f"il file dichiara un'unità con cui i muri hanno spessori impossibili: sembra disegnato in {u}. Verificare una quota e ripetere con --unita {u}"
                if not o.inventario:
                    a.error(msg)
                print("ATTENZIONE  " + msg + f". Qui sotto le misure sono già in {u}.")
                k = scala(doc, u)
        if o.inventario:
            return inventario(doc, k)
    with open(o.file[-1], encoding="utf-8") as f:
        regole = json.load(f)
    for p in regole["pacchetti"]:
        for st in p["strati"]:
            if "#" in str(st.get("layer") or ""):
                PER_COLORE.add(st["layer"].rsplit("#", 1)[0].lower())
    controlla_progetto(regole)
    controlla_pacchetti(regole)
    if o.confronta and not doc:
        a.error("--confronta richiede anche il disegno modificato")
    if o.confronta:
        prima = doc if os.path.realpath(o.confronta) == os.path.realpath(o.file[0]) else ezdxf.readfile(in_dxf(o.confronta))
        k0 = k if prima is doc or o.unita else scala(prima, None) or k
        if prima is doc and bool(o.zona) != bool(o.zona_prima):
            a.error("prima e dopo sono nello stesso file: indicare --zona e --zona-prima")
        confronta(prima, doc, regole, k0, k, o.zona_prima and riquadro(o.zona_prima), o.sposta_prima)
    if doc:
        controlla_dxf(doc, regole, k)
        controlla_coerenza(doc, regole, k)
        if o.legge10:
            controlla_legge10(o.legge10)
        coperto = copertura(regole, o.confronta, o.legge10)
        print("\nCOPERTURA")
        for voce, st, nt in coperto:
            print(f"  {st:16} {voce}: {nt}")
        if o.domande:
            scrivi_domande(doc, o.domande, regole)
        if o.segna or o.pdf:
            # Con due piante nello stesso file, o spostate, le demolizioni non si possono sottrarre direttamente.
            dati = misure(doc, regole, k, prima if o.confronta and prima is not doc and not (o.zona_prima or o.sposta_prima) else None) if o.pdf else None
            taglio = None
            if o.pdf:
                import sezioni as S
                try:
                    # Solo con altezze variabili: con quote fisse una sezione non aggiunge niente.
                    taglio = S.prepara(doc, regole, k)
                except (KeyError, TypeError, ValueError, ZeroDivisionError) as err:
                    print(f"Sezioni non disegnate: dati delle falde incompleti ({err})")
            punti = segna(doc, k)
            if o.segna:
                doc.saveas(o.segna)
            if o.pdf:
                scrivi_pdf(doc, o.pdf, os.path.basename(o.file[0]), punti, regole, coperto, dati, taglio)
    c = Counter(e[0] for e in esiti)
    print(f"\nSoglie di legge raccolte il {SOGLIE_AL}: verificare che siano ancora in vigore.")
    print("Totale: " + ", ".join(f"{c[x]} {x}" for x in ("OK", "ERRORE", "AVVISO", "NON VERIFICATO")))
    sys.exit(0 if set(c) <= {"OK"} else 1)


if __name__ == "__main__":
    main()
