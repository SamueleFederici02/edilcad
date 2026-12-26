"""Prova degli errori nascosti: piante casuali corrette, un errore a caso in ognuna, conteggio di quanti vengono trovati.

    python tests/errori_nascosti.py [prove per tipo] [seme] [--json esito.json]
    python tests/errori_nascosti.py --insieme [piante] [seme]      da 2 a 6 errori diversi nella stessa pianta

La geometria e la posizione dell'errore cambiano a ogni prova. Un errore è TROVATO solo se compare un ERRORE o un AVVISO nuovo
che parla della cosa giusta e, quando ha una posizione, entro 1,5 m dal punto. Se compare solo NON VERIFICATO è contato a parte."""
import collections, concurrent.futures as cf, copy, json, math, os, random, re, subprocess, sys, tempfile
import ezdxf
QUI = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(QUI, "..", "edilcad", "scripts", "controlla_dxf.py")


def pianta(r):
    """Casa casuale corretta: stessa logica (sette stanze, muro di spina), misure sempre diverse."""
    t1, ti, t2, tt = r.choice((250, 300, 350, 380)), r.choice((60, 80, 100, 120, 140)), r.choice((250, 300)), r.choice((80, 100, 120))
    a, b = r.randrange(3700, 4700, 10), r.randrange(3700, 4500, 10)     # profondità delle due file
    sud = [r.randrange(int(15.2e6 / a) + 1, 6500), r.randrange(2300, 3600), r.randrange(int(9.6e6 / a) + 1, 4200)]
    nord = [r.randrange(int(14.6e6 / b) + 1, 5000), r.randrange(1700, 2600), r.randrange(1150, 1700)]
    L = sum(sud) + 2 * tt
    nord.append(L - sum(nord) - 3 * tt)
    if nord[3] * b < 9.6e6 or nord[3] > 6000:
        return pianta(r)
    P = {"muri": [], "porte": [], "stanze": [], "quote": [], "pilastri": [], "mis": dict(t1=t1, ti=ti, t2=t2, tt=tt), "linee": {}}
    X0, Y0, X1, Y1 = 0, 0, L, a + t2 + b                                   # facce interne
    ap = {"sud": [], "nord": [], "spina": []}
    xs, x = [], 0
    for n, tipo, l in zip(("Soggiorno", "Cucina", "Camera 1"), ("soggiorno", "cucina", "camera singola"), sud):
        P["stanze"].append([n, tipo, x, 0, x + l, a, 2700]); xs.append(x + l); x += l + tt
    xn, x = [], 0
    for n, tipo, l in zip(("Camera 2", "Bagno", "Corridoio", "Camera 3"), ("camera doppia", "bagno", "corridoio", "camera singola"), nord):
        P["stanze"].append([n, tipo, x, a + t2, x + l, Y1, 2400 if tipo in ("bagno", "corridoio") else 2700]); xn.append(x + l); x += l + tt
    P["finestre"] = {}
    for s in P["stanze"]:
        n, tipo, x0, y0, x1, y1, _ = s
        if tipo == "corridoio":
            continue
        area, alt = (x1 - x0) * (y1 - y0) / 1e6, 1500 if tipo != "bagno" else 600
        w = min(x1 - x0 - 500, max(800, math.ceil(area / 7.4 / alt * 1e6 / 1000 * 1000 / 10) * 10))
        alt = max(alt, math.ceil(area / 7.6 * 1e6 / w / 10) * 10) if tipo != "bagno" else alt
        lib = x1 - x0 - w - 400
        ing = r.choice((900, 1000)) if n == "Soggiorno" else 0
        if ing:
            p0 = x0 + 250
            ap["sud"].append((p0, p0 + ing)); P["porte"].append(["ing", p0, 0, p0 + ing, 0])
            p = x0 + 250 + ing + 400
            if p + w > x1 - 200:
                return pianta(r)
        else:
            p = x0 + 200 + r.randrange(0, max(1, lib), 10)
        ap["sud" if y0 == 0 else "nord"].append((p, p + w))
        P["finestre"][n] = [w, alt]
    # porte sulla spina: corridoio con cucina o soggiorno, e camera 1 con camera 3
    def comune(s1, s2):
        a0, a1 = max(s1[2], s2[2]) + 150, min(s1[4], s2[4]) - 150
        return (a0, a1) if a1 - a0 >= 850 else None
    st = {s[0]: s for s in P["stanze"]}
    for u, v in (("Corridoio", "Cucina"), ("Corridoio", "Soggiorno"), ("Camera 3", "Camera 1")):
        c = comune(st[u], st[v])
        if c and not any(q[0] < c[1] + 300 and c[0] - 300 < q[1] for q in ap["spina"]):
            w = r.choice((800, 850, 900)); w = min(w, int(c[1] - c[0]))
            p = c[0] + r.randrange(0, max(1, int(c[1] - c[0] - w) + 1))
            ap["spina"].append((p, p + w)); P["porte"].append(["int", p, a, p + w, a])
    def fila(lay, y0, y1, da, fino, vuoti):
        x = da
        for p, q in sorted(vuoti):
            P["muri"].append([lay, x, y0, p, y1]); x = q
        P["muri"].append([lay, x, y0, fino, y1])
    fila("A-MURO-PORT-M1", -t1, 0, -t1, L + t1, ap["sud"]); fila("A-MURO-PORT-M1", Y1, Y1 + t1, -t1, L + t1, ap["nord"])
    fila("A-ISOL-M1", -t1 - ti, -t1, -t1, L + t1, ap["sud"]); fila("A-ISOL-M1", Y1 + t1, Y1 + t1 + ti, -t1, L + t1, ap["nord"])
    for x0, x1, i0, i1 in ((-t1, 0, -t1 - ti, -t1), (L, L + t1, L + t1, L + t1 + ti)):
        P["muri"] += [["A-MURO-PORT-M1", x0, 0, x1, Y1], ["A-ISOL-M1", i0, -t1 - ti, i1, Y1 + t1 + ti]]
    fila("A-MURO-PORT-M2", a, a + t2, 0, L, ap["spina"])
    for x, y0, y1 in [(q, 0, a) for q in xs[:2]] + [(q, a + t2, Y1) for q in xn[:3]]:
        w = r.choice((800, 850, 900)); p = y0 + r.randrange(200, int(y1 - y0 - w - 200), 10)
        P["muri"] += [["A-MURO-TRAM-T1", x, y0, x + tt, p], ["A-MURO-TRAM-T1", x, p + w, x + tt, y1]]
        P["porte"].append(["int", x, p, x, p + w])
    s = st["Soggiorno"]
    lato = r.choice((250, 300, 350))
    px, py = r.randrange(s[2] + 1200, s[4] - 1200 - lato), r.randrange(1200, a - 1200 - lato)
    P["pilastri"].append([px, py, px + lato, py + lato])
    for s in P["stanze"]:
        P["quote"].append([s[2], s[4], -900 if s[3] == 0 else Y1 + 900, None])
    q = r.randrange(len(P["quote"]))
    P["quote"][q][3] = f"{(P['quote'][q][1] - P['quote'][q][0]) / 1000:.2f}".replace(".", ",")   # una quota scritta a mano, giusta
    return P


