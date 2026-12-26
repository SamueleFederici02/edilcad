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

## Più documenti sullo stesso muro

In una pratica reale lo stesso isolante può comparire con spessori diversi nella Legge 10 depositata, nella sua revisione, nella tavola e nel disegno di cantiere. Elencare documento, data e valore di ciascuno, senza scegliere: chiedere al tecnico quale vale e se la modifica è stata depositata. Controllare anche che il materiale sia lo stesso, perché a parità di spessore isola in modo diverso.

## Risvolti accanto a finestre e porte

Lo spessore in capitolato vale per la parete. Nel vano della finestra l'isolante gira verso il telaio ed è quasi sempre più sottile, perché non c'è spazio: non è un errore. Lo script riconosce i tratti corti vicini a un infisso e li riporta come "non verificato". La domanda giusta per il tecnico è se il ponte termico attorno al telaio è stato verificato, per evitare condensa e muffa, non perché manchino i centimetri del muro.

## Se nel capitolato gli spessori non ci sono

Capita spesso, soprattutto negli appalti pubblici: il capitolato dà regole generali su materiali, posa e misurazione. Cercare gli spessori, nell'ordine, in relazione Legge 10, tavole strutture, abachi e particolari, elenco prezzi e computo. Confrontare sempre anche larghezza, altezza e **numero** di porte e finestre tra pianta, abaco e computo. Annotare la fonte di ogni valore e confrontarli: se due documenti non coincidono è una domanda per il tecnico. Prendere invece dal capitolato le regole di misurazione (quali vani si tolgono).

Controllare anche la scala di un PDF vettoriale su una quota nota: "1:100" nel cartiglio non basta. E misurare i tratti quotati: la cifra scritta può non corrispondere al disegno.
