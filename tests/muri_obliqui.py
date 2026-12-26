#!/usr/bin/env python3
"""Prova del ricalco: piante inventate con muri inclinati, stampate e rovinate come una scansione vecchia.

    python3 tests/muri_obliqui.py [quante] [--doppia] [--seme N] [--salva cartella]

Di ogni pianta si conoscono i muri. Conta quanti ne ritrova `planimetria.py rileva`, con che scarto, e quanti ne inventa.
Non è nella serie di test automatici: impiega circa un secondo a pianta.
"""
import argparse, json, math, os, random, re, subprocess, sys, tempfile
import cv2
import numpy as np

QUI = os.path.dirname(os.path.abspath(__file__))
PLAN = os.path.join(QUI, "..", "edilcad", "scripts", "planimetria.py")


def pianta(r):
    """Muri (da, a, spessore) in pixel: perimetro con uno o due lati storti, un divisorio dritto e uno o due inclinati."""
    x0, y0, w, h = 180, 180, r.randint(900, 1300), r.randint(700, 950)
    est, div = r.choice([14, 18, 22]), r.choice([8, 10, 12])
    d1, d2 = r.choice([(0, r.randint(60, 220)), (r.randint(60, 220), 0), (r.randint(60, 160), r.randint(-160, -60))])
    A, B, C, D = (x0, y0), (x0 + w, y0 + d1), (x0 + w, y0 + h + d2), (x0, y0 + h)
    muri = [(A, B, est), (B, C, est), (C, D, est), (D, A, est)]
    su = lambda x: A[1] + (B[1] - A[1]) * (x - x0) / w
    giu = lambda x: D[1] + (C[1] - D[1]) * (x - x0) / w
    x = x0 + r.uniform(.35, .6) * w
    muri.append(((x, su(x)), (x, giu(x)), div))
    y1 = r.uniform(.3, .6)
    p = (x0, su(x0) + y1 * (giu(x0) - su(x0)))
    ang = r.choice([-1, 1]) * r.uniform(5, 25)
    muri.append((p, (x, p[1] + math.tan(math.radians(ang)) * (x - x0)), div))
    if r.random() < .5:
        # Smusso a circa 45 gradi nella stanza di destra.
        q = r.randint(150, 240)
        muri.append(((x, su(x) + q), (x + q, su(x + q)), div))
    return muri, (x0 * 2 + w + 60, y0 * 2 + h + 260)