STILI = ("contorni in mm", "contorni in cm", "linee sciolte", "ruotata di 90", "ruotata di 23")


def porta(P, x, y):
    """Dalle coordinate della pianta a quelle del disegno, secondo lo stile."""
    g = math.radians({"ruotata di 90": 90, "ruotata di 23": 23}.get(P["stile"], 0))
    u = 0.1 if P["stile"] == "contorni in cm" else 1
    return (x * math.cos(g) - y * math.sin(g)) * u, (x * math.sin(g) + y * math.cos(g)) * u


def scrivi(P, regole, fn):
    cm = P["stile"] == "contorni in cm"
    T, U = lambda x, y: porta(P, x, y), 0.1 if cm else 1
    d = ezdxf.new(units=5 if cm else 4, setup=True)
    m = d.modelspace()
    for n, w in regole["layer"].items():
        d.layers.add(n, lineweight=P["linee"].get(n, round(w["linea_mm"] * 100)))
    def chiusa(lay, pt):
        pt = [T(*q) for q in pt]
        if P["stile"] == "linee sciolte" and lay != "A-LOCALI":
            for a, b in zip(pt, pt[1:] + pt[:1]):
                m.add_line(a, b, dxfattribs={"layer": lay})
        else:
            m.add_lwpolyline(pt, close=True, dxfattribs={"layer": lay})
    def ret(lay, x0, y0, x1, y1):
        chiusa(lay, [(x0, y0), (x1, y0), (x1, y1), (x0, y1)])
    for lay, *q in P["muri"]:
        if len(q) == 8:
            chiusa(lay, [q[i:i + 2] for i in (0, 2, 4, 6)])
        else:
            ret(lay, *q)
    for q in P["pilastri"]:
        ret("A-PILASTRI", *q)
    for t, x0, y0, x1, y1 in P["porte"]:
        m.add_line(T(x0, y0), T(x1, y1), dxfattribs={"layer": "A-PORTE-ING" if t == "ing" else "A-PORTE-INT"})
    for n, _, x0, y0, x1, y1, _ in P["stanze"]:
        ret("A-LOCALI", x0, y0, x1, y1)
        m.add_text(n, height=150 * U, dxfattribs={"layer": "A-LOCALI"}).set_placement(T(x0 + 120, y0 + 150))
    for x0, x1, y, t in P["quote"]:
        m.add_linear_dim(base=T(x0, y), p1=T(x0, y), p2=T(x1, y), angle=math.degrees(math.atan2(T(x1, y)[1] - T(x0, y)[1], T(x1, y)[0] - T(x0, y)[0])), text=t or "<>", dimstyle="EZDXF", override={"dimtxt": 150 * U, "dimasz": 90 * U, "dimlfac": .001 / U, "dimdec": 2, "dimscale": 1}, dxfattribs={"layer": "A-QUOTE"}).render()
    d.saveas(fn)


