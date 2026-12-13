# Pre-registrazione: demo «controllalo adesso» su serie pubbliche (protocollo 1)

Scritta il 1 dicembre 2026, prima di qualunque backtest eseguito con questo protocollo.
Dopo la scrittura questo file non viene più modificato: il suo sha256 è in `preregistration.sha256`, e il file è impostato in sola lettura.

## 0. Dichiarazione di esposizione

Prima di questo protocollo ho eseguito una demo esplorativa il 1 dicembre 2026, intorno alle 16:15 UTC, con impostazioni diverse: 10 origini per partizione e, per Christmas, un comparatore annuale di 365 giorni.
In quella demo ho visto i risultati di tre serie: npm `react`, Wikipedia `en:Christmas` e PyPI `requests`.
Restano nell'elenco e nel conteggio N. Il loro esito sotto questo protocollo conta come quello di tutte le altre.
Per le altre serie non ho visto alcun risultato di backtest.

## 1. Serie candidate (25)

Scelte per riconoscibilità e per una stagionalità plausibile: settimanale per il traffico degli strumenti di sviluppo, annuale per le ricorrenze.
Nessuna serie di prezzi, criptovalute o titoli di borsa. Nessuna è scelta per un risultato atteso.

| # | Fonte | Serie | Motivo |
|---|---|---|---|
| 1 | npm | `react` | Libreria UI molto nota; download con ritmo settimanale (già vista, sezione 0) |
| 2 | npm | `typescript` | Compilatore presente in quasi ogni progetto web; ritmo settimanale da CI |
| 3 | npm | `vite` | Strumento di build molto diffuso; ritmo settimanale di sviluppo |
| 4 | npm | `express` | Framework server storico; download settimanali da CI |
| 5 | npm | `next` | Framework React molto usato; ritmo settimanale di sviluppo |
| 6 | npm | `vue` | Framework UI molto noto; ritmo settimanale |
| 7 | npm | `axios` | Client HTTP molto installato; download da CI |
| 8 | npm | `jest` | Test runner diffuso; ritmo settimanale da CI |
| 9 | npm | `eslint` | Linter molto diffuso; ritmo settimanale da CI |
| 10 | PyPI | `requests` | Libreria HTTP molto nota (già vista, sezione 0) |
| 11 | PyPI | `numpy` | Calcolo numerico; ritmo settimanale |
| 12 | PyPI | `pandas` | Analisi dati; ritmo settimanale |
| 13 | PyPI | `boto3` | SDK AWS; ritmo legato a CI e cloud |
| 14 | PyPI | `pytest` | Test runner Python; ritmo settimanale |
| 15 | PyPI | `django` | Framework web storico; ritmo settimanale |
| 16 | PyPI | `flask` | Microframework molto usato; ritmo settimanale |
| 17 | PyPI | `scipy` | Calcolo scientifico; ritmo settimanale |
| 18 | Wikipedia en | `en:Christmas` | Ricorrenza annuale (già vista, sezione 0) |
| 19 | Wikipedia en | `en:Halloween` | Ricorrenza annuale a data fissa (31 ottobre) |
| 20 | Wikipedia en | `en:Super_Bowl` | Finale annuale a inizio febbraio |
| 21 | Wikipedia en | `en:Black_Friday` | Ricorrenza annuale legata al Ringraziamento |
| 22 | Wikipedia en | `en:Thanksgiving` | Festività annuale a novembre |
| 23 | Wikipedia en | `en:Easter` | Festività annuale a data mobile |
| 24 | Wikipedia en | `en:Fourth_of_July` | Festività annuale a data fissa (4 luglio) |
| 25 | Wikipedia en | `en:Income_tax_in_the_United_States` | Scadenze fiscali annuali (aprile) |

## 2. Modello e comparatore

