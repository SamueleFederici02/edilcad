#!/usr/bin/env python3
"""Legge una relazione "Legge 10" in PDF con testo selezionabile: stratigrafie e tabelle di verifica.

    python3 legge10.py relazione.pdf [altri.pdf ...] [--json legge10.json]

Riporta quello che c'è scritto e ne controlla la coerenza interna. Non rifà il calcolo energetico.
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys

NUM = r"-?\d{1,3}(?:\.\d{3})*(?:,\d+)?|-?\d+(?:,\d+)?"
VERIFICA = re.compile(rf"^\s*(?:\d+\s+)?(.*?)\s{{2,}}({NUM}|-{{2,}})\s+({NUM}|-{{2,}})\s+\[(.)\]\s*NA\*?\s*\[(.)\]\s*SI\s*\[(.)\]\s*NO")
# Grandezze per cui il valore di progetto deve stare sotto il limite, o sopra.
SOTTO = r"trasmittanza|H.T\b|\bEP|EPH|energia primaria|trasmissione solare|Asol|scambio termico|Yie|periodica"
SOPRA = r"rendimento|efficienz[ae]|riflettanza|\bCOP\b|\bEER\b|η"


def numero(t):
    try:
        return float(t.replace(".", "").replace(",", "."))
    except ValueError:
        return None


def pagine(pdf):
    if not shutil.which("pdftotext"):
        sys.exit("serve pdftotext (pacchetto poppler-utils)")
    r = subprocess.run(["pdftotext", "-layout", pdf, "-"], capture_output=True, text=True)
    if r.returncode:
        sys.exit(f"{pdf}: PDF non leggibile")
    if len(r.stdout.strip()) < 200:
        sys.exit(f"{pdf}: nessun testo, è una scansione. Leggere le tabelle dall'immagine e farle confermare")
    return r.stdout.split("\f")


def strutture(testo, pagina, file):
    """Tabelle 'Caratteristiche termoigrometriche': strati dall'interno verso l'esterno."""
    out = []
    tutte = [r for r in testo.splitlines() if r.strip()]
    # Ogni tabella comincia con "N  Descrizione  Spessore  λ ..."; il nome è la riga sopra.
    capi = [i for i, r in enumerate(tutte) if i and re.match(r"\s*N\s+Descrizione\s+Spessore\s+\S", r)]
    for n, i in enumerate(capi):
        righe = tutte[i - 1:capi[n + 1] - 1 if n + 1 < len(capi) else None]
        blocco = "\n".join(righe)
        fine = next((i for i, r in enumerate(righe) if re.match(r"\s*Spessore totale", r)), None)
        if fine is None or not righe:
            continue
        nome = re.sub(r"\s+", " ", righe[0].strip())
        inizio = next((i for i, r in enumerate(righe) if "verso l'esterno" in r or "verso l’esterno" in r), 1)
        strati, sospeso = [], None
        for r in righe[inizio + 1:fine]:
            m = re.match(r"\s*(\d{1,2})\s+(\S.*)$", r)
            corpo = m[2] if m else r.strip()
            coda = re.search(rf"(?:^|\s{{2,}})((?:(?:{NUM})\s*)+)$", corpo)
            valori = [numero(v) for v in coda[1].split()] if coda else []
            desc = corpo[:coda.start()].strip() if coda else corpo.strip()
            if m:
                strati.append({"nome": desc, "spessore_mm": None, "resistenza": None})
            if not strati:
                continue
            s = strati[-1]
            if not m and desc:
                s["nome"] = f"{s['nome']} {desc}".strip()
            if len(valori) >= 2 and s["spessore_mm"] is None:
                s["spessore_mm"], s["resistenza"] = round(valori[0] * 10, 2), valori[-1]
        def dopo(etichetta):
            m = re.search(rf"{etichetta}\s+({NUM})", blocco)
            return numero(m[1]) if m else None
        out.append({"nome": nome, "codice": re.sub(r"\W+$", "", nome.split()[0]), "strati": strati, "spessore_totale_mm": round((numero(re.findall(NUM, righe[fine])[0]) or 0) * 10, 1),
                    "u": dopo(r"Trasmittanza termica \[W/m²K\]"), "rsi": dopo("Resistenza superficiale interna"), "rse": dopo("Resistenza superficiale esterna"),
                    "pagina": pagina, "file": file})
    return out


def strutture_edilclima(testo, pagina, file):
    """Schede di Edilclima: "Descrizione della struttura: ...  Codice: M1", spessori in mm, colonne s / Cond. / R."""
    out = []
    schede = re.split(r"(?m)^(?=\s*Descrizione della struttura:)", testo)[1:]
    for blocco in schede:
        t = re.match(r"\s*Descrizione della struttura:\s*(.+?)\s{2,}Codice:\s*(\S+)", blocco)
        if not t or "Stratigrafia:" not in blocco:
            continue
        testa, tabella = blocco.split("Stratigrafia:", 1)
        def dopo(etichetta, dove=testa):
            m = re.search(rf"(?m)^\s*{etichetta}\s+({NUM})\b", dove)
            return numero(m[1]) if m else None
        strati, rsi, rse, prima, libero = [], None, None, [], None
        for r in tabella.splitlines()[1:]:
            if "Legenda" in r:
                break
            sup = re.match(rf"\s*-\s+Resistenza superficiale (interna|esterna)\s+-\s+-\s+({NUM})", r)
            m = re.match(rf"\s*(\d{{1,2}})\s+(?:([A-Za-zÀ-ù(].*?)\s{{2,}})?({NUM})\s+({NUM}|-)\s+({NUM}|-)(?:\s|$)", r)
            if sup:
                # La prima riga è il lato interno o esterno a seconda della scheda: conta l'etichetta.
                rsi, rse = (numero(sup[2]), rse) if sup[1] == "interna" else (rsi, numero(sup[2]))
                if strati:
                    libero = None
            elif m:
                # Se la descrizione va a capo, la riga con i numeri non la contiene: sta sopra e sotto.
                strati.append({"nome": m[2] or " ".join(prima), "spessore_mm": numero(m[3]), "resistenza": numero(m[5]) if m[5] != "-" else 0.0 if numero(m[3]) == 0 else None,
                               "lambda": numero(m[4]) if m[4] != "-" else None})
                libero, prima = (None if m[2] else strati[-1]), []
            elif re.search(r"[A-Za-z<>%]", r) and not re.match(r"\s*N\.\s", r):
                if libero:
                    libero["nome"] = f"{libero['nome']} {r.strip()}"
                    libero = None
                else:
                    prima.append(r.strip())
        out.append({"nome": f"{t[2]} {re.sub(r'\s+', ' ', t[1])}", "codice": t[2], "strati": strati, "spessore_totale_mm": dopo("Spessore") or 0.0, "u": dopo("Trasmittanza termica"),
                    "rsi": rsi, "rse": rse, "pagina": pagina, "file": file})
    return out


def verifiche_edilclima(testo, pagina, file, stato):
    """Righe "codice  descrizione  valore  limite  Positiva" e coppie progetto / limite di H'T."""
    out = []
    def riga(voce, v, l, verso, barrato):
        out.append({"voce": voce, "sezione": stato.get("tabella", ""), "parte": stato.get("edificio", ""), "valore": v, "limite": l, "verso": verso, "casella": "limite", "barrato": barrato,
                    "torna": None if verso is None else (v <= l if verso == "max" else v >= l), "pagina": pagina, "file": file})
    for r in testo.splitlines():
        t = re.match(r"\s*(?:[a-z](?:\.\d+)?\)\s+)?(Caratteristiche .+|Trasmittanza termica dei .+|Fattore di .+|Efficienze medie .+|Coefficiente medio globale .+)$", r)
        if t:
            stato["tabella"], stato["ht"] = re.sub(r"\s+", " ", t[1].strip()), None
        m = re.match(rf"\s*(\S.*?)\s{{2,}}(\S.*?)\s{{2,}}({NUM})\s+({NUM})\s+(Positiva|Negativa)\s*$", r)
        if m:
            tab = stato.get("tabella", "")
            verso = "max" if re.search(SOTTO + "|Caratteristiche termiche", tab, re.I) else "min" if re.search(SOPRA, tab, re.I) else None
            riga(f"{m[1]} {m[2]}", numero(m[3]), numero(m[4]), verso, "SI" if m[5] == "Positiva" else "NO")
        p = re.search(rf"Valore di progetto H.T\s+({NUM})", r)
        l = re.search(rf"Valore limite .*H.T,L\s+({NUM})", r)
        if p:
            stato["ht"] = numero(p[1])
        elif l and stato.get("ht") is not None:
            stato["ht"] = (stato["ht"], numero(l[1]))
        elif isinstance(stato.get("ht"), tuple) and (m := re.search(r"Verifica.*\b(Positiva|Negativa)\s*$", r)):
            riga("H'T", *stato["ht"], "max", "SI" if m[1] == "Positiva" else "NO")
            stato["ht"] = None
    return out


