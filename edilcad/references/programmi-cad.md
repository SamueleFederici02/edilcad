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

**AutoCAD e compatibili:** anche qui, con l'input dinamico attivo, il secondo punto può essere letto come relativo: usare `#` per le coordinate assolute. `PDFIMPORT` importa i PDF vettoriali, `DXFOUT` esporta in DXF. Nei programmi compatibili nomi e funzioni possono variare.

Aggiungere altre note solo dopo una prova reale.
