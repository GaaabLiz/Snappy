# Architettura di Snappy

Snappy adotta MVC. Il Model comprende il dominio indipendente da Qt in `snappy/core` e la sua integrazione osservabile in `snappy/model`. Il bootstrap e le risorse appartengono a `snappy/application`.

## Responsabilità e dipendenze

- `snappy/view` contiene widget e finestre Qt. Visualizza lo stato e inoltra le azioni dell’utente.
- `snappy/controller` collega viste e modelli, coordina i flussi e gestisce segnali e navigazione.
- `snappy/model` espone dati e stato osservabile, coordina task e runner Qt e prepara le operazioni per i controller.
- `snappy/core` contiene regole e servizi applicativi indipendenti dalla UI, con dipendenze esplicite verso le porte necessarie.
- `SnappyData` è definito in `snappy/model/dashboard.py`. `SnappySnapshotData` è definito in `snappy/model/catalogue/data.py`. I tipi dell’editor Scripts sono in `snappy/model/scripts/editor.py`.

La View emette un segnale e il Controller invoca il Model tramite la sua API pubblica. Il Model comunica stato ed esiti tramite segnali. La View non importa Controller e non accede agli store. Il Model non importa Controller, View o widget. Il core riceve la configurazione come argomento e non importa Qt, MVC o `application`. Il motore `core/snap` resta indipendente dagli altri sottosistemi.

Per accedere ai servizi usare i punti di ingresso pubblici.

```python
from snappy.core.scripts import ExecutionEngine
from snappy.core.scripts.definitions import DefinitionStore
from snappy.core.history import ActionType
```

## Principi di progettazione

Applicare SOLID assegnando a ogni componente una responsabilità precisa. Per estendere il motore aggiungere handler dedicati. Fornire al chiamante un contratto minimo e iniettare le implementazioni tramite costruttori o callback. Un executor simulato deve rispettare gli stessi comportamenti di quello reale per avanzamento, errori e annullamento.

PylizLib è un confine di infrastruttura. Snappy usa le sue primitive per operazioni Qt, file e shell quando appropriato. Il motore e il dominio degli snapshot appartengono a Snappy. Le regole e i tipi specifici di Snappy restano nel repository Snappy. Quando una funzione PylizLib serve a un servizio, preferire una dipendenza esplicita e iniettabile, così i test possono fornire probe o implementazioni controllate.

## Convenzioni

Organizzare i moduli per responsabilità e flusso, non creare contenitori generici per pochi metodi. Usare tipi di dominio leggibili invece di dizionari con chiavi implicite. Mantenere I/O e operazioni lente fuori dal thread grafico con task o worker. Comunicare avanzamento, annullamento ed errori attraverso i contratti già usati dal relativo flusso. I test devono usare profili e directory temporanei, senza dati utente o cataloghi reali.

## Aggiungere una funzione

1. Definire i dati e i contratti nel dominio o nel servizio `snappy/core` responsabile.
2. Aggiungere o aggiornare il model per esporre stato, risultati e segnali osservabili.
3. Collegare l’interazione nel controller e presentarla nella view.
4. Aggiungere test unitari al servizio e ai model, poi test d’integrazione o E2E quando il flusso attraversa più livelli.

## Aggiungere una nuova azione Scripts

Per una nuova azione Scripts, aggiungere il tipo in `snappy/core/scripts/domain.py` e il relativo handler in `snappy/core/scripts/actions/`, quindi collegare l’handler nel metodo `dispatch` di `snappy/core/scripts/execution/dispatch.py`. Aggiornare serializzazione e validazione in `snappy/core/scripts/serialization.py` e `snappy/core/scripts/validation.py` quando il nuovo tipo richiede un formato o regole proprie. Collegare configurazione e rappresentazione nel model `snappy/model/scripts/editor.py` e nelle viste `snappy/view/scripts/nodes/` o `snappy/view/scripts/editor/`. Aggiungere test per registrazione, validazione, input errati, annullamento e risultato in `test/unit/`.

## Test e CI

I test in `test/unit/architecture/` analizzano le dipendenze con AST e importano il core in un processo isolato con Qt bloccato. Per eseguire solo questi controlli usare `uv run pytest test/unit/architecture`.

Eseguire `make ci-quality` per lint, formato e tipi, poi `make ci-test` per la suite completa. Per verificare la distribuzione eseguire `make build` in un checkout pulito e poi `make ci-smoke-build`. La matrice multipiattaforma è descritta in [CI/CD](ci-cd.md).