def regole_di(P):
    M = P["mis"]
    S = lambda n, mm, l, lay: {"nome": n, "spessore_mm": mm, "lambda": l, "layer": lay, "fonte": "Capitolato inventato"}
    fin = lambda n: {"finestre": [{"nome": "F", "larghezza_mm": P["finestre"][n][0], "altezza_mm": P["finestre"][n][1], "davanzale_mm": 900, "quota_apribile": 1.0, "vetro_m2": round(P["finestre"][n][0] * P["finestre"][n][1] / 1e6, 3)}]} if n in P["finestre"] else {}
    return {"intervento": "nuova", "intervento_energetico": "riqualificazione", "zona_climatica": "B", "ags_slv_g": 0.06, "altezze": {"stato": "finite", "fonte": "Capitolato inventato"}, "tolleranza_mm": 2, "layer_portanti": ["A-PILASTRI", "A-MURO-PORT-M1", "A-MURO-PORT-M2"],
            "layer": {n: {"linea_mm": w} for n, w in (("A-MURO-PORT-M1", .5), ("A-MURO-PORT-M2", .5), ("A-MURO-TRAM-T1", .35), ("A-ISOL-M1", .18), ("A-PILASTRI", .5), ("A-LOCALI", .13), ("A-PORTE-INT", .25), ("A-PORTE-ING", .25), ("A-QUOTE", .18))},
            "pacchetti": [{"codice": "M1", "tipo": "parete", "portante": True, "blocco": "semipieni", "strato_portante": "Blocco", "altezza_mm": 2700, "verifica_termica": True, "spessore_totale_mm": M["t1"] + M["ti"] + 30,
                           "strati": [S("Intonaco interno", 15, .7, None), S("Blocco", M["t1"], .2, "A-MURO-PORT-M1"), S("Isolante", M["ti"], .034, "A-ISOL-M1"), S("Intonaco esterno", 15, .9, None)]},
                          {"codice": "M2", "tipo": "parete", "portante": True, "blocco": "pieni", "altezza_mm": 2700, "spessore_totale_mm": M["t2"], "strati": [S("Mattone pieno", M["t2"], None, "A-MURO-PORT-M2")]},
                          {"codice": "T1", "tipo": "tramezzo", "portante": False, "altezza_mm": 2700, "spessore_totale_mm": M["tt"], "strati": [S("Forato", M["tt"], None, "A-MURO-TRAM-T1")]}],
            "locali": {"layer": "A-LOCALI", "elenco": [{"nome": s[0], "tipo": s[1], "altezza_mm": s[6], **fin(s[0])} for s in P["stanze"]]},
            "porte": {"layer_ingresso": "A-PORTE-ING", "layer_interne": "A-PORTE-INT"}}


