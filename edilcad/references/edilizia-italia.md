# Soglie nazionali italiane

Solo norme statali. Per Regione e Comune: [norme-locali.md](norme-locali.md).

Raccolte il 24/12/2026 da fonti secondarie, salvo il DM 1975. Prima di un uso professionale confrontarle con il testo ufficiale. Regioni e Comuni possono essere più severi.

## Muri portanti nuovi: spessore minimo (NTC 2018, § 4.5.4)

| Elementi artificiali | mm |
|---|---|
| pieni | 150 |
| semipieni | 200 |
| forati | 240 |
| pietra squadrata | 240 |
| pietra listata | 400 |
| pietra non squadrata | 500 |

Snellezza altezza/spessore non oltre 20.
Fonte: https://www.ingenio-web.it/articoli/le-prescrizioni-della-muratura-portante-ordinaria-nelle-ntc-2018/

Sono minimi per azioni non sismiche. Con agS allo SLV oltre 0,075 g i blocchi artificiali devono essere di almeno 240 mm (§ 7.8.1.2, fonte https://ediltecnico.it/62617/muratura-portante-ordinaria-prescrizioni/): inserire `ags_slv_g`, dato dallo strutturista. Gli altri requisiti del § 7.8 **non sono inclusi**: servono il testo delle NTC e lo strutturista. Muratura armata, calcestruzzo ed edifici esistenti: non inclusi.

## Isolanti

Non esiste uno spessore di legge: esiste un limite di trasmittanza U. Lo spessore dipende da lambda e dagli altri strati.

U massima (W/m²K), edifici esistenti in riqualificazione energetica, DM 28/10/2025, Appendice B, in vigore dal 3/6/2026:

| Zona | Pareti | Coperture | Pavimenti |
|---|---|---|---|
| A, B | 0,40 | 0,32 | 0,42 |
| C | 0,36 | 0,32 | 0,38 |
| D | 0,32 | 0,26 | 0,32 |
| E | 0,28 | 0,24 | 0,29 |
| F | 0,26 | 0,22 | 0,28 |

Fonte: https://www.infobuildenergia.it/approfondimenti/decreto-requisiti-minimi-3-giugno-2026-in-vigore/
Per nuove costruzioni e ristrutturazioni importanti le verifiche sono diverse e considerano i ponti termici. Alcune Regioni hanno regole proprie.

Lo script stima U = 1/(Rsi + somma s/lambda + Rse), sulla sola sezione corrente. È un controllo di massima, non sostituisce la relazione termica.

## Locali di abitazione (DM 5/7/1975)

- Altezza 2,70 m; 2,40 m per corridoi, disimpegni, bagni, ripostigli
- Finestra apribile almeno 1/8 del pavimento nei locali abitabili (art. 5)
- Camera singola 9 m², doppia 14 m², soggiorno 14 m²
- Deroghe per montagna ed edifici esistenti (art. 24 DPR 380/2001, "Salva Casa"), solo alle condizioni previste

Fonte: https://www.bosettiegatti.eu/info/norme/statali/1975_dm_05_07.htm
Lo script misura le superfici e confronta altezze e finestre dichiarate. Con `"abitanti": 9` nelle regole controlla anche la superficie totale (art. 2: 14 m² per i primi quattro, 10 per ognuno dei successivi). Non considera deroghe e monolocali. Una stanza con `piani_falda` ma senza `altezza_mm` è controllata su altezza media e punto più basso.

## Rapporto aeroilluminante

Si calcola per ogni locale abitabile, sulla superficie misurata del pavimento.

- **Nazionale (DM 5/7/1975, art. 5):** superficie finestrata apribile almeno 1/8 del pavimento, e fattore medio di luce diurna almeno 2%. Lo script controlla il primo, non il secondo. Aumentare lo spessore dei muri, per esempio con un cappotto, può ridurre il fattore di luce diurna.
- **Aerante:** conta la parte che si apre (`quota_apribile`: 1 = tutta, 0 = fissa, 0,5 = metà di uno scorrevole a due ante). Per il vasistas chiedere come lo conta il Comune.
- **Illuminante:** conta il vetro (`vetro_m2`), non il vano. Senza il dato è una stima ottimistica.
- **Comune e Regione** possono chiedere valori più severi, escludere la parte bassa delle portefinestre, ridurre il contributo sotto balconi e logge, trattare a parte sottotetti e uffici. Inserire i limiti in `norme_locali` (oggetti `aerante` e `illuminante`) e le regole di misura in `aeroilluminante`.
- `escludi_sotto_mm` vale solo per la luce. Balconi e ostruzioni non sono calcolati: segnalarli.
- Chiudere un balcone a veranda o spostare un tramezzo cambia il rapporto dei locali vicini: ricalcolarli.
- Bagno: finestra oppure aspirazione meccanica (art. 7).

Larghezze e altezze delle finestre si misurano sul posto o si leggono dall'abaco infissi: da una planimetria catastale non si ricavano le altezze.

## Porte (DM 236/1989, punto 8.1.1)

Luce netta: 80 cm per l'accesso all'edificio e all'unità, 75 cm per le altre. Verificare che il decreto si applichi all'intervento.
Fonte: https://studiomadera.it/news/644-porte-interne

## Tramezzi, acustica, antincendio

Nessuno spessore minimo generale inserito. Contano prestazioni certificate del pacchetto (Rw, REI/EI): chiedere il requisito e la scheda o il rapporto di prova. Non dedurre un REI dallo spessore.

## Bagno accessibile

Per un servizio igienico accessibile aggiungere al locale:

```json
"accessibile": {"asse_wc_parete_mm": 880, "accostamento_wc_mm": 930, "bordo_wc_mm": 520, "fronte_lavabo_mm": 1370, "da_simbolo": true}
```

Soglie dal DM 236/1989, punto 8.1.6 (testo su [Normattiva](https://www.normattiva.it/eli/stato/DECRETO_MINISTERIALE/1989/06/14/236/CONSOLIDATED/)): asse del WC ad almeno 40 cm dalla parete laterale, 100 cm liberi di fianco misurati dall'asse, bordo anteriore a 75-80 cm dalla parete dietro, 80 cm davanti al lavabo. `da_simbolo: true` se le misure vengono dal disegno di un sanitario generico: lo scarto diventa un avviso, perché il simbolo può non avere le dimensioni vere. Spazio di manovra, maniglioni e altezze restano da controllare a mano. In un adeguamento possono valere deroghe: le valuta il tecnico.

## Dati da cercare sempre nei documenti

- Ventilazione dei bagni senza finestra: confrontare computo e Legge 10.
- Luoghi di lavoro: valgono anche i requisiti dell'allegato IV del D.Lgs. 81/2008, che lo script non controlla. Dirlo.
- Superficie utile della Legge 10 contro quella misurata.
- Larghezza delle porte in pianta, tavola strutture, abaco e computo.
- Profili in acciaio delle cerchiature: tavola strutture contro computo.
- Regola di misurazione dei vani nel capitolato.
