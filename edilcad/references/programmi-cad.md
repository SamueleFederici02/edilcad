# Programmi CAD

EdilCad non dipende da un programma. Chiedi o rileva quale si usa e adatta solo il modo di disegnare e di scambiare i file; regole, controlli e report restano uguali.

| Situazione | Percorso |
|---|---|
| MCP o altro collegamento che disegna | percorso A della skill, con i comandi dichiarati dagli strumenti presenti |
| Programma che apre e salva DXF | generare o ricevere un DXF, controllare il DXF salvato |
| Solo DWG | esportare in DXF dal programma, oppure ODA File Converter |
| Programmi BIM (Revit, Archicad e simili) | esportare la pianta in DXF: i layer cambiano nome, partire da `--inventario` |

Verificare sempre unità, versione del DXF (2000 o successiva) e testi con lettere accentate. Non promettere funzioni di un programma senza averle viste negli strumenti o nella sua documentazione.

## Note per programma

**CADCraft:** se è presente la skill `cadcraft`, seguila per il collegamento. Leggi `drawing.inspect`, cerca i comandi con `engine.commands` e controlla sempre il campo `error`, anche con `ok: true`.

Prova reale del 26/12/2026 su Windows, dalla riga di comando della finestra:

- **Coordinate:** dopo il primo punto, `2600,2300` è uno **spostamento**, non una posizione. Usare sempre `#2600,2300` per le coordinate assolute e `@dx,dy` per quelle relative, poi misurare.
- Layer corrente: `-LAYER`, `S`, nome, Esc. `CLAYER` non chiede il nome.
- `RECTANG`, `ERASE` con `W` (finestra), `ZOOM` `E` e Salva con nome in DXF funzionano. Unità, layer, spessori di linea e quote si conservano; il DXF esce in versione 2018.
- MCP: `cadcraft-cli mcp`. Nelle versioni recenti `--connect` è superato; il collegamento si attiva dal Launcher, se ha la voce AI agents, oppure si aggiunge a mano alla configurazione dell'app. Con `--automation-read-root` e `--automation-write-root` si limita alle cartelle di lavoro.
- Senza la voce AI agents, su Windows funziona anche un'estensione `.mcpb` che avvia `cadcraft-cli.exe mcp`: si installa da Claude, impostazioni delle estensioni, Advanced settings, Install Extension. Il doppio clic può non essere associato.

Prova via MCP dello stesso giorno (server senza finestra, limitato a una cartella):

- Preferire `execute` alla riga di comando: `layer.current {name}`, poi `rectang {p1, p2}` con coordinate **assolute**. Qui non serve `#`.
- Dopo ogni muro rileggere con `query_entities` (layer e finestra) e confrontare i vertici.
- `save` con un nome nuovo crea la copia in DXF. L'avviso `nonPortableFonts` riguarda i caratteri, non la geometria.
- `agent_folders` dice dove si può leggere e scrivere; fuori da lì `open` viene rifiutato. Copiare il disegno nella cartella, non allargare i permessi.
- Il lavoro non compare nella finestra aperta dell'utente: deve aprire il file salvato. Per mostrarlo in chat usare `render`.

**AutoCAD e compatibili:** anche qui, con l'input dinamico attivo, il secondo punto può essere letto come relativo: usare `#` per le coordinate assolute. `PDFIMPORT` importa i PDF vettoriali, `DXFOUT` esporta in DXF. Nei programmi compatibili nomi e funzioni possono variare.

Aggiungere altre note solo dopo una prova reale.
