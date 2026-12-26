# EdilCad

Una skill per Claude che disegna, ricalca e controlla piante edilizie italiane, con il programma CAD che usi già.

> **Versione sperimentale.** Provata su disegni e scansioni inventati e, per disegno e salvataggio, dentro CADCraft su Windows, sia dalla finestra sia via MCP. Provata anche su due casi reali: un sottotetto (ricalco di un vecchio foglio, demolizioni, isolanti, altezze e superfici su DWG di studio) e un [piccolo edificio pubblico](esempi/deposito-bricherasio/README.md), dai documenti alle quantità confrontate con il computo. Due casi non bastano a garantire i risultati. Non certifica la conformità alla legge e non sostituisce un tecnico abilitato. **Non usarla per decidere se un muro o un pilastro si può togliere.**

![Punti da chiarire su un progetto pubblico reale](esempi/deposito-bricherasio/domande.png)

*Prova completa su un progetto pubblico del Comune di Bricherasio, dai documenti alle quantità: [metodo, risultati e limiti](esempi/deposito-bricherasio/README.md). Dati CC BY 4.0.*

## Cosa fa

- **Controlla gli spessori** di muri, tramezzi e isolanti misurandoli sul DXF e confrontandoli con il capitolato.
- **Avvisa quando si passa per poco:** un'altezza con 1 cm di margine non è uguale a una con 15.
- **Controlla che il disegno stia insieme:** isolante che manca, muri staccati, doppi o storti, finestre diverse da quelle dichiarate.
- **Cita la fonte di ogni errore:** legge e articolo, regola locale o voce di capitolato.
- **Ferma le modifiche alle strutture:** confronta il disegno prima e dopo e segnala muri portanti e pilastri tolti o ridotti.
- **Ricalca una planimetria** da PDF o immagine, riconosce muri, porte e finestre e la sovrappone al foglio per trovare ciò che manca.
- **Verifica** altezze, superfici, porte e rapporti aeroilluminanti.
- **Calcola** superficie calpestabile, stima catastale, quantità e demolizioni.

- **Riassume le misure in tabelle** nel report: stanze, pareti, pavimenti, soffitti, tetto, demolizioni e confronto con il computo.
- **Disegna pianta delle altezze e sezioni**, solo quando le altezze variano (sottotetti, tetti a vista), anche in DXF.
- **Prepara una tavola con le domande** per il tecnico, numerate direttamente sulla pianta.

![Tabelle di misure e quantità nel report](esempi/deposito-bricherasio/misure.png)

![Sezione di un sottotetto inventato](esempi/sezione.png)

![Ricalco di esempio](esempi/ricalco.png)

## Come funziona

```mermaid
flowchart TD
    A["Documenti<br/>capitolato, Legge 10, piante"] --> B["Regole<br/>spessori, leggi, Comune"]
    B --> C(["Conferma<br/>i valori li approva chi usa la skill"])
    C --> D["Disegno<br/>nuovo, ricalco o esistente"]
    D --> E{"Controllo<br/>sul file salvato"}
    E -- "errori" --> D
    E -- "muri portanti o pilastri toccati" --> S(["Stop<br/>serve un tecnico"])
    E -- "coerente con le regole" --> F["Calcoli<br/>superfici e quantità"]
    F --> G["Report e domande"]
    G --> H(["Verifica finale<br/>del tecnico abilitato"])
```

I riquadri arrotondati sono i punti in cui decide una persona, non la skill.

## Come leggere il report

| Esito | Significato |
|---|---|
| `OK` | La misura coincide con le regole inserite |
| `ERRORE` | Misura o dato in contrasto con le regole, per esempio un isolante più sottile del previsto |
| `AVVISO` | Da valutare, per esempio un isolante più spesso del previsto: di solito non è un problema, ma toglie spazio |
| `NON VERIFICATO` | Il programma non ha potuto controllare. Non significa "a posto" |

