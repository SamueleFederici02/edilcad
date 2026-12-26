# Da planimetria catastale a disegno CAD

## Che cosa si può ottenere

La planimetria serve al fisco: non prova da sola la regolarità edilizia, può non coincidere con la casa e di solito non riporta quote. In scala 1:200 un tratto di 0,3 mm vale 6 cm. Il ricalco è una **base da verificare con un rilievo**, non uno stato di fatto.

- **Muri portanti:** non sono riconoscibili dalla planimetria. Lo spessore letto è solo grafico. Tutti i muri vanno sul layer `A-MURO-DA-VERIFICARE` finché un tecnico non li classifica.
- La planimetria è riservata all'intestatario o a un delegato. Contiene dati personali: usare solo il ritaglio della pianta e non copiare nomi e identificativi nel disegno, se non richiesto.

## Come si legge il foglio

Da una guida regionale DOCFA dell'Agenzia delle Entrate per Abruzzo e Molise (https://certifico.com/component/attachments/download/27950, letta il 24/12/2026 in parte e in modo automatico: per redigere una planimetria usare le istruzioni in vigore e quelle dell'ufficio locale). Le planimetrie vecchie possono seguire regole diverse.

- Scala di solito 1:200; 1:100 o 1:50 per unità piccole, 1:500 per quelle grandi; una sola scala per scheda.
- **Muri a linee continue, senza riempimenti che evidenzino muri portanti o pilastri.** Un riempimento in una vecchia planimetria non prova che un muro sia portante.
- Spessore dei muri comuni con i vicini a volte solo stimato.
- Altezza: una sola volta vicino al piano se uniforme, altrimenti in ogni locale; minima e massima se varia; in metri, arrotondata anche ai 5 cm.
- Tratteggio sottile con H = 1,50: limite della parte più bassa, non è un muro.
- Vano scala e corridoio comuni accennati con tratto sottile: non fanno parte dell'unità.
- Freccia del Nord nel riquadro. Accessori con la destinazione scritta; "K" indica la cucina.
- Niente arredi e retini: se ci sono, è una pianta di altro tipo o una scheda vecchia.

Superficie catastale (DPR 138/1998, allegato C): muri interni e perimetrali per intero fino a 50 cm, muri in comune al 50% fino a 25 cm; esclusi i locali sotto 1,50 m di altezza. È diversa dalla superficie calpestabile.

## Prima di disegnare: chiedere all'utente

1. File originale: il PDF scaricato è meglio di uno screenshot, lo screenshot è meglio di una foto. Chiedere entrambi i lati o tutte le pagine.
2. Scala indicata sul foglio. 1:200 è la più comune, ma esistono 1:50, 1:100 e 1:500. Non darla per scontata.
3. **Almeno 4 misure reali prese sul posto**, due per direzione, lunghe e in punti riconoscibili: larghezza e lunghezza totali, due stanze, una diagonale. Chiedere da dove a dove (muro finito o mezzeria).
4. Spessore reale di un muro esterno e di uno interno, misurato in una porta o finestra.
5. Altezze interne, larghezza di porte e finestre, altezza dei davanzali.
6. Scopo: arredo, preventivo, pratica edilizia. Per una pratica serve il rilievo di un tecnico.

Senza misure si può disegnare solo con la scala nominale: scriverlo nel titolo del disegno come "INDICATIVO, NON MISURATO".

## Procedura

```sh
pip install opencv-python-headless pypdfium2 ezdxf shapely
python3 scripts/planimetria.py prepara planimetria.pdf pagina.png
python3 scripts/planimetria.py rileva pagina.png --zona X0 Y0 X1 Y1 --doppia-linea 5 26 --aperture 20 150 --json proposte.json
python3 scripts/planimetria.py disegna piano.json pianta.dxf
python3 scripts/planimetria.py verifica pagina.png piano.json pianta.dxf sovrapposizione.png
```

1. `prepara` raddrizza la pagina. Se il PDF è vettoriale, importarlo nel CAD (`PDFIMPORT` in AutoCAD) invece di ricalcarlo, ma controllare comunque la scala. Per una foto usare `--angoli` e `--foglio`.
2. **Guardare l'immagine** a pagina intera, poi ingrandita a riquadri. Elencare locali, scritte, altezze, porte, finestre, balconi, scale, pilastri, simboli e confini prima di disegnare.
3. `rileva` propone i muri in qualsiasi direzione (quelli storti sono in `muri_inclinati`, con i gradi; `--solo-dritti` li esclude): pieni (planimetrie vecchie) e, con `--doppia-linea MIN MAX`, a due linee, che nelle planimetrie recenti sono la norma. MIN e MAX sono gli spessori in pixel: a 300 dpi e 1:200, 5-26 px valgono circa 8-44 cm. Confermarli uno per uno: angoli corti e tratti vicini alle porte possono mancare. I muri curvi vanno inseriti a mano. Un tramezzo a due linee largo meno di circa 10 px può sfuggire: rifare la scansione a 300-600 dpi. Freccia del nord, scritte e simboli possono dare finti muri inclinati: usare `--zona`.
   Con `--aperture MIN MAX` cerca i vuoti tra tratti allineati e li classifica: **porta** se trova l'arco dell'anta (con perno e verso), **finestra** se una linea attraversa il vuoto, altrimenti **passaggio**. Copiarle nel piano solo dopo averle confrontate con l'immagine. Porte scorrevoli, a libro, a due ante e portefinestre non sono distinte: chiederle all'utente. Le ante parallele a un muro scartate dal programma vanno ricontrollate.
