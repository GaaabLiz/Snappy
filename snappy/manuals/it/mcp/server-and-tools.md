# Collegare un client MCP e usare gli strumenti

Snappy espone il catalogo attivo tramite un server locale Model Context Protocol con trasporto Streamable HTTP. L'endpoint predefinito è `http://127.0.0.1:8765/mcp`. Il server è disattivato per impostazione predefinita e resta in ascolto sull'indirizzo di loopback locale. I client devono inviare un token bearer valido.

## Autorizzare un client

1. Apri **Impostazioni → MCP** e attiva **Abilita server MCP**.
2. Controlla l'endpoint. Con **Porta MCP → Modifica** puoi scegliere una porta da 1024 a 65535.
3. In **Accesso client MCP**, premi **Crea token**, inserisci un nome e salva il token nella configurazione protetta del client. Snappy lo mostra una volta sola e può copiarlo negli appunti.
4. Configura il client per usare Streamable HTTP sull'endpoint e inviare `Authorization: Bearer <token>`.
5. Apri **MCP** in Snappy per controllare lo stato del server e le richieste recenti.

Riutilizzare un nome client sostituisce il token e invalida la credenziale precedente. Usa **Revoca token** quando vuoi rimuovere l'accesso a un client. Proteggi il token come una credenziale. Lo strumento `install_snapshot` può scrivere nelle cartelle locali associate e richiede il flusso di conferma di Snappy.

## Riferimento ed esempi degli strumenti

Ogni strumento accetta un oggetto JSON di argomenti convalidato. `snapshot_id` è un ID non vuoto lungo al massimo 255 caratteri. `offset` predefinito: 0 e non può essere negativo; `limit` predefinito: 50 e deve essere da 1 a 200. I risultati paginati riportano il totale e, se restano elementi, `next_offset`: usalo nella chiamata successiva. `search_snapshot_content` limita inoltre `offset` a 10.000. Sostituisci gli ID e i nomi di esempio con valori restituiti da Snappy.