# ---- errori: ognuno modifica P (disegno) o R (regole) e restituisce (punto o None, parole attese)
def _muro(r, P, lay, minimo=900):
    return r.choice([m for m in P["muri"] if m[0] == lay and max(m[3] - m[1], m[4] - m[2]) > minimo])


def _spessore(r, P, lay, delta):
    m = _muro(r, P, lay)
    vert = m[3] - m[1] < m[4] - m[2]
    i = (1, 3) if vert else (2, 4)
    m[r.choice(i)] += 0
    if lay == "A-ISOL-M1":     # si muove la faccia esterna
        fuori = i[0] if m[i[0]] < 0 and m[i[1]] <= 0 else i[1]
        m[fuori] += delta if fuori == i[1] else -delta
    else:
        m[i[1]] += delta
    return ((m[1] + m[3]) / 2, (m[2] + m[4]) / 2), max(m[3] - m[1], m[4] - m[2])


def isolante_sottile(r, P, R):
    p, l = _spessore(r, P, "A-ISOL-M1", -r.choice((10, 20, 30))); return p, l, r"Isolante.*misurati"
def isolante_grosso(r, P, R):
    p, l = _spessore(r, P, "A-ISOL-M1", r.choice((10, 20, 30))); return p, l, r"Isolante.*misurati"
def isolante_mancante(r, P, R):
    m = _muro(r, P, "A-ISOL-M1"); P["muri"].remove(m); return ((m[1] + m[3]) / 2, (m[2] + m[4]) / 2), max(m[3] - m[1], m[4] - m[2]), r"[Ii]solante"
def portante_sottile(r, P, R):
    p, l = _spessore(r, P, r.choice(("A-MURO-PORT-M1", "A-MURO-PORT-M2")), -r.choice((20, 50, 100))); return p, l, r"(Blocco|Mattone).*misurati"
def tramezzo_diverso(r, P, R):
    p, l = _spessore(r, P, "A-MURO-TRAM-T1", r.choice((-20, 20, 40))); return p, l, r"Forato.*misurati"
def muro_non_parallelo(r, P, R):
    m = _muro(r, P, "A-MURO-TRAM-T1", 1500); lay, x0, y0, x1, y1 = m; d = r.choice((30, 50))
    m[:] = [lay, x0, y0, x1, y0, x1 + d, y1, x0, y1]; return ((x0 + x1) / 2, (y0 + y1) / 2), y1 - y0, r"Forato|parallel|faccia opposta"
def muro_layer_sbagliato(r, P, R):
    m = _muro(r, P, "A-MURO-TRAM-T1"); m[0] = "A-MURO-PORT-M2"; return ((m[1] + m[3]) / 2, (m[2] + m[4]) / 2), max(m[3] - m[1], m[4] - m[2]), r"Mattone.*misurati"