def verifiche(testo, pagina, file, stato):
    out = []
    for r in testo.splitlines():
        t = re.match(r"^\s*(\d+(?:\.\d+)+)\s+([A-ZÀ-Ù].{4,})$", r)
        if t:
            stato["titolo"], stato["contesto"] = re.sub(r"\s+", " ", t[0].strip()), ""
        elif re.match(r"\s*(n\.|Descrizione|[a-z]\))\s", r) and "condensazione" not in r:
            stato["contesto"] = stato.get("contesto", "")[-200:] if "condensazione" in stato.get("contesto", "")[-200:] and not re.match(r"\s*[a-z]\)", r) else ""
        if re.search(r"INTERVENTI DI RI|RELAZIONE TECNICA DI PROGETTO|NUOVA COSTRUZIONE ED", r):
            stato["parte"] = re.sub(r"\s+", " ", r.strip())[:90]
        m = VERIFICA.match(r)
        if not m:
            if r.strip():
                stato["contesto"] = (stato.get("contesto", "") + " " + r.strip())[-600:]
            continue
        v, l = numero(m[2]), numero(m[3])
        segno = [bool(x.strip(" _")) for x in m.group(4, 5, 6)]
        # Prima la voce, poi il titolo del paragrafo, infine l'intestazione della tabella.
        verso = None
        for dove in (m[1], stato.get("titolo", ""), stato.get("contesto", "")):
            sotto, sopra = re.search(SOTTO, dove, re.I), re.search(SOPRA, dove, re.I)
            if bool(sotto) != bool(sopra):
                verso = "max" if sotto else "min"
                break
        # In alcune tabelle la casella riguarda la condensa, non il confronto tra i due numeri.
        condensa = "condensazione" in stato.get("contesto", "")
        esito = "NA" if segno[0] else "SI" if segno[1] else "NO" if segno[2] else "non barrato"
        torna = None if v is None or l is None or verso is None else (v <= l if verso == "max" else v >= l)
        out.append({"voce": re.sub(r"\s+", " ", re.sub(r"\[[^\]]*\]", "", m[1])).strip() or "voce senza nome", "sezione": stato.get("titolo", ""), "parte": stato.get("parte", ""), "valore": v, "limite": l,
                    "verso": verso, "casella": "condensa" if condensa else "limite", "barrato": esito, "torna": torna, "pagina": pagina, "file": file})
    return out


