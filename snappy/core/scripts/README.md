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

Il core fornisce operazioni e dati senza presentare finestre Qt.
