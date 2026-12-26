# Prova completa su un progetto pubblico

Dai documenti alle quantità, su un piccolo edificio comunale: un deposito a cui si aggiungono uno spogliatoio e due servizi igienici.

![Punti da chiarire](domande.png)

## Fonte e licenza

Disegni e valori sono **ricavati** dal progetto esecutivo pubblicato dal Comune di Bricherasio (TO), [delibera di Giunta 36/2023](https://comune.bricherasio.to.it/en-us/amministrazione/delibere-di-giunta/2023/approvazione-progetto-esecutivo-degli-interventi-di-ristrutturazione-e-riqualificazione-immobili-587809-1-801a6305ce0b602916606e4b31053ad9), con [licenza CC BY 4.0](https://comune.bricherasio.to.it/it-it/note-legali), letta il 26/12/2026. Modifiche: la pianta è stata ridisegnata da zero dalle quote; report, tavola delle domande e quantità sono elaborazioni di EdilCad. I file di questa cartella restano sotto [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/deed.it). Il Comune e il progettista non hanno partecipato alla prova né l'hanno approvata.

I PDF originali non sono copiati qui: si scaricano dalla pagina della delibera.

## Come è stata fatta

1. **Documenti:** il capitolato di questo appalto contiene regole generali, non gli spessori. Quelli stanno nella Legge 10 e nella tavola strutture.
2. **Disegno:** stato di fatto e progetto ridisegnati dalle quote scritte e dalla Legge 10.
3. **Controllo:** spessori, porte, altezze, confronto prima e dopo.
4. **Quantità:** calcolate e salvate **prima** di aprire il computo. Un'anteprima di alcune voci era però già stata letta durante la ricerca del progetto: la prova non è del tutto alla cieca.
5. **Confronto** con computo e tavole vettoriali.

## Risultati

**Disegno.** Stato di fatto: 23 vertici su 24 entro 1 cm dalla tavola originale; l'altro è sulla curva dello spigolo. Progetto: 51 su 58 entro 2 cm; gli altri sono sulla curva, sui bordi dell'isolante alla porta e sulla porta del servizio pubblico, dove quota scritta e disegno non coincidono.

**Quantità.** Sono anche nel report, alla pagina "Misure e quantità".

![Misure e quantità](misure.png)

| Voce | EdilCad | Computo | Perché differiscono |
|---|---|---|---|
| Cappotto da 14 cm | 13,17 m² | 15,40 m² | altezza 2,70 o 2,80 m; porta non tolta nel computo |
| Pareti in forati, tutte | 24,71 m² | 32,10 m² | altezza 2,70 o 3,00 m; porte non tolte; tramezzi lunghi 2,39 o 2,60 m |
| Muro in Poroton da 25 cm | 16,94 m² | 15,40 m² | altezza 3,08 o 2,80 m |
| Pavimento e controsoffitto dei servizi | 12,43 m² | 14,30 m² | il computo usa un rettangolo da 2,60 × 5,50 m, tramezzi compresi |
| Taglio del muro portante | 1,36 m³ | 2,16 m³ | luce netta della porta, o foro più largo per il telaio in acciaio |

Le lunghezze delle pareti coincidono, tranne quella dei tramezzi. Pavimento e controsoffitto sono stati aggiunti dopo aver letto il computo. Contano soprattutto altezze e modo di togliere i vani: vanno decisi prima di confrontare due computi.

**Differenze tra i documenti:** sono gli otto punti della tavola in alto. Sono domande, non errori accertati: la spiegazione può stare in documenti non letti.

**Sicurezza:** il controllo si è fermato sull'apertura nel muro a sud. La tavola delle demolizioni la indica come muratura portante, e il progetto strutturale c'è.

## Cosa non è stato controllato

Strutture, impianti, antincendio, acustica, regolamento edilizio comunale e regole dei luoghi di lavoro. Il servizio accessibile è controllato solo in parte, con misure prese dai simboli dei sanitari: spazio di manovra, maniglioni e altezze restano da vedere.

## Ripetere la prova

```sh
cd esempi/deposito-bricherasio
python ../../edilcad/scripts/controlla_dxf.py progetto.dxf regole.json --confronta stato-di-fatto.dxf --legge10 legge10.json --pdf report.pdf --domande domande.pdf
python ../../edilcad/scripts/quantita.py progetto.dxf regole.json --prima stato-di-fatto.dxf --csv quantita.csv
```
