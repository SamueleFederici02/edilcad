# Spessori di linea

Serie ISO 128 in mm: 0,13 · 0,18 · 0,25 · 0,35 · 0,50 · 0,70 · 1,00 · 1,40 · 2,00.
Nel DXF sono centesimi di mm (50 = 0,50). -1 = DaLayer, -2 = DaBlocco, -3 = Predefinito: **-3 non è DaLayer**.

Proposta di partenza per piante e sezioni 1:50 (convenzione modificabile, non obbligo di legge; vince lo standard dello studio):

| Layer | Uso | mm |
|---|---|---|
| A-MURO-PORT-* | muri portanti sezionati | 0,50 |
| A-MURO-TRAM-* | tramezzi e tamponamenti sezionati | 0,35 |
| A-ISOL-* | isolanti | 0,18 |
| A-FINIT-* | intonaci, rivestimenti | 0,18 |
| A-INFISSI | porte e finestre | 0,25 |
| A-NASCOSTE | linee nascoste, tratteggiate | 0,25 |
| A-ASSI | assi, tratto-punto | 0,18 |
| A-QUOTE | quote | 0,18 |
| A-TESTI | testi | 0,25 |
| A-RETINI | campiture | 0,13 |

Colore, tipo linea e spessore vanno assegnati al layer; gli oggetti restano DaLayer. Usare colori leggibili su sfondo nero e bianco: 7 per i muri portanti, 3 per i tramezzi, 30 per gli isolanti, 4 per gli infissi, 8 per quote e locali. Evitare 250-252, quasi invisibili sullo sfondo nero dei CAD. Nulla sul layer 0, tranne il contenuto dei blocchi.

I valori per nascoste, assi, quote, testi, retini e contorni principali derivano dai modelli di Autocad-MCP (vedi `LICENZE.md`); layer e valori per muri, isolanti e infissi sono aggiunte di questa skill.
