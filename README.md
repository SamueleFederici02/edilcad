# EdilCad

Una skill per Claude che disegna, ricalca e controlla piante edilizie italiane, con il programma CAD che usi già.

> **Versione sperimentale.** Provata su disegni e scansioni inventati e, per disegno e salvataggio, dentro CADCraft su Windows, sia dalla finestra sia via MCP. Provata anche su un caso reale: ricalco di un vecchio foglio confrontato con il rilievo, demolizioni, isolanti, altezze di un sottotetto e superfici su DWG di studio. Un solo caso non basta a garantire i risultati. Non certifica la conformità alla legge e non sostituisce un tecnico abilitato. **Non usarla per decidere se un muro o un pilastro si può togliere.**

![Report di esempio](esempi/report.png)

## Cosa fa

- **Controlla gli spessori** di muri, tramezzi e isolanti misurandoli sul DXF e confrontandoli con il capitolato.
- **Cita la fonte di ogni errore:** legge e articolo, regola locale o voce di capitolato.
- **Ferma le modifiche alle strutture:** confronta il disegno prima e dopo e segnala muri portanti e pilastri tolti o ridotti.
- **Ricalca una planimetria** da PDF o immagine, riconosce muri, porte e finestre e la sovrappone al foglio per trovare ciò che manca.
- **Verifica** altezze, superfici, porte e rapporti aeroilluminanti.
- **Calcola** superficie calpestabile, stima catastale e quantità.

![Ricalco di esempio](esempi/ricalco.png)

## Installazione

Scarica questo repository, comprimi la cartella `edilcad` in uno ZIP e caricalo come skill in Claude. In Claude Code basta copiarla in `~/.claude/skills/`.

Per usare gli script da soli:

```sh
pip install -r requirements.txt
python edilcad/scripts/controlla_dxf.py esempi/casa-con-errori.dxf esempi/casa-con-errori.json --pdf report.pdf
python edilcad/scripts/controlla_dxf.py dopo.dxf regole.json --confronta prima.dxf
python edilcad/scripts/quantita.py disegno.dxf regole.json --csv computo.csv
python edilcad/scripts/planimetria.py --help
```

## Dati e regole

Programma, Comune, Regione e tipo di intervento li indica chi usa la skill o si leggono dalla piantina. Le soglie nazionali sono state raccolte il 24/12/2026 e **non si aggiornano da sole**. In `edilcad/assets/norme/` ci sono le regole già lette, per ora Emilia-Romagna e Piacenza, con fonte, data e avvertenze. In parte provengono da letture automatiche: vanno ricontrollate sul testo ufficiale.

## Limiti principali

- Serve un DXF: i DWG vanno convertiti.
- Il ricalco automatico riconosce solo muri orizzontali e verticali. Da una planimetria non si capisce quali muri sono portanti.
- Non copre verifiche strutturali, acustica, antincendio, nuove costruzioni dal punto di vista energetico e deroghe.
- Se il report non segnala nulla, non significa che il progetto sia a norma.

## Contribuire

Servono soprattutto prove su casi reali e regole di altri Comuni, sempre con articolo, link e data. **Non caricare planimetrie con nomi, indirizzi o dati catastali.** Prove automatiche: `python -m unittest discover tests`.

## Licenza

Copyright (C) 2026 SamueleFederici02. [AGPL-3.0](LICENSE): chi distribuisce una versione modificata, o la offre come servizio in rete, deve renderne disponibile il codice con la stessa licenza. Fornita senza alcuna garanzia.

## Crediti

Parte del metodo e degli spessori di linea deriva da [Autocad-MCP](https://github.com/U-C4N/Autocad-MCP); alcune indicazioni su CADCraft da [artcraft-skills](https://github.com/mroxso/artcraft-skills). Entrambi con licenza MIT: vedi [LICENZE.md](edilcad/LICENZE.md). Progetto indipendente, non collegato ad Autodesk, CADCraft, Anthropic o enti pubblici.