def stampa(muri, forma, r, doppia):
    f = 3
    im = np.full((forma[1] * f, forma[0] * f), 255, np.uint8)
    quad = lambda a, b, s: (lambda l: np.array([[a[0] - (b[1] - a[1]) / l * s / 2, a[1] + (b[0] - a[0]) / l * s / 2], [b[0] - (b[1] - a[1]) / l * s / 2, b[1] + (b[0] - a[0]) / l * s / 2],
                                               [b[0] + (b[1] - a[1]) / l * s / 2, b[1] - (b[0] - a[0]) / l * s / 2], [a[0] + (b[1] - a[1]) / l * s / 2, a[1] - (b[0] - a[0]) / l * s / 2]]))(math.dist(a, b))
    disegna = lambda c, piu, v: [cv2.fillPoly(im, [(quad(a, b, s + piu) * f).round().astype(np.int32)], v) for a, b, s in muri] + \
                                [cv2.circle(im, (round(p[0] * f), round(p[1] * f)), round((s + piu) / 2 * f), v, -1) for a, b, s in muri[:4] for p in (a, b)]
    disegna(im, 0, 20)
    if doppia:
        disegna(im, -5, 255)
    # Scritte, una quota sottile e una porta: segni che non sono muri.
    for t in ("CAMERA", "H = 2,70", "CUCINA"):
        cv2.putText(im, t, (r.randint(250, forma[0] - 450) * f, r.randint(300, forma[1] - 350) * f), 0, 1.0 * f, 60, 2 * f)
    cv2.line(im, (180 * f, 110 * f), ((forma[0] - 200) * f, 110 * f), 60, f)
    im = cv2.resize(im, forma, interpolation=cv2.INTER_AREA)
    g = r.uniform(-1.5, 1.5)
    M = cv2.getRotationMatrix2D((forma[0] / 2, forma[1] / 2), g, 1)
    im = cv2.warpAffine(im, M, forma, flags=cv2.INTER_CUBIC, borderValue=255)
    # Carta ingiallita, macchie, inchiostro sbiadito, grana, compressione.
    n = np.random.default_rng(r.randint(0, 10**9))
    macchie = cv2.resize(n.normal(0, 14, (forma[1] // 60, forma[0] // 60)).astype(np.float32), forma, interpolation=cv2.INTER_CUBIC)
    q = im.astype(np.float32) * 0.72 + 55 + macchie + n.normal(0, 9, im.shape)
    q = cv2.GaussianBlur(q, (3, 3), 0).clip(0, 255).astype(np.uint8)
    q = cv2.imdecode(cv2.imencode(".jpg", q, [cv2.IMWRITE_JPEG_QUALITY, 55])[1], 0)
    return q, [(tuple(M @ (*a, 1)), tuple(M @ (*b, 1)), s) for a, b, s in muri]


def distanza(p, a, b):
    l = math.dist(a, b)
    t = max(0, min(1, ((p[0] - a[0]) * (b[0] - a[0]) + (p[1] - a[1]) * (b[1] - a[1])) / l ** 2))
    return math.dist(p, (a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1])))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("quante", nargs="?", type=int, default=40); ap.add_argument("--doppia", action="store_true")
    ap.add_argument("--seme", type=int, default=1); ap.add_argument("--salva")
    o = ap.parse_args()
    tot = trovati = inventati = 0
    scarti, storti, spess, persi = [], [], [], []
    with tempfile.TemporaryDirectory() as t:
        for n in range(o.quante):
            r = random.Random(o.seme * 1000 + n)
            muri, forma = pianta(r)
            im, veri = stampa(muri, forma, r, o.doppia)
            f, j = os.path.join(o.salva or t, f"{n}.png"), os.path.join(o.salva or t, f"{n}.json")
            cv2.imwrite(f, im)
            c = subprocess.run([sys.executable, PLAN, "prepara", f, f + "-dritta.png"], capture_output=True, text=True)
            g = float(re.search(r"Raddrizzata di (-?[\d.]+)", c.stdout)[1])
            M = cv2.getRotationMatrix2D((forma[0] / 2, forma[1] / 2), g if abs(g) > 0.03 else 0, 1)
            veri = [(tuple(M @ (*a, 1)), tuple(M @ (*b, 1)), s) for a, b, s in veri]
            f += "-dritta.png"
            c = subprocess.run([sys.executable, PLAN, "rileva", f, "--json", j, "--lunghezza-min", "40"] + (["--doppia-linea", "6", "28"] if o.doppia else []), capture_output=True, text=True)
            if c.returncode:
                sys.exit(c.stderr)
            d = json.load(open(j))
            prop = d["muri_pieni"] + d["muri_doppia_linea"] + d["muri_inclinati"]
            usati = set()
            for a, b, s in veri:
                tot += 1
                quota = np.zeros(200, bool)
                for i, w in enumerate(prop):
                    ang = abs((math.degrees(math.atan2(w["a"][1] - w["da"][1], w["a"][0] - w["da"][0]) - math.atan2(b[1] - a[1], b[0] - a[0])) + 90) % 180 - 90)
                    if ang > 2 or max(distanza(w["da"], a, b), distanza(w["a"], a, b)) > 26:
                        continue
                    usati.add(i)
                    storti.append(ang)
                    scarti.append(distanza([(w["da"][k] + w["a"][k]) / 2 for k in (0, 1)], a, b))
                    spess.append(abs(w["spessore_px"] - s))
                    for k, u in enumerate(np.linspace(0, 1, 200)):
                        quota[k] |= distanza((a[0] + u * (b[0] - a[0]), a[1] + u * (b[1] - a[1])), w["da"], w["a"]) < 3
                if quota.mean() >= 0.85:
                    trovati += 1
                else:
                    persi.append((n, "mancato", round(math.degrees(math.atan2(b[1] - a[1], b[0] - a[0])), 1), "gradi, spesso", s, "px, trovato al", round(float(quota.mean()), 2)))
            altri = [i for i in range(len(prop)) if i not in usati]
            inventati += len(altri)
            if altri:
                persi.append((n, "in più", [[round(v) for v in prop[i]["da"] + prop[i]["a"]] for i in altri]))
    pr = lambda v: f"mediana {np.median(v):.2f}, 95% entro {np.percentile(v, 95):.2f}"
    print(f"Muri ritrovati: {trovati} su {tot}. Proposte sbagliate: {inventati} in {o.quante} piante")
    print(f"Scarto in pixel: {pr(scarti)}. Angolo in gradi: {pr(storti)}. Spessore in pixel: {pr(spess)}")
    for p in persi:
        print("  ", *p)


if __name__ == "__main__":
    main()
