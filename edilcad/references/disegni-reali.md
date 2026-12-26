# Lavorare sui disegni di uno studio

I file veri sono diversi dagli esempi. Quanto segue nasce da una prova del 26/12/2026 su un archivio reale (4 DWG, fino a 49.000 oggetti).

## Prima di misurare

1. **DWG:** aprirlo nel CAD e salvare una copia in DXF. Con CADCraft funziona via MCP. Lavorare sulla copia.
2. **Unità.** Molti file dichiarano millimetri ma sono disegnati in centimetri. Lo script se ne accorge dagli spessori dei muri e si ferma: verificare con una quota nota, poi usare `--unita cm`. Non fidarsi dell'intestazione.
3. **Più piante nello stesso disegno.** Cercare i titoli (PIANTA, STATO DI FATTO, PROGETTO, SEZIONE), guardare l'immagine della zona e limitare il controllo: `--zona X0 Y0 X1 Y1`, in unità del disegno. Vale anche per `quantita.py`.
4. **Quale versione?** Negli archivi convivono varianti superate. Chiedere qual è quella depositata o in cantiere, e scriverlo nel report.

## Dati di progetto: prima nei documenti, poi all'utente

Prima di chiedere o di lasciare "non indicato", cercare in ciò che è già disponibile:

- **Comune:** cartiglio della tavola.
- **Tipo di intervento e titolo:** relazione tecnica asseverata. I moduli elencano tutte le opzioni: guardare l'immagine e leggere solo le **caselle spuntate**, il testo estratto non basta.
- **Rilevanza strutturale:** asseverazione sismica. Se il tecnico dichiara che le pareti toccate non sono portanti, scrivere nelle regole `"pareti_non_portanti": {"fonte": "documento, punto, data"}`. Vale solo per le pareti sottili e solo con un documento del tecnico, mai sulla parola dell'utente o per lo spessore. I muri da 150 mm in su restano segnalati.
- **Intervento energetico:** la Legge 10 ha caselle proprie e può dare una categoria diversa dal titolo edilizio (riqualificazione, ampliamento, ristrutturazione importante). Va in `intervento_energetico`: i limiti per singolo elemento valgono solo per la riqualificazione. Un limite scritto nella Legge 10 per un elemento va nel pacchetto: `"u_max": {"valore": 0.80, "fonte": "documento, tabella"}`. Per una parete verso un alloggio riscaldato aggiungere `"verso_riscaldato": true`.
- **Recupero del sottotetto:** se è spuntato nella pratica, `"recupero_sottotetto": {"fonte": "documento, punto"}`.
- **Altezze finite o al grezzo:** confrontare stato di fatto e progetto e guardare la sezione. Se il progetto è più basso di qualche centimetro, le quote sono già sotto l'isolante. Scriverlo nelle regole: `"altezze": {"stato": "finite", "da_togliere_mm": 17, "fonte": "sezione AA"}`. `da_togliere_mm` è ciò che resta da posare tra soffitto e pavimento; una stanza può avere il suo valore. Senza questa voce il report lo segnala e non dà per buone le altezze al limite.
- **Stanze:** nomi e contorni nel DWG.

Leggere solo le parti che servono: questi moduli contengono dati personali da non riportare.

## Prima e dopo nello stesso file

```sh
python3 scripts/controlla_dxf.py tavola.dxf regole.json --unita cm --confronta tavola.dxf \
  --zona X0 Y0 X1 Y1 --zona-prima X0 Y0 X1 Y1 --pdf confronto.pdf
```

Le due piante vengono allineate da sole; lo script stampa lo spostamento e la quota di lati ritrovati. Sotto il 30% si ferma: indicare `--sposta-prima DX DY`. Con muri a linee sciolte può restare qualche avviso sugli angoli ridisegnati: guardarli, non ignorarli.

## Layer e materiali

- Tutti i muri su un solo layer: lo spessore è l'unico indizio, e non prova che un muro sia portante.
- Isolanti disegnati solo come riempimento: lo script ne misura il bordo.
- Due materiali sullo stesso layer con colori diversi: `--inventario --per-colore LAYER -- file.dxf`, poi nelle regole `"layer": "CAPPOTTO#43"`.
- La legenda può non coincidere con quanto disegnato: confrontare testo, simboli e misura.

## Locali, porte, altezze

- Contorni senza nome dentro: in `locali.elenco` usare `"punto": [x, y]`, un punto interno in unità del disegno.
- Porte disegnate con l'arco dell'anta: `"porte": {"layer_ante": "serramenti"}`. Il raggio è l'anta, non la luce netta.
- **Sottotetto con falde che si incontrano:** la media tra altezza massima e minima vale solo sotto una falda. Con due falde (padiglione) la media vera è più bassa: su un quadrato da 2,91 a 1,80 m è 2,17, non 2,36. Usare `piani_falda` nel locale; in ogni punto conta la falda più bassa:

```json
"sottotetto": true,
"piani_falda": [
  {"alta": {"punto": [0, 0], "h_mm": 2910}, "bassa": {"punto": [300, 0], "h_mm": 1800}},
  {"alta": {"punto": [0, 0], "h_mm": 2910}, "bassa": {"punto": [0, 300], "h_mm": 1800}}]
```

  I due punti stanno uno di fronte all'altro lungo la pendenza. Usare le altezze finite, sotto isolante e cartongesso: pochi centimetri possono decidere il minimo di legge.

## Quote scritte a mano

Lo script segnala il testo diverso dalla geometria. Fino a mezzo centimetro è arrotondamento. Oltre, chi costruisce seguirà il numero scritto: chiedere al progettista quale dei due vale.

## Canne fumarie e cavedi

Un blocco con dentro uno o due quadrati barrati è di solito un camino o un cavedio. Se nel progetto sparisce o si rimpicciolisce, segnalarlo sempre: può servire altri alloggi, essere in uso o, se in muratura, avere una funzione strutturale. Chiedere se le canne sono dismesse e di chi sono.

## Report e messaggi chiari

- Nei report i punti automatici hanno una **lettera**, uguale sulla pianta e nell'elenco; il muro interessato è evidenziato. Codici, layer e coordinate stanno in piccolo, per il tecnico. Dare a ogni pacchetto una `descrizione` leggibile ("Parete verso l'esterno") e al report un `titolo`.
- Per scrivere a un tecnico preparare una tavola di una pagina con **numeri**, solo per le cose da chiedere:

```json
"titolo": "Sottotetto: punti da chiarire",
"domande": [{"titolo": "Canna fumaria", "testo": "Domanda breve.", "punti": [[x, y]], "tratti": [[x0, y0, x1, y1]]}]
```

  `python3 scripts/controlla_dxf.py disegno.dxf regole.json --domande tavola.pdf`, con `--zona` se serve. Guardarla prima di consegnarla: numeri al posto giusto e testo dentro la pagina.
- Nel messaggio richiamare gli stessi numeri. Mai codici di layer o coordinate a chi non usa il CAD.
- Scrivere domande, non accuse: sono differenze tra documenti, può esistere una versione più recente.
