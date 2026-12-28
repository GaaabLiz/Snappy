# Scripts v2 — contratto della fase 1

Il dominio `snappy.core.scripts.domain` e i moduli `snappy.core.scripts.serialization` e `snappy.core.scripts.validation` sono indipendenti da Qt e dall'archivio v1. Non attivano script, aprono cataloghi o effettuano I/O. La persistenza e l'integrazione con l'appartenenza a cataloghi e profili reali sono responsabilità delle fasi successive.

## Come leggere le classi

- `Variable` descrive un valore riutilizzabile; `Command` descrive un comando di shell che può usare variabili. I comandi sono dati: leggerli non li esegue.
- `Script` è la definizione salvata. Contiene nodi con ID stabili: i `Trigger` indicano come si avvia e le `Action` indicano cosa eseguire, nell'ordine della lista. `FileTarget` descrive dove cercare il file su cui agisce un nodo, senza aprirlo.
- `Execution` rappresenta una singola esecuzione e i suoi `ActionResult`: è separata dalla definizione e rimane locale. `EventContext` contiene i dati dell'evento che ha provocato l'avvio.
- `Exchange` raccoglie una risorsa e le eventuali dipendenze condivise. `Repository` contiene soltanto i metadati condivisi del repository.

Il modulo `serialization` converte queste definizioni in JSON UTF-8 e ricostruisce le definizioni dal JSON. In precedenza lo chiamavo “codec”: qui significa soltanto questa conversione nei due sensi, senza accesso ai file né esecuzione di comandi.

Una `ValidationProblem` è un problema individuato durante un controllo, per esempio un comando mancante. Contiene un codice, l'identità della risorsa e, quando applicabile, gli ID del nodo e del trigger coinvolti. Non è una issue di GitHub: permette all'interfaccia di mostrare insieme più problemi da correggere.

## Documenti JSON

UTF-8, schema `1`, chiavi ordinate, indentazione di due spazi e newline finale. Un documento contiene `schema_version`, `resource_type` e `data`. I tipi sono `variable`, `command`, `script`, `repository`; quest'ultimo è il contenuto di `repo.json`. I timestamp sono ISO 8601 UTC con suffisso `Z`. Campi sconosciuti, tipi scorretti, chiavi duplicate e versioni sconosciute sono rifiutati. I file di esempio accanto a questo documento sono contratti verificati dai test.

Un nodo ha `id`, `name`, `description`, `category`, `type` e `parameters`. Le categorie sono `trigger` e `action`; i tipi sono `manual`, `automatic`, `replace_text`, `replace_regex`, `set_ini`, `set_json`, `create_backup` e `run_command`. La lista `nodes` conserva l'ordine; gli ID dei nodi sono univoci nello script. `set_json.value` conserva il tipo JSON, inclusi oggetti e array.

Il documento `exchange` ha `resource` e liste `commands` e `variables`: tutte le risorse annidate hanno la propria versione e discriminante. Le liste possono essere vuote. `shared_variable` omette valore e storico per default e consente di selezionare il valore e singole voci. L'assenza del campo `value` significa da impostare; `""` è un valore condiviso. `null` non rappresenta una variabile omessa. Le esecuzioni sono modellate nel dominio ma non fanno parte dei documenti scambiabili.

## Validazione

`deserialize_resource` e `serialize_resource` effettuano la verifica strutturale; `find_reference_problems` elenca comandi e variabili mancanti senza rifiutare i template. `find_local_problems` aggiunge i requisiti per il salvataggio, con messaggi correlati agli ID dei nodi e dei trigger. Le opzioni `available_shells` e `available_catalogues` permettono al chiamante di verificare le risorse locali conosciute: se omesse, tali controlli non vengono eseguiti. La funzione non accede al filesystem e non certifica identità, disponibilità o esistenza futura dei file. `validate_filenames` controlla nomi e collisioni portabili; la validazione della struttura effettiva del checkout appartiene alla fase Git.

I percorsi file relativi sono validati sintatticamente, ma risolti al momento d'uso. Le destinazioni distinguono file locali, cartella di lavoro e cartella associata a snapshot configurato, evento o installazione. Le azioni con snapshot configurato richiedono un filtro automatico dello stesso catalogo; le associazioni dell'installazione richiedono il trigger installazione. Le azioni basate sullo snapshot dell'evento non sono compatibili con Play o con eventi che non garantiscono uno snapshot disponibile.

`EventContext` separa lo snapshot sorgente e il risultato della duplicazione, conserva identità e tag acquisiti prima dell'eliminazione e registra le associazioni effettive dell'installazione. Per la cancellazione di un backup conserva l'ID del backup e l'ID dello snapshot associato anche se i metadati dello snapshot non sono più disponibili. `EVENT_CAPABILITIES` definisce le disponibilità garantite per ogni evento; la fase 6 collega questo contratto ai produttori.

Per il salvataggio coordinato, le revisioni e il recupero, vedere `docs/scripts-storage.md`.