def leggi(pdf):
    nome, st, vf, stato = os.path.basename(pdf), [], [], {}
    for n, t in enumerate(pagine(pdf), 1):
        # Un solo PDF può contenere più relazioni: ognuna comincia con "EDIFICIO : nome".
        m = re.search(r"(?m)^\s*EDIFICIO\s*:\s*(\S.*?)\s*$", t)
        if m:
            stato["edificio"] = m[1]
        nuove = strutture(t, n, nome) + strutture_edilclima(t, n, nome)
        for s in nuove:
            s["edificio"] = stato.get("edificio")
        st += nuove
        for v in verifiche(t, n, nome, stato) + verifiche_edilclima(t, n, nome, stato):
            v["edificio"] = stato.get("edificio")
            vf.append(v)
    return st, vf


def pacchetto(s):
    """Struttura della relazione -> pacchetto per controlla_dxf.py. I layer vanno aggiunti a mano."""
    fonte = f"{s['file']}, pag. {s['pagina']}, {s['nome']}"
    testo = s["nome"].lower()
    tipo = "copertura" if re.search(r"copert|tetto|falda|^c\d", testo) else "pavimento" if re.search(r"solaio|pavim", testo) else "parete"
    return {"codice": s["codice"], "descrizione": s["nome"], "tipo": tipo, "portante": None, "spessore_totale_mm": s["spessore_totale_mm"], "fonte": fonte,
            "verso_riscaldato": s.get("rse") == 0.13 and s.get("rsi") == 0.13, "strati": [{"lambda": None, **x, "layer": None, "fonte": fonte} for x in s["strati"]]}