4. Scrivere `piano.json` in pixel dell'immagine raddrizzata:

```json
{"altezza_px": 3508, "dpi": 300, "scala": 200, "zona": [450, 1250, 1350, 2000],
 "misure": [{"nome": "larghezza esterna", "da": [528, 1900], "a": [1249, 1900], "mm": 12000}],
 "muri": [{"da": [538, 1368], "a": [538, 1901], "spessore_mm": 300}],
 "aperture": [{"da": [590, 1890], "a": [707, 1890]}],
 "locali": [{"nome": "Soggiorno", "contorno": [[548, 1640], [845, 1640], [845, 1880], [548, 1880]]}]}
```

   Scritte e simboli già letti si escludono dal confronto con `"ignora": [{"nome": "scritta SOGGIORNO", "riquadro": [600, 1740, 780, 1780]}]`. Il riquadro non deve toccare muri.

   Usare `spessore_mm` quando è misurato, altrimenti `spessore_px`. `dpi` solo se noto (PDF o scansione), mai per uno screenshot.
5. `disegna` si ferma se le misure si contraddicono. Non modificare una misura per farla tornare: chiedere all'utente di rimisurare.
   Se una sola misura non torna e, rimisurata, è giusta, **è il foglio a non corrispondere alla casa**: aggiungere `"esclusa": "motivo"` a quella misura (servono almeno altre 3 concordi). Il disegno segue ancora il foglio in quella zona: correggerla con le misure reali o segnalarla.
6. `verifica` e poi **guardare la sovrapposizione**: blu = riscontrato, rosso = disegnato ma assente sul foglio, viola = sul foglio ma non disegnato. Spiegare ogni voce numerata.
7. In AutoCAD: aprire il DXF, oppure ridisegnarlo con l'MCP collegato e ripetere `verifica` sul DXF salvato. Lavorare in scala 1:1; la scala si sceglie in stampa.

## Fogli vecchi disegnati a mano

Prova su un progetto del 1975-76, foglio grande scansionato a circa 70 dpi, con un'ala inclinata di 15°: `rileva` ha trovato da solo l'angolo e tra il 65% e il 77% dei muri esterni e delle scale, ma anche gradini, quote e scritte. Pochi tramezzi interni. È una base da correggere, non un ricalco finito.

- `--a-mano` unisce i tratti spezzati: trova qualche muro in più e propone più falsi. Usarlo solo su fogli a mano o sbiaditi.
- Se l'immagine è piccola, ingrandirla 2-3 volte prima di `rileva` e ritagliare una pianta alla volta.

Prova reale del 26/12/2026 su una tavola degli anni '70, scansione A4 a 200 dpi, ricalcata senza guardare il rilievo:

- `rileva` trova i muri pieni, ma **quasi nessuna porta o finestra**: disegnarle a mano dall'immagine ingrandita.
- Tramezzi a linea singola: lo spessore non c'è. Ipotizzarlo, scriverlo e farlo misurare.
- Due linee sottili che attraversano più stanze, allineate a un muro grosso, possono essere una **trave**, non un muro: non disegnarle come muro e chiedere.
- **I pilastri possono mancare o non riconoscersi.** Nel caso di prova un pilastro di circa 38 x 38 cm era solo un ingrossamento del muro. Cercarli sul posto e nei piani sopra e sotto prima di parlare di demolizioni.
- La casa può essere diversa: lì una finestra mancava e una stanza era 32 cm più lunga che sul foglio.
- Fissare il ricalco prima di aprire altri disegni della stessa casa, altrimenti il confronto non prova nulla.

Se esiste anche una tavola recente quotata, in PDF vettoriale, usare quella come base e il foglio vecchio solo per confronto. Quando i muri sono riempiti con un colore, ogni riempimento può essere spezzato in triangoli: unirli e poi guardare il risultato prima di misurare.

## Controllo finale, punto per punto

- [ ] Ogni locale presente, con nome uguale al foglio; somma dei locali e degli spessori uguale all'ingombro
- [ ] Superfici confrontate con quelle dichiarate, se esistono
- [ ] Porte: posizione, larghezza, verso di apertura (se non si legge, segnarlo)
- [ ] Finestre e balconi, tutti i lati
- [ ] Pilastri, nicchie, canne fumarie, cavedi, scale, dislivelli
- [ ] Altezze e soppalchi riportati come testo
- [ ] Orientamento e piano
- [ ] Muri raddrizzati: elencati, perché un fuori squadro reale andrebbe perso
- [ ] Punti illeggibili: elencati, non interpretati
- [ ] Differenze tra planimetria e casa reale: segnalate, da portare a un tecnico

Nel riepilogo separare: **misurato sul posto**, **ricavato dal foglio**, **ipotizzato**.
