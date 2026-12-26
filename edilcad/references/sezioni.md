# Pianta delle altezze e sezioni

Servono solo se le altezze cambiano dentro una stanza. Con altezze fisse lo script scrive "Altezze fisse: le sezioni non servono" e non produce nulla.

```sh
python3 scripts/sezioni.py disegno.dxf regole.json --pdf sezioni.pdf --dxf sezioni.dxf
```

`controlla_dxf.py --pdf` aggiunge le stesse pagine al report. Con più piante nello stesso file usare `--zona`; se le unità non sono dichiarate, `--unita`.

## Cosa serve

| Dato | Dove | Se manca |
|---|---|---|
| Falde | `piani_falda` di ogni stanza, vedi [disegni-reali.md](disegni-reali.md) | la stanza non è colorata e lo dice la nota |
| Altezze finite o ancora da ridurre | `altezze` (`stato`, `da_togliere_mm`) | si usano come scritte |
| Strati del tetto e del pavimento | pacchetti `copertura` e `pavimento` con `stanze` | non disegnati, scritto in nota |
| Muri | layer dei pacchetti, più `sezioni.muri` per campiture senza pacchetto | il muro non compare |

Gli strati della copertura si elencano dall'alto verso il basso; altrimenti aggiungere al pacchetto `"ordine_strati": "dal basso"`.

## Dove tagliare

Senza indicazioni lo script passa dalla stanza con meno margine sull'altezza media, lungo le sue falde (al massimo due sezioni). Se il progetto ha già le sue sezioni, riprendere quelle linee: il confronto diventa diretto. Coordinate in unità del disegno.

```json
"sezioni": {"linee": [{"nome": "A-A", "da": [0, 250], "a": [900, 250]}], "muri": ["retini"]}
```

## Come leggerle e verificarle

- Le altezze vengono dalle falde **dichiarate**, non da un rilievo: la sezione mostra ciò che è scritto, non lo prova.
- Se esiste una sezione del progettista, confrontare almeno il colmo, il punto a 1,80 m e il lato basso. Oltre 2 cm di differenza c'è un errore nelle falde o nelle altezze finite: cercarlo prima di consegnare.
- Guardare sempre le pagine: muri mancanti o blocchi strani indicano un layer sbagliato in `sezioni.muri`.
- Non si disegnano e non si inventano: solaio di pavimento senza spessore, gronde, sporgenze, travi, fondazioni, ciò che si vede oltre il taglio.
- L'altezza di un vano si disegna solo se è dichiarata; altrimenti è scritto "altezza non indicata".