def coerenza(s):
    """Elenco di (livello, testo) sulla coerenza interna di una stratigrafia."""
    e, n = [], s["nome"]
    if any(x["spessore_mm"] is None or x["resistenza"] is None for x in s["strati"]) or not s["strati"]:
        return [("NON VERIFICATO", f"{n}: strati non letti per intero, controllare la tabella nel PDF")]
    tot = sum(x["spessore_mm"] for x in s["strati"])
    tol = 0.5 * len(s["strati"])  # ogni strato è scritto al millimetro
    e.append(("OK" if abs(tot - s["spessore_totale_mm"]) <= tol else "ERRORE", f"{n}: somma strati {tot / 10:.1f} cm, totale scritto {s['spessore_totale_mm'] / 10:.1f} cm"))
    if s["u"] and s["rsi"] is not None and s["rse"] is not None:
        u = 1 / (sum(x["resistenza"] for x in s["strati"]) + s["rsi"] + s["rse"])
        e.append(("OK" if abs(u - s["u"]) <= max(0.003, 0.01 * s["u"]) else "ERRORE", f"{n}: U ricalcolata {u:.3f}, scritta {s['u']:.3f} W/m2K"))
    return e


def esito(v):
    """(livello, testo) per una riga di verifica, None se non applicabile."""
    if v["barrato"] == "NA":
        return None
    condensa = v.get("casella") == "condensa"
    f = lambda x: "non indicato" if x is None else f"{x:g}".replace(".", ",")
    t = f"{v['voce']}: progetto {f(v['valore'])}, limite {f(v['limite'])}"
    if condensa:
        if v["barrato"] != "SI":
            return "AVVISO", t + ". Controllo della condensa non superato o non barrato"
        return ("OK", t + "; condensa barrata SI") if v["torna"] else ("AVVISO", t + ". Oltre il valore di riferimento; condensa barrata SI")
    if v["torna"] is False and v["barrato"] == "SI":
        return "ERRORE", t + ". È barrato SI, ma i numeri non lo confermano"
    if v["barrato"] == "NO":
        return "AVVISO", t + ". Nella relazione è barrato NO: leggere la motivazione"
    if v["barrato"] == "non barrato":
        return "AVVISO", t + ". Nessuna casella barrata"
    return ("OK", t) if v["torna"] else ("NON VERIFICATO", t + ". Barrato SI; confronto non fatto, non è chiaro se il limite sia massimo o minimo")


def main():
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("pdf", nargs="+")
    a.add_argument("--json", metavar="FILE", help="salva strutture, verifiche e pacchetti pronti per le regole")
    a.add_argument("--edificio", metavar="TESTO", help="tiene solo le relazioni di un edificio, se il PDF ne contiene più di una")
    o = a.parse_args()
    st, vf = [], []
    for f in o.pdf:
        s, v = leggi(f)
        edifici = list(dict.fromkeys(x["edificio"] for x in s + v if x["edificio"]))
        if o.edificio:
            s, v = ([x for x in e if o.edificio.lower() in (x["edificio"] or "").lower()] for e in (s, v))
        st, vf = st + s, vf + v
        print(f"{os.path.basename(f)}: {len(s)} stratigrafie, {len(v)} righe di verifica")
        if len(edifici) > 1 and not o.edificio:
            print(f"  ATTENZIONE: più edifici nello stesso PDF ({'; '.join(edifici)}). Sceglierne uno con --edificio: gli stessi codici possono indicare pareti diverse")
        if not s and not o.edificio:
            print("  NON VERIFICATO: nessuna stratigrafia riconosciuta. Il formato della relazione non è tra quelli noti: leggerla a mano, non significa che manchi")
    print("\nSTRATIGRAFIE")
    for s in st:
        print(f"  {s['nome']}  (pag. {s['pagina']}, U {s['u']}, totale {s['spessore_totale_mm'] / 10:.1f} cm)")
        for x in s["strati"]:
            print(f"     {'?' if x['spessore_mm'] is None else format(x['spessore_mm'] / 10, '.1f'):>5} cm  {x['nome']}")
        for liv, t in coerenza(s):
            if liv != "OK":
                print(f"     {liv}: {t}")
    print("\nVERIFICHE (escluse le non applicabili)")
    for v in vf:
        e = esito(v)
        if e:
            print(f"  {e[0]:15}{e[1]}  [pag. {v['pagina']}, {v['sezione'][:60]}]")
    print(f"  Righe non applicabili: {sum(v['barrato'] == 'NA' for v in vf)}")
    if o.json:
        with open(o.json, "w") as f:
            json.dump({"strutture": st, "verifiche": vf, "pacchetti": [pacchetto(s) for s in st]}, f, ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
