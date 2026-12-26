"""Prove su disegni inventati con risultato noto: python -m unittest discover tests"""
import json, math, os, shutil, subprocess, sys, tempfile, unittest
import cv2
import ezdxf
import numpy as np

QUI = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(QUI, "..", "edilcad", "scripts")
NORME = os.path.join(QUI, "..", "edilcad", "assets", "norme")
sys.path[:0] = [QUI, SCRIPT]
import casa_prova
import controlla_dxf


def lancia(nome, *arg):
    return subprocess.run([sys.executable, os.path.join(SCRIPT, nome), *arg], capture_output=True, text=True, encoding="utf-8",
                          env={**os.environ, "PYTHONIOENCODING": "utf-8"})


class Prove(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.f = lambda self, n: os.path.join(cls.tmp.name, n)
        casa_prova.casa(os.path.join(cls.tmp.name, "ok"), False)
        casa_prova.casa(os.path.join(cls.tmp.name, "ko"), True)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_casa_corretta_senza_errori(self):
        o = lancia("controlla_dxf.py", self.f("ok.dxf"), self.f("ok.json")).stdout
        self.assertIn(" 0 ERRORE, 0 AVVISO", o)

    def test_errori_noti_tutti_trovati(self):
        o = lancia("controlla_dxf.py", self.f("ko.dxf"), self.f("ko.json")).stdout
        for atteso in ("muro portante disegnato 180 mm, minimo 200", "misurati 60.0 mm, previsti 100", "misurati 80.0 mm, previsti 100",
                       "linea 0.18 mm, prevista 0.35", "quota scritta '3,60'", "Soggiorno: superficie finestrata", "Camera 2: 13.77 m2",
                       "Bagno: altezza dichiarata 2.30", "Camera 3: 7.70 m2", "luce netta 780 mm", "luce netta 700 mm"):
            self.assertIn(atteso, o)

    def test_confronto_segnala_muro_portante_tolto(self):
        d = ezdxf.readfile(self.f("ok.dxf"))
        muri = d.modelspace().query('LWPOLYLINE[layer=="A-MURO-PORT-M2"]')
        d.modelspace().delete_entity(muri[-1])
        d.saveas(self.f("tolto.dxf"))
        o = lancia("controlla_dxf.py", self.f("tolto.dxf"), self.f("ok.json"), "--confronta", self.f("ok.dxf")).stdout
        self.assertIn("FERMARSI: elemento portante rimosso", o)
        o = lancia("controlla_dxf.py", self.f("ok.dxf"), self.f("ok.json"), "--confronta", self.f("ok.dxf")).stdout
        self.assertIn("nessuna rimozione rilevata", o)

    def test_muro_nuovo_dentro_un_locale(self):
        d = ezdxf.readfile(self.f("ok.dxf"))
        d.modelspace().add_lwpolyline([(2500, 300), (2600, 300), (2600, 2300), (2500, 2300)], close=True, dxfattribs={"layer": "A-MURO-TRAM-T1"})
        d.saveas(self.f("nuovo.dxf"))
        o = lancia("controlla_dxf.py", self.f("nuovo.dxf"), self.f("ok.json")).stdout
        self.assertIn("Soggiorno: un muro occupa", o)

    def test_sagoma_unica_con_angoli_non_da_falsi_allarmi(self):
        def disegno(nome, punti):
            d = ezdxf.new(units=4)
            d.layers.add("MURO-PORTANTE")
            d.modelspace().add_lwpolyline(punti, close=True, dxfattribs={"layer": "MURO-PORTANTE"})
            d.saveas(self.f(nome))
        elle = [(0, 0), (4000, 0), (4000, 3000), (3750, 3000), (3750, 250), (0, 250)]
        disegno("p.dxf", elle)
        # Stesso muro con una spalletta in piu': niente e' stato tolto.
        disegno("d.dxf", [(0, 0), (4000, 0), (4000, 3000), (3750, 3000), (3750, 450), (3270, 450), (3270, 250), (0, 250)])
        disegno("t.dxf", [(0, 0), (4000, 0), (4000, 1500), (3750, 1500), (3750, 250), (0, 250)])
        with open(self.f("r.json"), "w") as f:
            json.dump({"layer_portanti": ["MURO-PORTANTE"], "pacchetti": []}, f)
        self.assertNotIn("FERMARSI", lancia("controlla_dxf.py", self.f("d.dxf"), self.f("r.json"), "--confronta", self.f("p.dxf")).stdout)
        self.assertIn("FERMARSI", lancia("controlla_dxf.py", self.f("t.dxf"), self.f("r.json"), "--confronta", self.f("p.dxf")).stdout)

    def test_foglio_diverso_dalla_casa(self):
        mis = [{"nome": "a", "da": [0, 0], "a": [300, 0], "mm": 5080}, {"nome": "b", "da": [0, 0], "a": [0, 300], "mm": 5080},
               {"nome": "c", "da": [0, 10], "a": [250, 10], "mm": 4233}, {"nome": "d", "da": [10, 0], "a": [10, 240], "mm": 4400}]
        p = {"altezza_px": 400, "dpi": 300, "scala": 200, "misure": mis, "muri": [{"da": [0, 0], "a": [300, 0], "spessore_mm": 100}]}
        def prova():
            with open(self.f("piano.json"), "w") as f:
                json.dump(p, f)
            return lancia("planimetria.py", "disegna", self.f("piano.json"), self.f("piano.dxf"))
        self.assertIn("Se è giusta, il foglio non corrisponde", prova().stdout)
        mis[3]["esclusa"] = "ricontrollata sul posto"
        o = prova()
        self.assertEqual(o.returncode, 0, o.stdout + o.stderr)
        self.assertIn("il foglio NON corrisponde alla casa", o.stdout)

    # Casi nati da un archivio di studio reale, rifatti con geometrie inventate.
    def pianta_cm(self, nome, spostamenti, senza=()):
        """Piante in centimetri in un file che dichiara millimetri, muri a linee sciolte."""
        d = ezdxf.new(units=4)
        m = d.modelspace()
        d.layers.add("muri")
        def muro(x0, y0, x1, y1, dx):
            for a, b in (((x0, y0), (x1, y0)), ((x1, y0), (x1, y1)), ((x1, y1), (x0, y1)), ((x0, y1), (x0, y0))):
                m.add_line((a[0] + dx, a[1]), (b[0] + dx, b[1]), dxfattribs={"layer": "muri"})
        for n, dx in enumerate(spostamenti):
            muro(0, 0, 900, 30, dx); muro(0, 570, 900, 600, dx); muro(0, 30, 30, 570, dx); muro(870, 30, 900, 570, dx)
            if n not in senza:
                muro(400, 200, 430, 570, dx)
        d.saveas(self.f(nome))
        return self.f(nome)

    def regole(self, nome, **altro):
        with open(self.f(nome), "w") as f:
            json.dump({"pacchetti": [], **altro}, f)
        return self.f(nome)

    def test_unita_dichiarata_sbagliata(self):
        f = self.pianta_cm("cm.dxf", [0])
        o = lancia("controlla_dxf.py", "--inventario", f).stdout
        self.assertIn("sembra disegnato in cm", o)
        self.assertIn("300 mm", o)
        o = lancia("controlla_dxf.py", f, self.regole("v.json"))
        self.assertNotEqual(o.returncode, 0)
        self.assertIn("--unita cm", o.stderr)
        self.assertNotIn("sembra disegnato", lancia("controlla_dxf.py", "--inventario", self.f("ok.dxf")).stdout)

    def test_prima_e_dopo_nello_stesso_file(self):
        f, r = self.pianta_cm("due.dxf", [0, 5000], senza=(1,)), self.regole("v.json")
        zone = ["--unita", "cm", "--confronta", f, "--zona", "4900", "-50", "6000", "700", "--zona-prima", "-50", "-50", "1000", "700"]
        o = lancia("controlla_dxf.py", f, r, *zone).stdout
        self.assertIn("spostamento 5000.0, 0.0", o)
        self.assertEqual(o.count("FERMARSI"), 1, o)
        f = self.pianta_cm("due.dxf", [0, 5000])
        self.assertNotIn("FERMARSI", lancia("controlla_dxf.py", f, r, *zone).stdout)

    def test_pareti_sottili_raggruppate_e_dichiarate(self):
        def disegno(nome, sottili, grosso):
            d = ezdxf.new(units=4)
            d.layers.add("muri")
            rett = [(0, 0, 6000, 300)] + ([(x, 300, x + 100, 3000) for x in (1000, 2000, 3000)] if sottili else []) + ([(5000, 300, 5300, 3000)] if grosso else [])
            for x0, y0, x1, y1 in rett:
                d.modelspace().add_lwpolyline([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], close=True, dxfattribs={"layer": "muri"})
            d.saveas(self.f(nome))
        disegno("a.dxf", True, True)
        disegno("b.dxf", False, False)
        o = lancia("controlla_dxf.py", self.f("b.dxf"), self.regole("s.json"), "--confronta", self.f("a.dxf")).stdout
        self.assertEqual(o.count("pareti sottili"), 1, o)
        self.assertIn("3 tratti", o)
        r = self.regole("s.json", pareti_non_portanti={"fonte": "asseverazione di prova"})
        o = lancia("controlla_dxf.py", self.f("b.dxf"), r, "--confronta", self.f("a.dxf")).stdout
        self.assertIn("asseverazione di prova", o)
        self.assertIn("FERMARSI: muro da almeno 150 mm", o)

    def test_finestra_esistente_non_e_un_muro_tolto(self):
        def disegno(nome, linee):
            d = ezdxf.new(units=4)
            for lay, a, b in linee:
                if lay not in d.layers:
                    d.layers.add(lay)
                d.modelspace().add_line(a, b, dxfattribs={"layer": lay})
            d.saveas(self.f(nome))
        muro = [("muri", (0, 0), (5000, 0)), ("muri", (0, 260), (2000, 260)), ("muri", (3000, 260), (5000, 260)), ("muri", (2000, 260), (3000, 260))]
        vano = [("muri", (0, 0), (2000, 0)), ("muri", (3000, 0), (5000, 0)), *muro[1:3], ("muri", (2000, 0), (2000, 260)), ("muri", (3000, 0), (3000, 260))]
        infisso = [("serramenti", (2000, 100), (3000, 100)), ("serramenti", (2000, 160), (3000, 160))]
        disegno("dopo.dxf", vano + infisso)
        disegno("finestra.dxf", muro + infisso)
        disegno("pieno.dxf", muro)
        r = self.regole("f.json")
        self.assertNotIn("FERMARSI", lancia("controlla_dxf.py", self.f("dopo.dxf"), r, "--confronta", self.f("finestra.dxf")).stdout)
        self.assertIn("FERMARSI", lancia("controlla_dxf.py", self.f("dopo.dxf"), r, "--confronta", self.f("pieno.dxf")).stdout)

    def test_limite_u_da_documento(self):
        strato = lambda sp: [{"nome": "Sughero", "spessore_mm": sp, "lambda": 0.052, "fonte": "x"}, {"nome": "Forato", "spessore_mm": 120, "resistenza": 0.31, "fonte": "x"}]
        for sp, esito in ((60, "OK "), (20, "ERRORE ")):
            r = self.regole("u.json", pacchetti=[{"codice": "S1", "tipo": "parete", "portante": False, "u_max": {"valore": 0.8, "fonte": "tabella di prova"}, "strati": strato(sp)}])
            riga = next(l for l in lancia("controlla_dxf.py", "--solo-regole", r).stdout.splitlines() if "U stimata" in l)
            self.assertTrue(riga.startswith(esito), riga)

    def test_tavola_domande_e_frasi_semplici(self):
        r = self.regole("d.json", titolo="Prova", domande=[{"titolo": "Muro", "testo": "Va bene?", "punti": [[1000, 1000]], "tratti": [[0, 0, 1000, 0]]}])
        o = lancia("controlla_dxf.py", self.f("ok.dxf"), r, "--domande", self.f("t.pdf"))
        self.assertIn("Totale", o.stdout, o.stderr)
        self.assertTrue(os.path.getsize(self.f("t.pdf")) > 1000)
        f = controlla_dxf.semplice("M9 'Lana' (ISOL#43): misurati 30.0 mm, previsti 100 mm, su 6 lati (circa 2.5 m), per esempio vicino a (1.000, 2.000)",
                                   {"pacchetti": [{"codice": "M9", "descrizione": "Parete esterna"}]})
        self.assertEqual(f, "Parete esterna, Lana: disegnato 3 cm, previsti 10 cm, per circa 2,5 m.")
        self.assertEqual([controlla_dxf.lettera(n) for n in (1, 26, 27)], ["A", "Z", "AA"])

    def test_pilastro_quadrato_a_linee_sciolte(self):
        def disegno(nome, pilastro):
            d = ezdxf.new(units=4)
            d.layers.add("muri")
            v = [(0, 0), (6000, 0), (6000, 300), (0, 300)]
            q = [(2000, 2000), (2360, 2000), (2360, 2360), (2000, 2360)]
            for f in [v] + ([q] if pilastro else []):
                for a, b in zip(f, f[1:] + f[:1]):
                    d.modelspace().add_line(a, b, dxfattribs={"layer": "muri"})
            d.saveas(self.f(nome))
        disegno("a.dxf", True)
        disegno("b.dxf", False)
        o = lancia("controlla_dxf.py", self.f("b.dxf"), self.regole("v.json"), "--confronta", self.f("a.dxf")).stdout
        self.assertIn("FERMARSI: muro da almeno 150 mm rimosso, potrebbe essere portante: circa 0.36 x 0.36 m", o)

    def test_indizi_tra_piani(self):
        def piano(nome, dx, muri):
            d = ezdxf.new(units=4)
            d.layers.add("muri")
            for x0, y0, x1, y1 in muri:
                d.modelspace().add_lwpolyline([(x0 + dx, y0), (x1 + dx, y0), (x1 + dx, y1), (x0 + dx, y1)], close=True, dxfattribs={"layer": "muri"})
            d.saveas(self.f(nome))
        fuori = [(0, 0, 9000, 300), (0, 300, 300, 6000), (0, 6000, 9000, 6300), (4000, 3000, 4400, 3400)]
        piano("p1.dxf", 0, fuori + [(6500, 300, 6600, 5000)])
        piano("p2.dxf", 50000, fuori)
        with open(self.f("piani.json"), "w") as f:
            json.dump({"struttura": "cemento armato", "piani": [{"nome": "1", "file": "p1.dxf"}, {"nome": "2", "file": "p2.dxf"}]}, f)
        r = lancia("indizi_portanti.py", self.f("piani.json"), "--pdf", self.f("i.pdf"))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertRegex(r.stdout, r"FORTI +pilastro 400 x 400")
        self.assertRegex(r.stdout, r"DEBOLI +muro 100 x")
        self.assertIn("spostamento -50000.0", r.stdout)
        self.assertNotIn("non portante:", r.stdout)

    def test_legge10(self):
        import legge10
        testa = "M01 vs esterno\nN     Descrizione            Spessore    x     C     d    R\n      dall'interno verso l'esterno    [cm]\n"
        t = testa + ("1     EPS con grafite              10,0     0,031            30     3,226\n"
                     "2     Blocco forato di laterizio\n                                   25,0             1,299   748    0,770\n      spessore 250\n"
                     "Spessore totale                    35,0\n   Resistenza superficiale interna   0,130\n   Resistenza superficiale esterna   0,040\n"
                     "Trasmittanza termica [W/m²K]     0,240 Resistenza\n")
        s = legge10.strutture(t, 1, "x.pdf")[0]
        self.assertEqual([(x["nome"], x["spessore_mm"]) for x in s["strati"]], [("EPS con grafite", 100), ("Blocco forato di laterizio spessore 250", 250)])
        self.assertEqual([l for l, _ in legge10.coerenza(s)], ["OK", "OK"])
        s["u"] = 0.20
        self.assertIn("ERRORE", [l for l, _ in legge10.coerenza(s)])
        v = legge10.verifiche("4.1   COEFFICIENTE GLOBALE DI SCAMBIO TERMICO\n  H'T      0,25     0,50    [_]NA* [X]SI [_]NO\n  H'T      0,65     0,50    [_]NA* [X]SI [_]NO\n"
                              "7.2   Rendimento dei generatori\n  Caldaia   106,10    92,76   [_]NA* [X]SI [_]NO\n", 1, "x.pdf", {})
        self.assertEqual([legge10.esito(x)[0] for x in v], ["OK", "ERRORE", "OK"])

    def test_legge10_altri_programmi(self):
        import legge10 as L
        termus = """
                          Scheda: MR9
Codice Struttura:         X-1
Descrizione Struttura:    Parete inventata

 N.   DESCRIZIONE STRATO              s     lambda     C       M.S.    P<50*10    C.S.    R
      (dall'interno all'esterno)    [mm]   [W/mK]  [W/m²K]  [kg/m²]  [kg/msPa]  [J/kgK]  [m²K/W]
 1    Adduttanza Interna               0             7.700                          0     0.130
 2    Mattone inventato              250   0.500     2.000   200.00    20.000     1000    0.500
      da prova.
 3    Pannello mv.30                 100   0.040     0.400     3.00     1.000     1400    2.500
 4    Adduttanza Esterna               0            25.000                          0     0.040
      RESISTENZA = 3.170 m²K/W                          TRASMITTANZA = 0.315 W/m²K
      SPESSORE = 350 mm      MASSA SUPERFICIALE = 203 kg/m²
Verifica formazione muffe     NON VERIFICATA     Fattore
"""
        t = L.punto_decimale(termus)
        s = L.strutture_termus(t, 1, "x.pdf")[0]
        self.assertEqual((s["codice"], [x["spessore_mm"] for x in s["strati"]], s["strati"][0]["nome"], s["strati"][1]["nome"]), ("MR9", [250, 100], "Mattone inventato da prova.", "Pannello mv.30"))
        self.assertEqual([l for l, _ in L.coerenza(s)], ["OK", "OK"])
        self.assertEqual([L.esito(v)[0] for v in L.verifiche_termus(t, 1, "x.pdf", {})], ["AVVISO"])
        mc4 = """
 Descrizione               Parete inventata
 Trasmittanza termica teorica                     0.315 [W/m²K]
 Spessore                                         35.00 [cm]
Stratigrafia
                   MATERIALE         [cm]   [W/mK]  [W/m²K]  [m²K/W]  [kg/m³]  [kJ/kgK]  [-]
Resistenza superficiale interna                              0.130
Mattone inventato 1.1.19 80         25.00            2.000   0.500     775      0.92     9
Pannello                            10.00    0.040           2.500      30      1.40   120
Resistenza superficiale esterna                              0.040
"""
        s = L.strutture_mc4(L.punto_decimale(mc4), 7, "x.pdf")[0]
        self.assertEqual((s["codice"], [x["spessore_mm"] for x in s["strati"]], [l for l, _ in L.coerenza(s)]), ("P7", [250, 100], ["OK", "OK"]))
        blu = """
 Cod.              Tipologia          Confinante con ...      Descrizione
 PAR-00001                                                    Parete inventata
                   Parete Esterna     NORD
 2                                                            (35 cm)
                     Proprietà dei materiali
  N.   (dall'interno verso l'esterno)    [m]     [W/mK]   [kg/m3]   [J/KgK]    [-]    [m2K/W]
 1     Mattone inventato cm 25          0,250     0,500   800,000   840,000   9,000    0,500
 2     Pannello                         0,100     0,040    30,000  1450,000  50,000    2,500
                 Spessore totale [m]:   0,350
   Resistenza superficiale interna (Ri):    0,130 [m2K/W]
   Resistenza superficiale esterna (Re):    0,040 [m2K/W]
   Trasmittanza termica totale (U):         0,315 [W/m2K]
   Valore limite trasmittanza (Ulim):       0,3000 [W/m K]
"""
        s = L.strutture_blumatica(blu, 1, "x.pdf")
        self.assertEqual((s[0]["codice"], [x["spessore_mm"] for x in s[0]["strati"]], [l for l, _ in L.coerenza(s[0])]), ("PAR-000012", [250, 100], ["OK", "OK"]))
        self.assertIn("Supera", L.esito(L.verifiche_blumatica(s)[0])[1])
        self.assertEqual(L.punto_decimale("4.1 TITOLO  0.25  0.50"), "4.1 TITOLO  0,25  0,50")

    def test_legge10_edilclima(self):
        import legge10
        t = ("Descrizione della struttura: Parete nuova                         Codice: M6\n Trasmittanza termica            0,186    W/m2K\n Spessore                          280    mm\nStratigrafia:\n"
             " N.     Descrizione strato             s        Cond.       R       M.V.\n  -     Resistenza superficiale interna    -           -   0,130          -\n"
             "  1     Intonaco                       10,00     0,8000      0,013    1600\n        Polistirene estruso (60 mm < sp\n  2                                   120,00     0,0250      4,800      20\n        < 120 mm)\n"
             "  3     Blocco forato                 150,00     0,4000      0,375     760\n  -     Resistenza superficiale esterna    -           -   0,071          -\nLegenda simboli\n")
        s = legge10.strutture_edilclima(t, 1, "x.pdf")[0]
        self.assertEqual([(x["nome"], x["spessore_mm"]) for x in s["strati"]], [("Intonaco", 10), ("Polistirene estruso (60 mm < sp < 120 mm)", 120), ("Blocco forato", 150)])
        self.assertEqual([l for l, _ in legge10.coerenza(s)], ["OK", "OK"])
        v = legge10.verifiche_edilclima(" Caratteristiche termiche dei componenti opachi\n   M6     Parete nuova      0,300     0,280     Positiva\n b.1)  Efficienze medie stagionali\n   Zona    Riscaldamento    85,4    83,0    Positiva\n", 1, "x.pdf", {})
        self.assertEqual([legge10.esito(x)[0] for x in v], ["ERRORE", "OK"])

    def test_esempio_pubblico_controllo_e_quantita(self):
        d = os.path.join(os.path.dirname(__file__), "..", "esempi", "deposito-bricherasio")
        f = lambda n: os.path.join(d, n)
        o = lancia("controlla_dxf.py", f("progetto.dxf"), f("regole.json"), "--confronta", f("stato-di-fatto.dxf"), "--legge10", f("legge10.json")).stdout
        self.assertIn("FERMARSI", o)
        self.assertIn("misurati 140.0 mm, previsti 120", o)
        self.assertRegex(o, r"AVVISO +Servizio pubblico: spazio di fianco al WC, dal suo asse 93 cm, minimo 100 cm")
        self.assertIn("Totale: 31 OK, 2 ERRORE, 4 AVVISO, 12 NON VERIFICATO", o)
        q = lancia("quantita.py", f("progetto.dxf"), f("regole.json"), "--prima", f("stato-di-fatto.dxf")).stdout
        # Isolante disegnato 14 cm invece di 12: i metri quadri sono quelli della parete, 13,17.
        self.assertRegex(q, r"EPS con grafite +140 +4,70 +13,17")
        self.assertIn("1.36 m3", q)
        lancia("controlla_dxf.py", f("progetto.dxf"), f("regole.json"), "--confronta", f("stato-di-fatto.dxf"), "--pdf", self.f("mis.pdf"))
        if shutil.which("pdftotext"):
            t = subprocess.run(["pdftotext", "-layout", self.f("mis.pdf"), "-"], capture_output=True, text=True).stdout
            for atteso in ("Misure e quantità", "Totale delle stanze indicate", "36,24", "Confronto con il computo del progetto", "14%"):
                self.assertIn(atteso, t)
            self.assertNotIn("Non calcolate:", t)

    def test_quantita_riempimenti_falde_e_orizzontali(self):
        # Stanza 5 x 4 m, isolante da 10 cm solo a riempimento su due lati, falda da 3,00 a 2,00 m lungo i 4 m.
        d = ezdxf.new(units=4)
        for n in ("ISO", "LOC"):
            d.layers.add(n)
        m = d.modelspace()
        for x0, y0, x1, y1 in ((0, -100, 5000, 0), (-100, 0, 0, 4000)):
            h = m.add_hatch(color=43, dxfattribs={"layer": "ISO"})
            h.paths.add_polyline_path([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], is_closed=True)
        m.add_lwpolyline([(0, 0), (5000, 0), (5000, 4000), (0, 4000)], close=True, dxfattribs={"layer": "LOC"})
        m.add_text("Studio", height=200, dxfattribs={"layer": "LOC"}).set_placement((2000, 2000))
        d.saveas(self.f("fal.dxf"))
        strato = lambda n, sp, lay=None: {"nome": n, "spessore_mm": sp, "layer": lay, "fonte": "x"}
        falda = {"alta": {"punto": [2500, 4000], "h_mm": 3000}, "bassa": {"punto": [2500, 0], "h_mm": 2000}}
        r = self.regole("fal.json", locali={"layer": "LOC", "elenco": [{"nome": "Studio", "tipo": "ripostiglio", "sottotetto": True, "piani_falda": [falda]}]}, pacchetti=[
            {"codice": "P", "tipo": "parete", "strati": [strato("EPS", 100, "ISO#43")]},
            {"codice": "V", "tipo": "pavimento", "stanze": "tutte", "strati": [strato("Massetto", 50)]},
            {"codice": "T", "tipo": "copertura", "stanze": ["Studio"], "strati": [strato("Lana", 200), strato("Aria", 40)]}])
        o = lancia("quantita.py", self.f("fal.dxf"), r).stdout
        # Lato basso 5 x 2,00 = 10; lato inclinato 4 x 2,50 = 10. Tetto 20 x radice(1 + 1/16) = 20,62.
        self.assertRegex(o, r"EPS +100 +9,00 +19,94 +1,99")
        self.assertRegex(o, r"Massetto +50 +20,00 +1,00")
        self.assertRegex(o, r"Lana +200 +20,62 +4,12")
        self.assertNotIn("Aria", o)
        # Volume con l'altezza vera, non con quella di legge: falda da 3,00 a 1,00 m, media 2,00 anche se sopra 1,80 e' 2,40.
        import quantita as Q
        from shapely.geometry import box
        bassa = {"piani_falda": [{"alta": falda["alta"], "bassa": {"punto": [2500, 0], "h_mm": 1000}}]}
        self.assertAlmostEqual(Q.altezza_vera(bassa, box(0, 0, 5000, 4000), 1), 2000, delta=5)

    def test_errori_nascosti(self):
        """Un giro ridotto di errori_nascosti.py: un errore per tipo, piu' le piante corrette."""
        import contextlib, io
        import errori_nascosti
        with contextlib.redirect_stdout(io.StringIO()):
            ris = errori_nascosti.main(2, 5)
        self.assertEqual([r for r in ris if r[2] not in ("TROVATO", "PULITO")], [])

    def test_unione_non_perde_pezzi(self):
        # Pianta ruotata di 23 gradi: con l'unione semplice spariva un tratto di muro da 550 x 300 mm.
        import random, errori_nascosti as T, quantita as Q
        P = T.pianta(random.Random("nessun_errore_con_confronto-9091.9")); P["stile"] = "ruotata di 23"
        T.scrivi(P, T.regole_di(P), self.f("rot.dxf"))
        d = ezdxf.readfile(self.f("rot.dxf"))
        self.assertAlmostEqual(Q.materiale(d, 1, "A-MURO-PORT-M1").area / sum(p.area for p in Q.contorni(d, 1, "A-MURO-PORT-M1")[0]), 1, places=3)

    def test_dwg_finto_rifiutato_e_copertura(self):
        with open(self.f("finto.dwg"), "wb") as f:
            f.write(b"non sono un dwg")
        o = lancia("controlla_dxf.py", self.f("finto.dwg"), self.regole("v.json"))
        self.assertNotEqual(o.returncode, 0)
        self.assertIn("non è un DWG", o.stderr)
        o = lancia("controlla_dxf.py", self.f("ok.dxf"), self.f("ok.json")).stdout
        self.assertRegex(o, r"Controllato +Superfici e altezze")
        self.assertRegex(o, r"Non controllato +Demolizioni")
        self.assertRegex(o, r"Fuori portata +Acustica")

    def test_risvolto_alla_finestra_non_e_un_errore(self):
        def disegno(nome, infisso):
            d = ezdxf.new(units=4)
            for n in ("isolanti", "serramenti"):
                d.layers.add(n)
            m = d.modelspace()
            # 10 cm sul muro, 3 cm per 12 cm nel vano, poi il telaio.
            for x0, y0, x1, y1 in ((0, 0, 2970, 100), (2970, 0, 3000, 100), (2970, 100, 3000, 220)):
                m.add_lwpolyline([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], close=True, dxfattribs={"layer": "isolanti"})
            if infisso:
                m.add_line((3000, 225), (3800, 225), dxfattribs={"layer": "serramenti"})
            d.saveas(self.f(nome))
        disegno("si.dxf", True)
        disegno("no.dxf", False)
        r = self.regole("ri.json", pacchetti=[{"codice": "P", "tipo": "parete", "portante": False, "strati": [{"nome": "EPS", "spessore_mm": 100, "layer": "isolanti", "fonte": "x"}]}])
        o = lancia("controlla_dxf.py", self.f("si.dxf"), r).stdout
        self.assertIn("risvolti accanto agli infissi, 30 mm", o)
        self.assertNotIn("ERRORE  ", o)
        self.assertIn("misurati 30.0 mm, previsti 100", lancia("controlla_dxf.py", self.f("no.dxf"), r).stdout)

    def test_isolanti_come_riempimento_divisi_per_colore(self):
        d = ezdxf.new(units=4)
        d.layers.add("isolanti")
        for y, sp, col in ((0, 100, 43), (1000, 40, 11), (2000, 50, 11)):
            h = d.modelspace().add_hatch(color=col, dxfattribs={"layer": "isolanti"})
            h.paths.add_polyline_path([(0, y), (3000, y), (3000, y + sp), (0, y + sp)], is_closed=True)
        d.saveas(self.f("iso.dxf"))
        strato = lambda c, sp, lay: {"codice": c, "tipo": "parete", "portante": False, "strati": [{"nome": c, "spessore_mm": sp, "layer": lay, "fonte": "prova"}]}
        o = lancia("controlla_dxf.py", self.f("iso.dxf"), self.regole("iso.json", pacchetti=[strato("EPS", 100, "isolanti#43"), strato("SUGHERO", 40, "isolanti#11")])).stdout
        self.assertIn("(isolanti#43): 100 mm su 2 lati", o)
        # Più isolante del previsto e' un avviso, meno isolante un errore.
        riga = lambda t: next(l for l in t.splitlines() if "): misurati" in l)
        self.assertTrue(riga(o).startswith("AVVISO") and "misurati 50.0 mm, previsti 40" in riga(o), o)
        o2 = lancia("controlla_dxf.py", self.f("iso.dxf"), self.regole("iso.json", pacchetti=[strato("SUGHERO", 50, "isolanti#11")])).stdout
        self.assertTrue(riga(o2).startswith("ERRORE") and "misurati 40.0 mm, previsti 50" in riga(o2), o2)
        self.assertNotIn("(isolanti#43): misurati", o)

    def test_altezza_media_sotto_due_falde(self):
        # Quadrato, da 2,91 a 1,80 m verso due lati: la media esatta e' 1,80 + 1,11/3 = 2,17 m, non 2,355.
        piano = lambda a, b: {"alta": {"punto": a, "h_mm": 2910}, "bassa": {"punto": b, "h_mm": 1800}}
        q = [(0, 0), (3000, 0), (3000, 3000), (0, 3000)]
        h, _ = controlla_dxf.altezza_media({"piani_falda": [piano([0, 0], [3000, 0]), piano([0, 0], [0, 3000])]}, q, 1)
        self.assertAlmostEqual(h, 2170, delta=5)
        h, _ = controlla_dxf.altezza_media({"piani_falda": [piano([0, 0], [3000, 0])]}, q, 1)
        self.assertAlmostEqual(h, 2355, delta=5)

    def test_quota_in_cm_arrotondata_e_contorno_chiuso_a_mano(self):
        d = ezdxf.new(units=5, setup=True)
        m = d.modelspace()
        for y, lung, testo in ((0, 402.4, "402"), (100, 191.1, "168,5")):
            m.add_linear_dim(base=(0, y + 20), p1=(0, y), p2=(lung, y), text=testo, dimstyle="EZDXF").render()
        d.layers.add("A-LOCALI")
        m.add_lwpolyline([(0, 300), (400, 300), (400, 700), (0, 700), (0, 300)], dxfattribs={"layer": "A-LOCALI"})
        d.saveas(self.f("q.dxf"))
        r = self.regole("q.json", locali={"layer": "A-LOCALI", "elenco": [{"nome": "Camera", "tipo": "camera doppia", "punto": [200, 500], "altezza_mm": 2700}]})
        o = lancia("controlla_dxf.py", self.f("q.dxf"), r).stdout
        self.assertNotIn("'402'", o)
        self.assertIn("quota scritta '168,5', misura reale 1911.0", o)
        self.assertIn("Camera: 16.00 m2", o)

    def test_originale_mai_sovrascritto(self):
        o = lancia("controlla_dxf.py", self.f("ok.dxf"), self.f("ok.json"), "--segna", self.f("ok.dxf"))
        self.assertEqual(o.returncode, 2)

    def test_superfici(self):
        j = json.load(open(self.f("ok.json"), encoding="utf-8"))
        j["catasto"] = {}
        json.dump(j, open(self.f("sup.json"), "w"))
        o = lancia("quantita.py", self.f("ok.dxf"), self.f("sup.json")).stdout
        self.assertIn("90.88 m2", o)
        self.assertIn("muri compresi: 112.20 m2", o)

    def test_archivi_norme_completi(self):
        for n in os.listdir(NORME):
            for r in json.load(open(os.path.join(NORME, n), encoding="utf-8"))["norme_locali"]:
                self.assertTrue(controlla_dxf.completa(r), (n, r))

    def test_altezza_media_sottotetto(self):
        h, _ = controlla_dxf.altezza_media({"falde": [{"altezza_min_mm": 1200, "altezza_max_mm": 3200, "larghezza_mm": 4000}]})
        self.assertAlmostEqual(h, 2500)

    def test_ricalco_scansione(self):
        """Stanza 6 x 4 m con tramezzo, a 1:200 e 300 dpi, ruotata: ingombro entro 5 cm."""
        im = np.full((1200, 1600), 255, np.uint8)
        k = 300 / 25.4 / 200
        a, b, s = 400, 400, round(300 * k)
        L, H = round(6000 * k), round(4000 * k)
        cv2.rectangle(im, (a, b), (a + L, b + H), 0, -1)
        cv2.rectangle(im, (a + s, b + s), (a + L - s, b + H - s), 255, -1)
        im = cv2.warpAffine(im, cv2.getRotationMatrix2D((800, 600), 1.5, 1), (1600, 1200), borderValue=255)
        cv2.imwrite(self.f("scan.png"), im)
        lancia("planimetria.py", "prepara", self.f("scan.png"), self.f("pag.png"))
        lancia("planimetria.py", "rileva", self.f("pag.png"), "--json", self.f("p.json"))
        m = json.load(open(self.f("p.json")))["muri_pieni"]
        self.assertEqual(len(m), 4)
        x = [q[0] for w in m for q in (w["da"], w["a"])]
        self.assertLess(abs((max(x) - min(x)) / k - 6000), 50)

    def test_ricalco_muro_inclinato(self):
        import cv2
        import numpy as np
        im = np.full((900, 1200), 255, np.uint8)
        cv2.rectangle(im, (200, 200), (1000, 700), 0, 20)
        a, b = (200, 300), (1000, 300 + round(800 * math.tan(math.radians(12))))
        cv2.line(im, a, b, 0, 14, cv2.LINE_AA)
        cv2.imwrite(self.f("obl.png"), im)
        o = lancia("planimetria.py", "rileva", self.f("obl.png"), "--json", self.f("obl.json"))
        self.assertEqual(o.returncode, 0, o.stderr)
        with open(self.f("obl.json")) as f:
            j = json.load(f)
        self.assertEqual((len(j["muri_pieni"]), len(j["muri_inclinati"])), (4, 1))
        self.assertAlmostEqual(j["muri_inclinati"][0]["gradi"], 12, delta=0.2)
        self.assertAlmostEqual(j["muri_inclinati"][0]["spessore_px"], 14, delta=2.5)
        lancia("planimetria.py", "rileva", self.f("obl.png"), "--json", self.f("obl.json"), "--solo-dritti")
        with open(self.f("obl.json")) as f:
            self.assertEqual(json.load(f)["muri_inclinati"], [])

    def test_tramezzo_tra_due_stanze_e_demolizioni(self):
        # Due stanze da 3 x 4 m sotto la stessa falda (da 4,00 a 2,00 m lungo i 4 m), divise da un tramezzo a pezzi con una porta.
        def dis(nome, muri, stanze=True):
            d = ezdxf.new(units=4)
            m = d.modelspace()
            for lay, x0, y0, x1, y1 in muri:
                m.add_lwpolyline([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], close=True, dxfattribs={"layer": lay})
            for n, x in (("A", 0), ("B", 3100)) if stanze else ():
                m.add_lwpolyline([(x, 0), (x + 3000, 0), (x + 3000, 4000), (x, 4000)], close=True, dxfattribs={"layer": "LOC"})
                m.add_text(n, dxfattribs={"layer": "LOC"}).set_placement((x + 1500, 2000))
            d.saveas(self.f(nome))
            return self.f(nome)
        s = lambda n, sp, lay: [{"nome": n, "spessore_mm": sp, "layer": lay, "fonte": "x"}]
        falda = [{"alta": {"punto": [0, 4000], "h_mm": 4000}, "bassa": {"punto": [0, 0], "h_mm": 2000}}]
        r = self.regole("due.json", abitanti=2, layer_portanti=["EST"], locali={"layer": "LOC", "elenco": [{"nome": n, "tipo": "ripostiglio", "piani_falda": falda} for n in "AB"]},
                        aperture=[{"pacchetto": "T", "tipo": "porta", "larghezza_mm": 800, "altezza_mm": 2100, "quantita": 1}], pacchetti=[
            {"codice": "T", "tipo": "tramezzo", "portante": False, "strati": s("Tramezzo", 100, "NUOVO")},
            {"codice": "D", "tipo": "tramezzo", "portante": False, "demolito": True, "altezza_mm": 3000, "strati": s("Muro vecchio", 150, "VECCHIO")}])
        est = ("EST", -300, -300, 0, 4300)
        dopo = dis("due.dxf", [est, ("NUOVO", 3000, 0, 3100, 1600), ("NUOVO", 3000, 2400, 3100, 4000)])
        prima = dis("due0.dxf", [est, ("VECCHIO", 3000, 0, 3150, 4000)], False)
        o = lancia("quantita.py", dopo, r, "--prima", prima).stdout
        # 1,6 x 2,40 + 1,6 x 3,60 = 9,60; sopra la porta 0,8 x (3,00 - 2,10) = 0,72. Contato una volta, non per ogni stanza.
        self.assertRegex(o, r"Tramezzo +100 +3,20 +10,32 +1,03")
        self.assertRegex(o, r"Muro vecchio +150 +4,00 +12,00 +1,80")
        o = lancia("controlla_dxf.py", dopo, r, "--confronta", prima).stdout
        self.assertIn("FERMARSI: D 'Muro vecchio' è da demolire", o)
        self.assertRegex(o, r"ERRORE +alloggio per 2 persone: 24.0 m2 nelle stanze disegnate, minimo 28 m2")
        self.assertRegex(o, r"AVVISO +A: tetto inclinato, altezza media 3.00 m, punto più basso 2.00 m, minimo 2.40 m")

    def test_margini_e_altezze_finite(self):
        # Corridoio 1 x 3 m, tetto da 2,60 a 1,85 m: media 2,225. Con 1 cm in meno resta sopra 2,20; con 3 cm no.
        d = ezdxf.new(units=4)
        m = d.modelspace()
        m.add_lwpolyline([(0, 0), (1000, 0), (1000, 3000), (0, 3000)], close=True, dxfattribs={"layer": "LOC"})
        m.add_text("C", dxfattribs={"layer": "LOC"}).set_placement((300, 300))
        m.add_lwpolyline([(5000, 0), (8000, 0), (8000, 3030), (5000, 3030)], close=True, dxfattribs={"layer": "LOC"})
        m.add_text("S", dxfattribs={"layer": "LOC"}).set_placement((6000, 1000))
        d.saveas(self.f("marg.dxf"))
        n = {"ente": "Prova", "oggetto": "sottotetto_altezza_media_servizi", "locale": "sottotetto", "minimo": 2200, "articolo": "art. 1", "url": "https://esempio.it", "letto_il": "2026-12-26"}
        loc = lambda: {"layer": "LOC", "elenco": [
            {"nome": "C", "tipo": "corridoio", "sottotetto": True, "piani_falda": [{"alta": {"punto": [500, 3000], "h_mm": 2600}, "bassa": {"punto": [500, 0], "h_mm": 1850}}]},
            {"nome": "S", "tipo": "camera singola", "altezza_mm": 2710}]}
        def giro(**altro):
            return lancia("controlla_dxf.py", self.f("marg.dxf"), self.regole("marg.json", norme_locali=[n], locali=loc(), **altro)).stdout
        o = giro()
        self.assertRegex(o, r"AVVISO +C: altezza media .* 2.2\d m, minimo 2.20 m. Margine minimo: basta perdere 2\.\d cm")
        self.assertRegex(o, r"AVVISO +S: altezza dichiarata 2.71 m, minimo 2.70 m. Passa per soli 1.0 cm")
        self.assertRegex(o, r"AVVISO +S: 9.09 m2, minimo 9 m2 per camera singola. Margine sotto il 2%")
        self.assertRegex(o, r"NON VERIFICATO +non è indicato se le altezze sono finite o al grezzo.*: S\.")
        o = giro(altezze={"stato": "grezze", "da_togliere_mm": 30, "fonte": "x"})
        self.assertRegex(o, r"ERRORE +C: altezza media")
        self.assertRegex(o, r"ERRORE +S: altezza dichiarata 2.68 m")
        self.assertRegex(o, r"OK +altezze finite, tolti 3 cm")

    def test_isolante_riconosciuto_anche_con_lambda_sbagliato(self):
        self.assertTrue(controlla_dxf.isolante({"nome": "Isolante", "lambda": 0.2}))
        self.assertFalse(controlla_dxf.isolante({"nome": "Blocco isolante", "lambda": 0.12}))
        self.assertFalse(controlla_dxf.isolante({"nome": "Laterizio", "lambda": 0.5}))
        r = self.regole("lam.json", pacchetti=[{"codice": "P", "tipo": "parete", "portante": False, "strati": [{"nome": "Lana di roccia", "spessore_mm": 100, "lambda": 0.35, "fonte": "x"}]}])
        self.assertIn("alto per un isolante", lancia("controlla_dxf.py", "--solo-regole", r).stdout)

    def casa_a_capanna(self, nome, **altro):
        """Stanza 6 x 4 m, muri da 300, colmo a metà: 3,50 m al centro e 1,50 ai lati lunghi (pendenza 2/3)."""
        d = ezdxf.new(units=4)
        m = d.modelspace()
        for x0, y0, x1, y1 in ((-300, -300, 6300, 0), (-300, 4000, 6300, 4300), (-300, 0, 0, 4000), (6000, 0, 6300, 4000)):
            m.add_lwpolyline([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], close=True, dxfattribs={"layer": "MURO"})
        m.add_lwpolyline([(0, 0), (6000, 0), (6000, 4000), (0, 4000)], close=True, dxfattribs={"layer": "LOC"})
        m.add_text("Studio", dxfattribs={"layer": "LOC"}).set_placement((1000, 1000))
        d.saveas(self.f(nome + ".dxf"))
        falde = [{"alta": {"punto": [3000, 0], "h_mm": 3500}, "bassa": {"punto": [x, 0], "h_mm": 1500}} for x in (0, 6000)]
        stanza = {"nome": "Studio", "tipo": "camera singola", **(altro.pop("stanza", None) or {"piani_falda": falde})}
        s = lambda n, t, lay=None: {"nome": n, "spessore_mm": t, "layer": lay, "fonte": "x"}
        return self.f(nome + ".dxf"), self.regole(nome + ".json", locali={"layer": "LOC", "elenco": [stanza]}, pacchetti=[
            {"codice": "M", "tipo": "parete", "portante": None, "strati": [s("Muro", 300, "MURO")]},
            {"codice": "C", "tipo": "copertura", "stanze": "tutte", "strati": [s("Tegole", 50), s("Solaio", 200), s("Isolante", 100)]}], **altro)

    def test_sezione_a_capanna(self):
        import sezioni as S
        dxf, r = self.casa_a_capanna("cap")
        o = lancia("sezioni.py", dxf, r, "--dxf", self.f("cap-sez.dxf"), "--pdf", self.f("cap.pdf"))
        self.assertEqual(o.returncode, 0, o.stderr)
        self.assertRegex(o.stdout, r"Studio: altezza media 2.500 m")
        self.assertRegex(o.stdout, r"Sezione A-A: Studio 6.00 m, da 1.50 a 1.50")
        self.assertNotIn("B-B", o.stdout)
        m = ezdxf.readfile(self.f("cap-sez.dxf")).modelspace()
        soff = [list(e.vertices()) for e in m.query('LWPOLYLINE[layer=="SEZ-SOFFITTO"]')][0]
        # Tre punti: gronda, colmo, gronda. Il muro sposta l'origine di 300 mm.
        self.assertEqual([(round(x), round(y)) for x, y in soff], [(300, 1500), (3300, 3500), (6300, 1500)])
        # Le quote valgono sul filo del muro (1,50), non dove passa la linea di quota.
        self.assertEqual(sorted(round(e.dxf.defpoint3.y) for e in m.query("DIMENSION")), [1500, 1500, 1800, 1800, 3500])
        muri = [list(e.vertices()) for e in m.query('LWPOLYLINE[layer=="SEZ-MURI"]')]
        self.assertEqual(len(muri), 2)
        # Al colmo gli strati si incontrano: 350 mm in perpendicolo valgono 350 x radice(1 + 4/9) in verticale, tagliati dal piano alto.
        with open(r) as f:
            reg = json.load(f)
        casa = S.Casa(ezdxf.readfile(dxf), reg, 1)
        self.assertAlmostEqual(float(casa.soffitto(casa.zone[0][0], np.array([[1500.0, 0]]), 350)[0]), 2500 + 350 * math.sqrt(1 + 4 / 9), delta=1)
        self.assertEqual([x["nome"] for x in casa.strati_tetto("Studio")], ["Isolante", "Solaio", "Tegole"])

    def test_sezione_scelta_dall_utente_e_altezze_da_togliere(self):
        dxf, r = self.casa_a_capanna("cap2", altezze={"stato": "grezze", "da_togliere_mm": 100, "fonte": "x"}, sezioni={"linee": [{"nome": "X-X", "da": [1500, -1000], "a": [1500, 5000]}]})
        o = lancia("sezioni.py", dxf, r).stdout
        self.assertRegex(o, r"Sezione X-X: Studio 4.00 m, da 2.40 a 2.40")

    def test_sezioni_solo_con_altezze_variabili(self):
        import pypdfium2
        pagine = {}
        for n, stanza in (("var", None), ("fissa", {"altezza_mm": 2700})):
            dxf, r = self.casa_a_capanna(n, stanza=stanza)
            lancia("controlla_dxf.py", dxf, r, "--pdf", self.f(n + ".pdf"))
            d = pypdfium2.PdfDocument(self.f(n + ".pdf"))
            pagine[n] = "".join(p.get_textpage().get_text_bounded() for p in d)
            d.close()
        self.assertIn("Pianta delle altezze", pagine["var"])
        self.assertIn("Sezione A-A", pagine["var"])
        self.assertNotIn("Sezione", pagine["fissa"])
        self.assertNotIn("Pianta delle altezze", pagine["fissa"])
        self.assertIn("Altezze fisse", lancia("sezioni.py", *self.casa_a_capanna("fissa2", stanza={"altezza_mm": 2700})).stdout)

    def test_giunte_tra_pezzi_non_sono_spessori(self):
        # Un tramezzo a T fatto di tre pezzi: i lati di contatto non sono facce.
        d = ezdxf.new(units=4)
        for x0, y0, x1, y1 in ((0, 0, 4000, 150), (1000, -60, 1150, 0), (1000, -2000, 1150, -900)):
            d.modelspace().add_lwpolyline([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], close=True, dxfattribs={"layer": "T"})
        d.saveas(self.f("giunte.dxf"))
        r = self.regole("giunte.json", pacchetti=[{"codice": "T", "tipo": "tramezzo", "portante": False, "strati": [{"nome": "Tramezzo", "spessore_mm": 150, "layer": "T", "fonte": "x"}]}])
        o = lancia("controlla_dxf.py", self.f("giunte.dxf"), r).stdout
        self.assertNotIn("misurati 60", o)
        self.assertRegex(o, r"OK +T 'Tramezzo' \(T\): 150 mm")


if __name__ == "__main__":
    unittest.main()