def muro_staccato(r, P, R):
    m = r.choice([m for m in P["muri"] if m[0] == "A-MURO-TRAM-T1" and m[4] - m[2] > 700]); d = r.choice((100, 150, 200)); basso = any(abs(m[2] - s[3]) < 1 for s in P["stanze"])
    if basso: m[2] += d; y = m[2]
    else: m[4] -= d; y = m[4]
    return ((m[1] + m[3]) / 2, y), 0, r"staccat|non tocca|vuoto|si ferma"
def muro_doppio(r, P, R):
    m = _muro(r, P, r.choice(("A-MURO-TRAM-T1", "A-MURO-PORT-M2"))); d = r.choice((0, 15)); P["muri"].append([m[0], m[1] + d, m[2] + d, m[3] + d, m[4] + d])
    return ((m[1] + m[3]) / 2, (m[2] + m[4]) / 2), max(m[3] - m[1], m[4] - m[2]), r"due volte|sovrappost|misurati"
def porta_stretta(r, P, R):
    p = r.choice([p for p in P["porte"] if p[0] == "int"]); w = r.choice((600, 650, 700))
    if p[1] == p[3]: p[4] = p[2] + w
    else: p[3] = p[1] + w
    return ((p[1] + p[3]) / 2, (p[2] + p[4]) / 2), 0, r"porta interna"
def ingresso_stretto(r, P, R):
    p = next(p for p in P["porte"] if p[0] == "ing"); p[3] = p[1] + r.choice((700, 750, 780)); return ((p[1] + p[3]) / 2, 0), 0, r"porta di ingresso"
def quota_scritta_male(r, P, R):
    q = next(q for q in P["quote"] if q[3]); q[3] = f"{(q[1] - q[0]) / 1000 + r.choice((-.3, -.1, .05, .1, .25)):.2f}".replace(".", ","); return ((q[0] + q[1]) / 2, q[2]), 0, r"[Qq]uota"
def camera_piccola(r, P, R):
    s = next(s for s in P["stanze"] if s[0] == "Camera 1"); s[4] = s[2] + round(r.uniform(7.2, 8.8) * 1e6 / (s[5] - s[3])); return None, 0, r"Camera 1.*minimo 9"
def finestra_piccola(r, P, R):
    n = r.choice(("Soggiorno", "Cucina", "Camera 1", "Camera 2", "Camera 3")); f = next(l for l in R["locali"]["elenco"] if l["nome"] == n)["finestre"][0]; q = r.uniform(.5, .85); f["larghezza_mm"] = round(f["larghezza_mm"] * q); f["vetro_m2"] = round(f["vetro_m2"] * q, 3); return None, 0, n + r".*(finestrat|illuminante)"
def finestra_diversa_dal_disegno(r, P, R):
    n = r.choice(("Soggiorno", "Cucina", "Camera 1", "Camera 2", "Camera 3")); f = next(l for l in R["locali"]["elenco"] if l["nome"] == n)["finestre"][0]; f["larghezza_mm"] += r.choice((200, 300, 400)); return None, 0, n + r".*(vano|disegn)"
def stanza_bassa(r, P, R):
    l = r.choice(R["locali"]["elenco"]); l["altezza_mm"] -= r.choice((50, 100, 200)); return None, 0, l["nome"] + r".*altezza"
def stratigrafia_sbagliata(r, P, R):
    R["pacchetti"][0]["spessore_totale_mm"] += r.choice((-30, -10, 10, 20)); return None, 0, r"M1: somma"
def poco_isolamento(r, P, R):
    s = R["pacchetti"][0]["strati"]; s[1]["lambda"], s[2]["lambda"] = .8, .2; return None, 0, r"M1: U "
def linea_sbagliata(r, P, R):
    n = r.choice([n for n in R["layer"]]); P["linee"][n] = 100; return None, 0, n + r": linea"
def pilastro_tolto(r, P, R):
    q = P["pilastri"].pop(); return ((q[0] + q[2]) / 2, (q[1] + q[3]) / 2), 0, r"FERMARSI"
def pilastro_ridotto(r, P, R):
    q = P["pilastri"][0]; q[2] -= r.choice((80, 100, 120)); return ((q[0] + q[2]) / 2, (q[1] + q[3]) / 2), 0, r"FERMARSI"