- **Modello:** Timestral 28M, default del prodotto (`DEFAULT_TIMESTRAL_MODEL = "28m"`). Checkpoint `mistralai/Timestral-28M`, revisione `49b26409ac87b5935539a5d8ffe7f397b720db47`, codice `a534bdbd244d64f3d9d743f46c7bf6fc330ed4ff`. Caricato solo dalla cache locale. Se non si carica, il protocollo si ferma: nessun altro modello lo sostituisce.
- **Comparatore:** seasonal naive con periodo 7, per tutte le serie (`baseline_period = 7`). Il prodotto raccomanda il periodo 7 per download e pageview.
- **Wikipedia, perché non un periodo annuale.** Un comparatore di 365 giorni non è valutabile con la regola del prodotto, che prende le origini più antiche di ciascuna partizione. Le 50 origini più antiche della partizione di esplorazione coprono circa 350 giorni, quindi hanno meno di 365 giorni di storia e risultano escluse. Per questo il comparatore è settimanale.
  Limite dichiarato: su eventi annuali un comparatore settimanale è debole. Un superamento significa «batte il naive stagionale settimanale», non «prevede meglio l'evento annuale».

## 3. Impostazioni del backtest

- **Orizzonte:** 7 giorni di periodi valutati. Con il ritardo di pubblicazione di 2 giorni del prodotto, i target valutati cadono a +3…+9 giorni dall'origine. I periodi già iniziati al momento dell'emissione vengono previsti ma non valutati.
- **Origini:** fino a 50 per partizione. Le partizioni sono 50/25/25 del calendario della serie; si prendono le origini più antiche di ciascuna partizione, con passo di 7 giorni (regola del prodotto).
- **Finestra di storia:** npm e Wikipedia dal 1 dicembre 2024 (730 giorni, come il default del connettore). PyPI: la finestra dell'API, circa 180 giorni.
- **Data di cattura, fissa:** 1 dicembre 2026, 23:00 UTC. Con questa cattura entrano i valori fino al 29 novembre. Il valore del 30 novembre, pubblicato il 2 dicembre, non entra né nella storia né nella valutazione.
- **Offset di emissione:** 0.

## 4. Criterio di successo (fisso, uguale per tutte le serie)

Una serie è **superata** se e solo se valgono tutte e tre le condizioni:

1. `relative_mae < 1` in ciascuna delle tre partizioni (exploration, selection, final). È il rapporto tra MAE del modello e MAE del comparatore, calcolato dal prodotto come media pesata per celle.
2. Almeno **N = 6** origini valutate in ciascuna partizione.
3. **Copertura dell'intervallo all'80%** compresa tra **70% e 90%**. È la quota delle celle valutate, nelle tre partizioni insieme, in cui il valore reale cade tra i quantili 0,1 e 0,9 prodotti dal modello. Se il modello non produce questi quantili esatti, la copertura non è valutabile e la serie non supera.

**Non superata:** qualunque condizione non valida, dati insufficienti, errore della fonte o del modello. Il motivo viene registrato.

Motivi dei valori. N = 6 è basso, ma è il minimo compatibile con la finestra di 180 giorni di PyPI, che dà circa 6 origini per partizione: un N più alto escluderebbe PyPI per costruzione. La copertura tra 70% e 90% è l'80% nominale ± 10 punti, con circa 40–350 celle per partizione.

## 5. Cosa viene riportato

- Tutte le 25 serie, anche quelle non superate, con per ogni partizione: `relative_mae`, origini valutate e copertura.
- Sempre il conteggio complessivo: «il criterio regge su X serie su 25 provate».
- Nessun sottoinsieme. Nessuna serie esclusa dopo il primo risultato.

## 6. Esecuzione e salvaguardie

- Un'unica esecuzione del protocollo. Un secondo giro, se serve, va dichiarato esplorativo e non vale per la demo.
- **Dati:** ogni serie viene scaricata una sola volta e salvata in `.local/demo-series/raw/`. Il backtest lavora solo dalla copia locale. Per le tre serie già viste uso la copia del ledger della demo esplorativa (stessa cattura del 1 dicembre), senza nuove richieste.
- **Servizi:** npm e Wikimedia in sequenza, con almeno 3 secondi tra una richiesta e l'altra. pypistats.org una volta al giorno per pacchetto: `requests` non viene riscaricata.
- **Holdout dei benchmark:** non usato. `benchmarks/` non viene toccato.
- **Codice:** i parametri di questo file sono fissati in `scripts/public_demo_series.py`. Se quel file cambia dopo questa data, la modifica va dichiarata nel report.

## 7. Fattibilità (non sono risultati)

Tempo di inferenza di Timestral 28M misurato su rumore sintetico, senza dati reali: caricamento circa 0,5 s, circa 0,01–0,02 s per previsione. Il modello emette le etichette di quantile `0.1` e `0.9`. Questo tempo non impone limiti al numero di origini.