| Strumento | Argomenti ed esempio | Risultato ed effetto |
|---|---|---|
| `list_snapshots` | `offset`, `limit`; `{"offset":0,"limit":25}` | Metadati degli snapshot, totale, ID non leggibili ed eventuale stato parziale del catalogo. |
| `list_tags` | `offset`, `limit`; `{"offset":0,"limit":25}` | Tag ordinati per numero di snapshot associati, totale e ID non leggibili. |
| `get_catalogue_summary` | `tag_limit` predefinito 10 e `backup_limit` 5; ciascuno da 0 a 100. `{"tag_limit":10,"backup_limit":5}` | Numero di snapshot, tag più usati, backup recenti e stato parziale. |
| `get_catalogue_health` | Nessun argomento; `{}` | Verifica attuale dell'accesso al catalogo e diagnosi dell'ultimo aggiornamento nella dashboard. |
| `get_mcp_activity` | `limit` predefinito 20, massimo 200; `{"limit":20}` | Totale richieste, conteggi per strumento, stato e durata delle richieste recenti. |
| `get_active_operations` | Nessun argomento; `{}` | Operazioni correnti sul catalogo nella dashboard, fasi, orari di avvio e avanzamento disponibile. |
| `refresh_catalogue` | Nessun argomento; `{}` | Richiede l'aggiornamento della dashboard. Cambia i dati caricati, non il contenuto degli snapshot. |
| `get_snapshot` | `snapshot_id`; `{"snapshot_id":"id-da-lista-snapshot"}` | Metadati, campi personalizzati e cartelle associate di uno snapshot. |
| `list_snapshot_files` | `snapshot_id`, `offset`, `limit`; `{"snapshot_id":"id-da-lista-snapshot","offset":0,"limit":50}` | Percorsi archiviati relativi, tipi delle voci, totale e paginazione. Riavvia la paginazione se cambia lo snapshot. |
| `list_snapshot_backups` | `snapshot_id`, `offset`, `limit`; `{"snapshot_id":"id-da-lista-snapshot","offset":0,"limit":50}` | Nomi, tipi, date e indicatori di esportazione degli archivi, con paginazione. |
| `search_snapshot_content` | `query` da 1 a 2048 caratteri; `mode` è `text` (predefinito) o `regex`; `target` è `content` (predefinito) o `name`; `snapshot_ids` facoltativo, massimo 100; `offset` da 0 a 10.000; `limit`. `{"query":"settings","mode":"text","target":"name","snapshot_ids":["id-da-lista-snapshot"],"offset":0,"limit":25}` | Nomi o contenuti corrispondenti con percorsi, numeri di riga e anteprime; include errori di scansione e paginazione. Ometti gli ID per cercare tutto il catalogo attivo. |
| `search_snapshot_metadata` | `query`, `platform`, `tags`, `author` e filtri data sono facoltativi. Ogni testo deve avere da 1 a 255 caratteri; `platform` è esatta; tutti i tag esatti forniti devono corrispondere (massimo 50); `query` e `author` cercano sottostringhe. `created_from`, `created_to`, `modified_from`, `modified_to` sono date inclusive (`YYYY-MM-DD`). I filtri forniti si combinano con AND; più `offset`, `limit`. `{"platform":"Windows","tags":["lavoro"],"modified_from":"2026-12-01","offset":0,"limit":25}` | Metadati che soddisfano tutti i filtri, totale, ID non leggibili e paginazione. |
| `compare_snapshot` | `before_backup` e `after_backup` sono obbligatori: nomi di archivi nella directory backup configurata, da 1 a 255 caratteri ciascuno. `include_diff` predefinito false; `offset`, `limit`. `{"before_backup":"prima.zip","after_backup":"dopo.zip","include_diff":true,"offset":0,"limit":25}` | Percorsi aggiunti, rimossi e modificati con conteggi; può includere differenze testuali unificate per i file modificati nella pagina. |
| `compare_snapshot_to_source` | `snapshot_id`, `offset`, `limit`; `{"snapshot_id":"id-da-lista-snapshot","offset":0,"limit":50}` | Confronta i dati archiviati con le cartelle locali associate attuali e restituisce conteggi, percorsi, problemi di scansione e paginazione. |
| `install_snapshot` | `snapshot_id`; `{"snapshot_id":"id-da-lista-snapshot"}` | Richiede il normale flusso di installazione e conferma nell'app. La conferma può scrivere nelle cartelle locali associate. |
| `verify_snapshot_integrity` | `snapshot_id`; `{"snapshot_id":"id-da-lista-snapshot"}` | Stato di integrità dei dati archiviati e numero di associazioni senza manifest. |
| `find_missing_sources` | `snapshot_id` facoltativo, `offset`, `limit`; `{"snapshot_id":"id-da-lista-snapshot","offset":0,"limit":50}` | Controlla accesso alle cartelle originali o mappate e restituisce problemi e numero controllato. Ometti l'ID per esaminare tutti gli snapshot. |
| `find_empty_or_unavailable_snapshots` | `offset`, `limit`; `{"offset":0,"limit":50}` | Trova snapshot senza file e snapshot con contenuto non accessibile, con stati e conteggi separati. |

## Procedure pratiche

1. Inizia con `get_catalogue_health`. Se la dashboard può contenere dati non aggiornati, chiama `refresh_catalogue`, attendi con `get_active_operations` che l'aggiornamento sia finito e controlla di nuovo lo stato.
2. Usa `list_snapshots`, apri un risultato con `get_snapshot` e consulta percorsi o archivi con `list_snapshot_files` e `list_snapshot_backups`. Continua le pagine usando `next_offset`.
3. Usa `search_snapshot_metadata` per nome, autore, piattaforma, tag o intervalli di date. Con `search_snapshot_content`, `target:"name"` cerca i percorsi e `target:"content"` cerca il testo archiviato. Inizia con `mode:"text"`; usa `regex` soltanto con un'espressione valida. Gli ID restringono la scansione.
4. Confronta uno snapshot con le cartelle locali attuali usando `compare_snapshot_to_source`. Per confrontare due versioni ZIP, recupera i nomi con `list_snapshot_backups`, poi chiama `compare_snapshot`; imposta `include_diff` per includere una patch testuale nella pagina.
5. Prima di recuperare dati, chiama `verify_snapshot_integrity` e, se serve, `find_missing_sources` o `find_empty_or_unavailable_snapshots`. Per installare, chiama `install_snapshot`, leggi conferma e destinazioni in Snappy e conferma l'operazione nell'app.
6. Controlla l'uso dei client con `get_mcp_activity`. Se una ricerca è rifiutata perché tutti gli slot sono occupati, attendi e riprova; **Ricerche MCP simultanee** controlla il numero degli slot.

Ogni richiesta viene registrata nella cronologia MCP quando lo storage è disponibile. Cancella la cronologia da **Impostazioni → MCP**. Considera `install_snapshot` uno strumento di scrittura anche se l'app richiede comunque la conferma dell'utente.
