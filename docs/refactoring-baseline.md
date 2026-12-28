# Baseline di refactoring: core e MVC

Questa mappa descrive la struttura rilevata nel branch `refactor/mvc-solid-core`. È una ricognizione statica: non sono state eseguite suite né misurate copertura o risultati.

## Mappa delle dipendenze

- `snappy.core.snap` è il nucleo di dominio e persistenza degli snapshot. `domain.py` espone i modelli; `catalogue.py` e `manager.py` sono facciate pubbliche che assemblano servizi; `operations/` contiene i casi d’uso (catalogo, lifecycle, installazione, rimozione, sync, backup, transfer, ricerca); `storage/` gestisce layout, metadati, coordinamento, identità, archivi e journal. `models/` raccoglie configurazione, factory e stato. `copying/` e `copy_strategy.py` supportano le copie. L’API storica è esposta anche da `snappy.core.snap.__init__`.
- Gli altri pacchetti seguono una forma MVC, con dipendenze non completamente unidirezionali: `view/` usa modelli e utilità applicative; `controller/` collega viste, modelli e servizi; `model/` contiene modelli Qt e servizi applicativi, ma importa anche `application/`, `core.snap` e in alcuni flussi altri moduli del model. `domain/` contiene dati e definizioni di script riusabili. `application/` configura impostazioni, percorsi, logging e localizzazione, ma importa anche API di `core.snap` e `domain`.
- L’avvio parte da `snappy/main.py`: inizializza Qt e traduzioni, mostra lo splash, poi crea `DashboardController`. Quest’ultimo compone i controller di schermata, `DashboardModel`, `ScriptRuntime` e `DashboardView`. È quindi un punto di composizione centrale con molte dipendenze dirette.
- Gli script attraversano `domain/script_definitions.py` (tipi), `model/script_management/` (persistenza, validazione, runtime, esecuzione e scambio), `controller/script_workspace.py` e `controller/repositories.py`, e le viste in `view/`. `DashboardController` compone il runtime e collega il bridge agli altri controller. Le cartelle `docs/scripts-*.md` descrivono contratti di prodotto e persistenza rilevanti per questa area.

## Import, cicli e punti di accoppiamento

Nella scansione di `snappy/` non risultano chiamate a `importlib`, `import_module` o `__import__`: i caricamenti applicativi osservati sono import espliciti. In `main.py`, `install_extra_translators` viene importato localmente dentro `main()`; questo differisce dai cicli statici interni e non costituisce da solo un import dinamico per nome.

Nel core Snap esistono dipendenze interne da tenere distinte dai cicli tra macro-package. `catalogue.py` importa i servizi che compone; `manager.py` importa le implementazioni di operazione. `domain.py` importa primitive da `copying/`, `integrity.py` e `storage/`; alcuni moduli del core usano import locali per ritardare dipendenze, e `models/factories.py` dipende dai tipi del dominio. Questi sono accoppiamenti interni al core, non evidenza di un ciclo tra `core`, `model`, `controller` o `view`. Il grafo macro mostra invece `application -> core/domain`, `model -> application/core/domain` e `controller -> model/view/application/core`; `view` importa `model` e `application` in più schermate. Da questa sola mappa non si conclude che esista un ciclo macro: va verificato sul grafo completo degli import.

Le facciate `snappy.core.snap` e i moduli storici sono punti di compatibilità: il README del core dichiara che l’API pubblica resta disponibile tramite questi percorsi. I test `test/unit/core/snap/test_refactor_contracts.py` e `test_second_refactor_contracts.py` verificano esplicitamente simboli e import storici; ogni spostamento deve quindi considerare tali nomi come superficie pubblica.

Il refactoring deve inoltre considerare i nomi patchati dai test, perché molte suite sostituiscono simboli nel modulo che li usa. Esempi ispezionati: `snappy.controller.catalogue.confirm_operation`, `snappy.controller.backup.confirm_operation`, `snappy.controller.dashboard` e i relativi collaborator nei test di avvio/dashboard, `snappy.model.catalogue_config` e `snappy.model.script_management.execution_service` nei test d’esecuzione, oltre a `PySide6.QtCore.QEventLoop.exec` nei test dello splash. Le patch di `test/unit/core/snap/` spesso colpiscono moduli canonici come `snappy.core.snap.operations.backup.inventory` o metodi di storage/journal: non spostare i simboli senza aggiornare consapevolmente i contratti di test.

## Comandi e caratterizzazione presente

`.mk/dev.mk` definisce `make test` come `uv run pytest $(TESTS_PATH)`; `TESTS_PATH` è `test` in `project.mk`. Sono inoltre definiti `test-cov`, `test-cov-verify`, `lint`, `format-check` e `type-check`. CI usa `uv run pytest $(TESTS_PATH)` come comando predefinito (`CI_TEST_COMMAND` in `project.mk`). Questa sezione documenta i comandi configurati, non un’esecuzione in questa ricognizione.

La suite è organizzata in `test/unit/`, `test/integration/`, `test/e2e/` e `test/manual/`. L’ispezione mostra una caratterizzazione ampia di `core.snap` (incluse transazioni, journal, storage, backup, installazione e contratti d’import compatibili), oltre a test unitari per script, esecuzione e controller e scenari end-to-end Qt. I gap osservabili per questo refactoring sono più specifici:

- Non è emerso un test di architettura che imponga direzione delle dipendenze o assenza di cicli tra `application`, `controller`, `domain`, `model`, `view` e `core`.
- I contratti di import espliciti individuati coprono il core Snap; non è emersa una caratterizzazione equivalente dei percorsi d’import pubblici per i macro-package MVC.
- I test Qt e d’integrazione esistenti verificano flussi selezionati; dall’ispezione dei file non si può dedurre una copertura completa delle combinazioni di composizione di `DashboardController` o dei confini vista-modello-controller.
- La suite caratterizza diverse dipendenze tramite monkeypatch e `patch`, ma non è emerso un inventario testato e stabile di tutti i simboli patchabili; gli esempi sopra sono punti di attenzione, non un elenco esaustivo.

Questi sono limiti di caratterizzazione dedotti dall’organizzazione e dai riferimenti trovati, non difetti funzionali dimostrati. La baseline resta da integrare con eventuali risultati d’esecuzione comunicati separatamente.

## Risultati registrati su `8c35009`

I gap e la ricognizione sopra si riferiscono al commit `8c35009`. Su macOS Darwin arm64, Python 3.13.9 e PySide6 6.11.2, `make ci-test` è terminato con exit 0: 1700 passed, 2 skipped, 13 warnings in 110.98 s (pytest 9.1.1). `make ci-quality` è terminato con exit 2: lint e format sono passati su 502 file; `ty` ha riportato 11 diagnostiche nel core Snap, ai punti `integrity.py:133`, `operations/search/matching.py:305`, `storage/archives/contents.py:59,154`, `storage/coordination.py:502,503`, `storage/journal/edits.py:214,234`, `storage/journal/models.py:207`, `storage/journal/swaps.py:644` e `storage/metadata.py:170`. Queste sono registrazioni dei risultati forniti per il commit indicato, non esiti di verifiche eseguite durante la redazione.
