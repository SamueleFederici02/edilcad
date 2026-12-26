# Legge 10 e indizi sui muri portanti

## Leggere una relazione "Legge 10"

```sh
python3 scripts/legge10.py relazione.pdf --json legge10.json
python3 scripts/controlla_dxf.py disegno.dxf regole.json --legge10 legge10.json --pdf report.pdf
```

- Serve `pdftotext` e un PDF con testo selezionabile. Con una scansione, leggere le tabelle dall'immagine e farle confermare.
- Estrae stratigrafie e tabelle progetto/limite, ricalcola somma degli strati e trasmittanza, e controlla che le caselle barrate corrispondano ai numeri.
- `pacchetti` nel JSON è pronto per il file delle regole: mancano solo `layer`, `descrizione` leggibile e `portante`. Rileggere i valori sul PDF prima di usarli.
- Provato su due formati: un modulo dell'Emilia-Romagna e le schede di Edilclima EC700. Con altri formati, se escono 0 stratigrafie o 0 righe, leggere a mano: non vuol dire che la relazione sia vuota.
- Se il PDF contiene più edifici, lo script lo dice: sceglierne uno con `--edificio testo`. Lo stesso codice (M6) può indicare pareti diverse.
- Una relazione può contenere più edifici o impianti e più categorie di intervento: guardare le pagine e dividere le righe.
- In alcune tabelle la casella SI riguarda la condensa, non la trasmittanza: lo script lo scrive.
- Se esiste una revisione, leggere entrambe e confrontare gli strati dello stesso muro. Chiedere quale è depositata.
- Non rifà il calcolo e non dice se la relazione è giusta.

## Indizi tra i piani

```sh
python3 scripts/indizi_portanti.py piani.json --pdf indizi.pdf
```

```json
{"titolo": "Primo piano: indizi", "struttura": "cemento armato", "fonte_struttura": "collaudo, data",
 "piani": [{"nome": "Primo", "file": "tavola.dxf", "unita": "cm", "zona": [0, 0, 100, 100], "layer": ["muri"]},
           {"nome": "Secondo", "file": "tavola.dxf", "unita": "cm", "zona": [200, 0, 300, 100], "layer": ["muri"]}]}
```

- Il primo piano è quello esaminato, meglio nello stato di fatto. Gli altri vengono sovrapposti da soli: **guardare sempre il puntinato blu**. Se non combacia su scala, pilastri e facciate, indicare `"sposta": [dx, dy]`. Una quota bassa di muri in comune è normale tra piani molto diversi.
- `struttura` va indicata solo se lo dice un documento (collaudo, progetto strutturale, certificato). Altrimenti `null`.
- Uscite: FORTI, MEDI, DEBOLI. Non esiste "non portante", nemmeno se l'utente insiste.
- Non si vedono travi, cordoli, solai, pilastri nascosti nei muri e modifiche fatte e mai disegnate.
- Serve a sapere **dove guardare e cosa chiedere**, non a decidere una demolizione.