def pilastro_spostato(r, P, R):
    q = P["pilastri"][0]; c = ((q[0] + q[2]) / 2, (q[1] + q[3]) / 2); d = r.choice((-400, 300, 500)); q[0] += d; q[2] += d; return c, 0, r"FERMARSI"
def apertura_nel_portante(r, P, R):
    m = _muro(r, P, r.choice(("A-MURO-PORT-M1", "A-MURO-PORT-M2")), 1700); w = r.choice((600, 800, 900)); o = m[:]
    if m[3] - m[1] > m[4] - m[2]: p = m[1] + r.randrange(300, int(m[3] - m[1] - w - 300)); m[3] = p; o[1] = p + w; c = (p + w / 2, (m[2] + m[4]) / 2)
    else: p = m[2] + r.randrange(300, int(m[4] - m[2] - w - 300)); m[4] = p; o[2] = p + w; c = ((m[1] + m[3]) / 2, p + w / 2)
    P["muri"].append(o); return c, w, r"FERMARSI"
def vano_allargato(r, P, R):
    m = r.choice([m for m in P["muri"] if m[0] == "A-MURO-PORT-M2" and m[3] - m[1] > 900]); d = r.choice((200, 300, 400))
    if any(o is not m and o[0] == m[0] and abs(o[3] - m[1]) < 1500 and o[3] < m[1] for o in P["muri"]): c = (m[1] + d / 2, (m[2] + m[4]) / 2); m[1] += d
    else: c = (m[3] - d / 2, (m[2] + m[4]) / 2); m[3] -= d
    return c, 0, r"FERMARSI"
def portante_assottigliato(r, P, R):
    p, l = _spessore(r, P, "A-MURO-PORT-M2", -r.choice((50, 80, 120))); return p, l, r"FERMARSI"


SEMPLICI = [isolante_sottile, isolante_grosso, isolante_mancante, portante_sottile, tramezzo_diverso, muro_non_parallelo, muro_layer_sbagliato, muro_staccato, muro_doppio, porta_stretta, ingresso_stretto,
            quota_scritta_male, camera_piccola, finestra_piccola, finestra_diversa_dal_disegno, stanza_bassa, stratigrafia_sbagliata, poco_isolamento, linea_sbagliata]
STRUTTURE = [pilastro_tolto, pilastro_ridotto, pilastro_spostato, apertura_nel_portante, vano_allargato, portante_assottigliato]


def controlla(dxf, reg, prima=None):
    r = subprocess.run([sys.executable, "-W", "ignore", SCRIPT, dxf, reg] + (["--confronta", prima] if prima else []), capture_output=True, text=True)
    if "Totale:" not in r.stdout:
        return None, r.stderr[-300:]
    return [l for l in r.stdout.splitlines() if re.match(r"(ERRORE|AVVISO|NON VERIFICATO)\s", l)], ""


def prova(arg):
    tipo, seme, cartella = arg
    r = random.Random(f"{tipo}-{seme}")
    P = pianta(r); R = regole_di(P); P["stile"] = STILI[int(seme.split(".")[1]) % len(STILI)]
    f = lambda n: os.path.join(cartella, f"{tipo}-{seme}-{n}")
    scrivi(P, R, f("prima.dxf")); json.dump(R, open(f("prima.json"), "w"))
    strutt = tipo in [x.__name__ for x in STRUTTURE] or tipo == "nessun_errore_con_confronto"
    base, err = controlla(f("prima.dxf"), f("prima.json"), f("prima.dxf") if strutt else None)
    if base is None:
        return tipo, seme, "CRASH", err
    if tipo.startswith("nessun_errore"):
        male = [l for l in base if not l.startswith("NON")]
        return tipo, seme, "FALSO ALLARME" if male else "PULITO", male[:3] + [P["stile"]]
    p, lung, parole = globals()[tipo](r, P, R)
    scrivi(P, R, f("dopo.dxf")); json.dump(R, open(f("dopo.json"), "w"))
    nuove, err = controlla(f("dopo.dxf"), f("dopo.json"), f("prima.dxf") if strutt else None)
    if nuove is None:
        return tipo, seme, "CRASH", err
    nuove = [l for l in nuove if l not in base]
    p = p and porta(P, *p)
    va = lambda l: giusta(l, p, lung, parole, P["stile"])
    forti, deboli = [l for l in nuove if not l.startswith("NON") and va(l)], [l for l in nuove if l.startswith("NON") and va(l)]
    return tipo, seme, "TROVATO" if forti else "DA VERIFICARE" if deboli else "SFUGGITO", (forti or deboli or nuove)[:2] + [P["stile"]]