Accanto a finestre e porte l'isolante gira verso il telaio ed è quasi sempre più sottile che sulla parete. Questi risvolti non sono contati come errori: escono come `NON VERIFICATO`, con il suggerimento di chiedere se il punto freddo attorno al telaio è stato verificato.

## Installazione

Scarica questo repository, comprimi la cartella `edilcad` in uno ZIP e caricalo come skill in Claude. In Claude Code basta copiarla in `~/.claude/skills/`.

Per usare gli script da soli:

```sh
pip install -r requirements.txt
python edilcad/scripts/controlla_dxf.py esempi/casa-con-errori.dxf esempi/casa-con-errori.json --pdf report.pdf
python edilcad/scripts/controlla_dxf.py dopo.dxf regole.json --confronta prima.dxf
python edilcad/scripts/quantita.py disegno.dxf regole.json --prima stato-di-fatto.dxf --csv computo.csv
python edilcad/scripts/controlla_dxf.py disegno.dxf regole.json --domande domande.pdf
python edilcad/scripts/sezioni.py disegno.dxf regole.json --pdf sezioni.pdf --dxf sezioni.dxf
python edilcad/scripts/converti_dwg.py disegno.dwg
python edilcad/scripts/legge10.py relazione.pdf --json legge10.json
python edilcad/scripts/indizi_portanti.py piani.json --pdf indizi.pdf
python edilcad/scripts/planimetria.py --help
```

## Dati e regole

Programma, Comune, Regione e tipo di intervento li indica chi usa la skill o si leggono dalla piantina. Le soglie nazionali sono state raccolte il 24/12/2026 e **non si aggiornano da sole**. In `edilcad/assets/norme/` ci sono le regole già lette, per ora Emilia-Romagna e Piacenza, con fonte, data e avvertenze. In parte provengono da letture automatiche: vanno ricontrollate sul testo ufficiale.

## Quanto è affidabile

`tests/errori_nascosti.py` genera piante casuali, in ognuna inserisce un errore e conta quanti ne vengono trovati: 25 tipi di errore, disegni in mm e cm, a contorni e a linee sciolte, anche ruotati.

| | Prima versione | Ora |
|---|---|---|
| Errori trovati | 246 su 300 | 1000 su 1000 |
| Piante corrette senza falsi allarmi | 24 su 24 | 80 su 80 |

Con **2-6 errori diversi nella stessa pianta** (`--insieme`) la prima esecuzione ne ha trovati 386 su 394: un dato sbagliato poteva spegnere un altro controllo. Dopo la correzione, 1589 su 1590 in 400 piante. L'unico mancante non era un errore: la finestra ridotta bastava per la stanza, ridotta anche lei.

**Va letto con prudenza.** Le piante sono inventate e regolari, e i controlli che mancavano sono stati aggiunti dopo aver visto quali errori sfuggivano. Su disegni veri, con layer confusi o errori di altro tipo, il risultato sarà peggiore. Il numero dice che i controlli esistenti funzionano, non che trovano ogni errore.

```sh
python tests/errori_nascosti.py 40 31415
python tests/errori_nascosti.py --insieme 150 2
```

Altre prove, con gli stessi limiti:

- **Ricalco con muri inclinati** (`tests/muri_obliqui.py`): 80 piante inventate, rovinate come vecchie scansioni. Muri pieni: 520 su 524 ritrovati, 4 proposte sbagliate. Muri a due linee: 486 su 524, 2 sbagliate; quasi tutti i mancanti sono tramezzi larghi 8 pixel.
- **Una scansione vera del 1975-76**, a mano, piegata e a bassa risoluzione, con un'ala inclinata: angolo trovato da solo, coperto tra il 65% e il 77% dei muri esterni e delle scale, con diversi falsi. Serve come base, non come ricalco finito.
- **Relazioni Legge 10 vere:** 8 relazioni pubbliche con stratigrafie, di quattro programmi. Tutte le schede lette; una sola, di pagina incompleta, segnalata come "non verificata".
- **Sezioni confrontate con quelle depositate** di un sottotetto vero (non ripubblicabile): cinque altezze ricalcolate entro 1 cm. Una sesta differisce di 4 cm, ma non si sa in quale punto esatto sia stata misurata.
- **Un appartamento intero** da un progetto pubblico veneto (documenti non ripubblicabili). Il ricalco copre il 95% dei muri della tavola originale e i m² coincidono con quelli scritti. La prima esecuzione ha dato 5 errori, di cui 4 falsi: ora corretti. Il confronto tra i documenti ha trovato, tra l'altro, un muro da 15 cm computato 1,5 cm e tre misure dell'abaco diverse dalla pianta.

## Limiti principali

- I DWG vengono convertiti da soli se c'è Node.js (LibreDWG, scaricato da npm al primo uso), `dwg2dxf` o ODA File Converter. Altrimenti serve un DXF.
- Il ricalco automatico riconosce muri dritti in qualsiasi direzione, non curvi. A due linee sfuggono i tramezzi larghi meno di circa 10 pixel: scansionare a risoluzione più alta. Porte e finestre dei fogli disegnati a mano vanno inserite a mano.
- Quali muri sono portanti non si può sapere da un disegno. `indizi_portanti.py` confronta più piani e dà solo indizi, mai una conferma.
- I risvolti accanto agli infissi si riconoscono solo se finestre e porte sono su un layer con un nome riconoscibile (per esempio "serramenti" o "infissi"). Un tratto di parete troppo sottile, lungo meno di 40 cm e attaccato a una finestra, esce come "non verificato" e non come errore.
- Per l'energia legge e confronta i valori scritti nella Legge 10 (PDF con testo selezionabile; formati provati: Edilclima, TerMus di ACCA, Mc4Suite, Blumatica Energy e un modulo dell'Emilia-Romagna). Non rifà il calcolo.
- Le quantità contano solo le stanze e i pacchetti indicati: niente impianti, sfridi, sporgenze del tetto e pezzi speciali. Con altezze variabili i m² delle pareti valgono solo dove l'altezza è nota.
- Le sezioni partono dalle falde dichiarate, non da un rilievo. Gronde, travi, solai senza spessore indicato e ciò che si vede oltre il taglio non sono disegnati. Niente modelli 3D.
- Non conosce ancora le regole dei luoghi di lavoro (D.Lgs. 81/2008) e controlla solo in parte i bagni accessibili.
- Non copre verifiche strutturali, acustica, antincendio, impianti, vincoli e deroghe.
- Se il report non segnala nulla, non significa che il progetto sia a norma. L'ultima pagina elenca cosa è stato controllato e cosa no.

## Contribuire

Servono soprattutto prove su casi reali e regole di altri Comuni, sempre con articolo, link e data. **Non caricare planimetrie con nomi, indirizzi o dati catastali.** Prove automatiche: `python -m unittest discover tests`.

## Licenza

La cartella `esempi/deposito-bricherasio` è CC BY 4.0, con dati del Comune di Bricherasio. Per tutto il resto: Copyright (C) 2026 SamueleFederici02. [AGPL-3.0](LICENSE): chi distribuisce una versione modificata, o la offre come servizio in rete, deve renderne disponibile il codice con la stessa licenza. Fornita senza alcuna garanzia.

## Crediti

Parte del metodo e degli spessori di linea deriva da [Autocad-MCP](https://github.com/U-C4N/Autocad-MCP); alcune indicazioni su CADCraft da [artcraft-skills](https://github.com/mroxso/artcraft-skills). Entrambi con licenza MIT: vedi [LICENZE.md](edilcad/LICENZE.md). Progetto indipendente, non collegato ad Autodesk, CADCraft, Anthropic o enti pubblici.
