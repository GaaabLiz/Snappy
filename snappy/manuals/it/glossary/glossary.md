# Glossario Snappy

| Termine | Significato |
|---|---|
| Snapshot | Acquisizione nominata di cartelle locali selezionate e relativi metadati. Vedi [creazione di uno snapshot](../snapshots/create-edit.md). |
| Catalogo | Directory e insieme caricato in cui Snappy conserva i dati degli snapshot. |
| Backup | Archivio di sicurezza separato della directory di uno snapshot o delle cartelle locali associate. |
| Installazione | Copia uno snapshot salvato nelle destinazioni locali associate; può sostituire o svuotare file locali. |
| Ripristino | Rimette un backup nel catalogo o nelle destinazioni locali originali. |
| Recupero | Ripristina un backup di cartelle associate in un'altra cartella scelta. |
| Cartella associata | Percorso locale registrato nello snapshot e usato per confronti e installazioni. |
| Confronto | Rapporto su file aggiunti, modificati e rimossi tra dati salvati e sorgenti locali attuali. |
| Integrità | Controllo dei manifest di integrità disponibili per i dati salvati, distinto dal confronto locale. |
| Tag | Etichetta riutilizzabile assegnata agli snapshot per organizzazione e filtri. |
| Dati personalizzati | Campi di metadati definiti dall'utente per uno snapshot. |
| Script | Definizione di automazione composta da trigger, nodi e comandi riutilizzabili. |
| Nodo | Trigger, input o azione di un flusso Script. |
| Trigger | Avvio manuale o evento applicativo che fa partire uno script. |
| Comando | Testo shell e opzioni di esecuzione riutilizzabili richiamati da un nodo Esegui comando. |
| Variabile | Valore nominato di tipo testo, numero o percorso fornito ai comandi. |
| Repository | Sorgente locale o remota di modelli versionati per gli script. |
| MCP | Model Context Protocol, usato da client autorizzati per chiamare gli strumenti di Snappy sul catalogo. |
| Endpoint | Indirizzo HTTP locale del server MCP, terminante in `/mcp`. |
| Token client | Credenziale bearer che autorizza un client MCP. |