class Pezzo(list):
    """Un elemento della pianta con un numero, per sapere se due errori toccano la stessa cosa."""
    uid = None


def impronta(P, R):
    d = {(q, e.uid): tuple(e) for q in ("muri", "porte", "pilastri", "quote", "stanze") for e in P[q] if isinstance(e, Pezzo)}
    d.update({("linea", k): v for k, v in P["linee"].items()})
    for l in R["locali"]["elenco"]:
        d.update({(l["nome"], k): json.dumps(v) for k, v in l.items()})
    for q in R["pacchetti"]:
        d.update({(q["codice"], k): json.dumps(v) for k, v in q.items()})
    return d


def giusta(l, p, lung, parole, stile):
    """La riga parla di questo errore? Parole attese e, se c'è una posizione, entro un metro e mezzo."""
    if not re.search(parole, l):
        return False
    u = 0.1 if stile == "contorni in cm" else 1
    q = re.findall(r"\((-?\d+\.\d+), (-?\d+\.\d+)\)", l)
    return p is None or not q or any(math.dist(p, (float(a), float(b))) < (1500 + lung / 2) * u for a, b in q)


def prova_insieme(arg):
    seme, i, cartella = arg
    r = random.Random(f"insieme-{seme}-{i}")
    P = pianta(r); R = regole_di(P); P["stile"] = STILI[i % len(STILI)]
    n = 0
    for q in ("muri", "porte", "pilastri", "quote", "stanze"):
        P[q] = [Pezzo(e) for e in P[q]]
        for e in P[q]:
            e.uid = n = n + 1
    f = lambda q: os.path.join(cartella, f"insieme-{i}-{q}")
    scrivi(P, R, f("prima.dxf")); json.dump(R, open(f("prima.json"), "w"))
    base, err = controlla(f("prima.dxf"), f("prima.json"), f("prima.dxf"))
    if base is None:
        return i, P["stile"], None, err, []
    messi, toccati, quanti = [], set(), r.randint(2, 6)
    tipi = SEMPLICI + STRUTTURE
    for t in r.sample(tipi, len(tipi)):
        if len(messi) == quanti:
            break
        P1, R1 = copy.deepcopy(P), copy.deepcopy(R)
        a = impronta(P1, R1)
        try:
            punto, lung, parole = t(r, P1, R1)
        except (IndexError, StopIteration, ValueError):
            continue  # non resta un elemento adatto
        b = impronta(P1, R1)
        cambiati = {k for k in a.keys() | b.keys() if a.get(k) != b.get(k)}
        # Due errori sullo stesso elemento si annullerebbero o diventerebbero uno solo.
        if cambiati & toccati:
            continue
        toccati |= cambiati
        P, R = P1, R1
        messi.append((t.__name__, punto and porta(P, *punto), lung, parole))
    scrivi(P, R, f("dopo.dxf")); json.dump(R, open(f("dopo.json"), "w"))
    nuove, err = controlla(f("dopo.dxf"), f("dopo.json"), f("prima.dxf"))
    if nuove is None:
        return i, P["stile"], None, err, [m[0] for m in messi]
    nuove = [l for l in nuove if l not in base]
    esiti = []
    for nome, punto, lung, parole in messi:
        buone = [l for l in nuove if giusta(l, punto, lung, parole, P["stile"])]
        esiti.append((nome, "TROVATO" if any(not l.startswith("NON") for l in buone) else "DA VERIFICARE" if buone else "SFUGGITO"))
    spaiate = [l for l in nuove if not l.startswith("NON") and not any(giusta(l, *m[1:], P["stile"]) for m in messi)]
    return i, P["stile"], esiti, spaiate, nuove


