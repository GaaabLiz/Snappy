# Core Scripts

Il package `snappy.core.scripts` contiene il dominio Scripts e i servizi sulle definizioni, indipendenti dall’interfaccia Qt. Questa mappa mostra dove trovare ogni responsabilità.

| Sottopackage | Responsabilità |
| --- | --- |
| `domain`, `serialization`, `validation` | Modello delle risorse, conversione JSON e controlli di definizioni e riferimenti. |
| `dependencies`, `graph` | Relazioni tra risorse. `graph` descrive porte e collegamenti e ne verifica la struttura. |
| `definitions` | `store` gestisce l’archivio, `journal` le transazioni e `draft` le bozze. |
| `editing` | `session` gestisce la sessione di modifica. `variables` e `templates` curano i rispettivi editor. `nodes` modifica i parametri e le espressioni dei nodi. `template_copy` prepara una copia senza pubblicarla. La risoluzione delle azioni avviene a runtime, fuori dall’editor. |
| `repositories` | `checkout` prepara il contenuto locale, `content` legge e compone risorse, `edits` applica modifiche, `journal` coordina transazioni, `operations` raccoglie i casi d’uso e `templates` gestisce i template del repository. `repositories.exchange` integra lo scambio con un repository. |
| `exchange` | `files` gestisce i documenti di scambio, `preparation` li prepara e `importing` importa le risorse. È distinto da `repositories.exchange`. |
| `storage` | `paths` raccoglie i percorsi gestiti e `locking` coordina l’accesso ai dati. |
| `history` | `store` salva lo storico locale, `inspection` ne legge le esecuzioni e `retention` applica le regole di conservazione. |
| `recovery` | `publication` e `deferred` coordinano pubblicazione e completamento differito. `tree_publication`, `tree_versions` e `tree_cleanup` gestiscono pubblicazione, versioni e pulizia degli alberi. `sources` individua i dati per il recupero. `cleanup` e `maintenance` gestiscono pulizia e manutenzione. |
| `actions` | `files`, `file_rules` e `file_target` definiscono le operazioni e le destinazioni sui file. `local_copy` gestisce le copie locali, `archives` gli archivi e `shell` prepara l’esecuzione di comandi. Il runner Qt resta in `snappy.model.scripts`. |
| `execution` | `engine.ExecutionEngine` governa il ciclo di vita usando uno scheduler iniettato, callback dell’observer e un executor conforme a `execution.contracts`. `scheduling` suddivide il lavoro in segmenti, `interaction` gestisce gli input, `directory` prepara la directory, `preparation` raccoglie i dati d’avvio, `output` gestisce i risultati e `resolution` risolve le azioni. |
| `catalogue`, `events` | `catalogue.access`, `catalogue.associations` e `catalogue.backup` gestiscono accesso, associazioni e backup dei cataloghi. `events.capture` acquisisce gli eventi in ingresso. |

Il core fornisce operazioni e dati senza presentare finestre Qt.

## Integrazione MVC

`model.scripts` ospita l’adattamento Qt per esecuzione, pool, shell, eventi, consegna e manutenzione. `workspace.ScriptModel` e `controller.scripts.controller.ScriptController` sostituiscono il runtime precedente. `view.scripts.notifications.py` presenta le notifiche. Nel core, `events.dispatch`, `events.producers` e `catalogue.events` gestiscono distribuzione e produzione degli eventi del catalogo.
