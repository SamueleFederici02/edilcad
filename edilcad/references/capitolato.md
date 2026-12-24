# Leggere un capitolato

Cerca in: opere murarie, tramezzature, isolamenti, impermeabilizzazioni, massetti, intonaci, cartongesso, copertura, stratigrafie allegate.

Per ogni pacchetto annota:

| Campo | Attenzione a |
|---|---|
| Codice e posizione | M1, T2, S1; dove si applica |
| Portante sì/no | solo se dichiarato; altrimenti `null` |
| Strati in ordine | dall'interno all'esterno |
| Spessore di ogni strato | cm o mm: convertire sempre in mm |
| Lambda dichiarato (W/mK) | del prodotto indicato, non generico |
| Fonte | articolo e pagina |

Trappole frequenti:

- "Muro da 30" può essere il solo blocco o il finito con intonaci. Se non è chiaro, chiedi.
- "Spessore minimo" o "medio" non è uno spessore esatto: scrivilo nella fonte.
- "O equivalente": con un lambda diverso cambia lo spessore necessario.
- Lastre doppie in cartongesso: contarle entrambe.
- La somma degli strati deve dare il totale dichiarato. Se non torna, segnala la differenza senza correggerla da solo.
- Membrane e barriere al vapore (0,3-1,5 mm) spesso non sono contate nel totale nominale: fino a 5 mm di scarto lo script dà un avviso, oltre un errore.
- Intercapedini: non hanno un lambda. Inserire `"resistenza"` in m²K/W, presa dalla relazione termica.
- Il numero di "EI 240" è una durata in minuti, non uno spessore.

Esempi di pacchetti da documenti pubblici, utili per il formato: `assets/esempi-pubblici.json`.