def insieme(n=100, seme=1):
    with tempfile.TemporaryDirectory() as c, cf.ProcessPoolExecutor(os.cpu_count()) as ex:
        ris = list(ex.map(prova_insieme, [(seme, i, c) for i in range(n)]))
    tutti = [(i, st, *e) for i, st, es, _, _ in ris if es for e in es]
    conta = collections.Counter(e for *_, e in tutti)
    print(f"{n} piante, {len(tutti)} errori: trovati {conta['TROVATO']}, da verificare {conta['DA VERIFICARE']}, sfuggiti {conta['SFUGGITO']}, crash {sum(es is None for _, _, es, _, _ in ris)}")
    print(f"Piante con tutti gli errori trovati: {sum(bool(es) and all(e == 'TROVATO' for _, e in es) for _, _, es, _, _ in ris)} su {n}")
    print(f"Segnalazioni che non corrispondono a un errore inserito: {sum(len(sp) for _, _, es, sp, _ in ris if es)}")
    for i, st, es, sp, nuove in ris:
        if es is None:
            print("CRASH", i, st, sp, nuove)
        elif any(e != "TROVATO" for _, e in es):
            print(i, st, [q for q in es if q[1] != "TROVATO"], "| insieme a", [q[0] for q in es if q[1] == "TROVATO"])
    return ris


def main(n=15, seme=1, uscita=None):
    tipi = [x.__name__ for x in SEMPLICI + STRUTTURE]
    with tempfile.TemporaryDirectory() as c, cf.ProcessPoolExecutor(os.cpu_count()) as ex:
        ris = list(ex.map(prova, [(t, f"{seme}.{i}", c) for t in tipi + ["nessun_errore", "nessun_errore_con_confronto"] for i in range(n)]))
    conta = collections.defaultdict(collections.Counter)
    for t, _, e, _ in ris:
        conta[t][e] += 1
    print(f"{'errore inserito':34}{'trovato':>9}{'da verif.':>11}{'sfuggito':>10}{'crash':>7}")
    for t in tipi:
        c_ = conta[t]
        print(f"{t.replace('_', ' '):34}{c_['TROVATO']:>9}{c_['DA VERIFICARE']:>11}{c_['SFUGGITO']:>10}{c_['CRASH']:>7}")
    tot = sum((conta[t] for t in tipi), collections.Counter())
    print(f"\nTotale: trovati {tot['TROVATO']} su {sum(tot.values())}, da verificare {tot['DA VERIFICARE']}, sfuggiti {tot['SFUGGITO']}, crash {tot['CRASH']}")
    for i, st in enumerate(STILI):
        q = [e for t, s, e, _ in ris if int(s.split(".")[1]) % len(STILI) == i and not t.startswith("nessun")]
        print(f"  {st:18} {q.count('TROVATO')} su {len(q)}")
    pul = conta["nessun_errore"] + conta["nessun_errore_con_confronto"]
    print(f"Piante corrette: {pul['PULITO']} senza allarmi su {sum(pul.values())}")
    if uscita:
        json.dump(ris, open(uscita, "w"), ensure_ascii=False, indent=1)
    return ris


if __name__ == "__main__":
    a = sys.argv[1:]
    if "--insieme" in a:
        insieme(*[int(x) for x in a if x.isdigit()])
        sys.exit()
    u = a[a.index("--json") + 1] if "--json" in a else None
    num = [int(x) for i, x in enumerate(a) if x.isdigit() and (not i or a[i - 1] != "--json")]
    main(*(num + [15, 1][len(num):]), u)
