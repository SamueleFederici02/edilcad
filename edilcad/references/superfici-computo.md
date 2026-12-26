# Superfici e computo

```sh
python3 scripts/quantita.py disegno.dxf regole.json --csv computo.csv
```

Il CSV si apre in Excel (separatore `;`, virgola decimale). Uscita 1 = ci sono righe `ATTENZIONE` da risolvere o riportare all'utente.

## Nel report

`controlla_dxf.py --pdf` aggiunge da solo la pagina "Misure e quantità": stanze (superficie, altezza, volume), pareti, demolizioni e avvertenze. Se c'è un computo o un preventivo, aggiungere il confronto:

```json
"fonte_confronto": "il computo del progetto",
"confronto_quantita": [{"voce": "Pareti in forati", "righe": [["M6", "Blocco forato"], ["T1", "Tramezzo in forati"]], "unita": "m2", "valore": 32.10, "nota": "altezza 3,00 m, porte non tolte"}]
```

`righe` contiene coppie codice del pacchetto e nome dello strato, che vengono sommate. Calcolare le quantità **prima** di leggere il documento. In `nota` scrivere la causa solo se verificata sulle dimensioni riportate nel documento; altrimenti lasciarla vuota ("Da chiarire").

## Pavimenti, soffitti, tetto e altezze variabili

- Pacchetti di tipo `pavimento`, `soffitto`, `solaio` o `copertura`: aggiungere `"stanze": "tutte"` oppure l'elenco dei nomi. Senza, non si calcolano.
- La `copertura` segue la pendenza: da `piani_falda` delle stanze o da `"pendenza_percento"`. Conta solo sopra le stanze indicate, senza muri, gronde e sovrapposizioni.
- `"computa": ["XPS", "Piastrelle"]` limita le quantità a quegli strati, per esempio ai soli materiali nuovi.
- Pareti senza `altezza_mm` in stanze con `piani_falda`: i m² seguono la falda lungo la parete, contata una volta sola anche tra due stanze. Se ai due lati le altezze sono diverse vale la più alta e lo script lo scrive: chiedere se il muro arriva al tetto o si ferma al controsoffitto. L'avviso dice quanti metri sono coperti sul totale.
- Isolanti disegnati solo a riempimento: funzionano, anche divisi per colore (`"layer": "ISOLANTE#43"`).
- Se le stanze per i controlli di legge non coprono tutto, per esempio in un sottotetto, le quantità possono usare zone diverse: `"locali_quantita"`, stessa forma di `locali` ma su un altro layer.
- Il report ha una pagina "Cosa è stato misurato" con le zone numerate e colorate: controllare che coprano tutto ciò che si vuole computare.
- `"nota_misure"` aggiunge una frase alle avvertenze, per esempio se le stanze indicate non coprono tutta la casa. Dirlo sempre quando è così.

## Superfici

- **Calpestabile:** somma dei contorni sul layer dei locali, senza muri né soglie delle porte. Se il contorno è disegnato sul muro grezzo, gli intonaci non sono tolti: dirlo.
- **Catastale (stima):** DPR 138/1998, allegato C, gruppo R (abitazioni). Fonte letta il 24/12/2026: https://servizi.regione.piemonte.it/media/647/download
  - muri interni ed esterni per intero fino a 50 cm; muri in comune a metà, fino a 25 cm
  - esclusi i locali sotto 1,50 m di altezza utile
  - balconi comunicanti 30% fino a 25 m² e 10% oltre; non comunicanti 15% e 5%
  - cantine e soffitte 50% se comunicanti, 25% se no
  - corti e giardini 10% fino alla superficie dei vani, 2% oltre; regole diverse per le ville
  - pertinenze contate al massimo per metà della superficie dei vani
- **Muri in comune** con vicini o scale: una LINE sulla mezzeria, sul layer `catasto.layer_muri_comuni`. Senza, il risultato è troppo alto.
- Non coperti: box, negozi, uffici, più piani, scale interne, locali con altezza variabile, cavedi. La superficie ufficiale è quella in visura; quella commerciale segue altri criteri.

## Computo

- **Demolizioni:** `--prima stato-di-fatto.dxf`. Il volume si calcola solo se il vuoto corrisponde a un'apertura dichiarata, ed è quello della luce netta: per una cerchiatura il foro vero è più largo.
- Se uno strato è disegnato con uno spessore diverso dal previsto, le quantità seguono il disegno e compare un avviso.
- **Tramezzi interi da demolire:** un pacchetto con `"demolito": true`, l'altezza e il layer che hanno nello stato di fatto. Serve `--prima`. Se il muro è da 15 cm o più il controllo dice FERMARSI, anche quando nello stesso posto se ne disegna uno nuovo.
- Muri con `"esistente": true` e senza altezza non entrano nel computo.
- Rileggere le dimensioni riga per riga: gli errori di virgola (0,015 al posto di 0,15) non si vedono dal totale.
- Prima di confrontare due computi allineare **altezze** e **regola dei vani**: di solito le differenze vengono da lì.
- Ogni strato con un layer è **misurato**; gli altri sono stimati sullo strato misurato più vicino.
- I muri si disegnano interrotti nei vani. Lo script misura i vani e li confronta con `aperture`: se coincidono aggiunge il muro sopra e sotto, altrimenti lo dice e non lo aggiunge.
- `tipo`: `finestra`, `ingresso` (una faccia interna) o `porta` (due facce).
- Pareti interne = perimetro dei locali per altezza, meno le aperture.
- Quantità nette: niente sfridi, spallette, architravi, ponteggi, solai e massetti, prezzi. Molti prezzari contano i vani "vuoto per pieno" sotto una certa misura: chiedere quale prezzario si usa e leggerne le norme di misurazione prima di fare un preventivo.
