# Server MCP

La fase 9 aggiunge il contesto di `core.mcp.catalogue` e un lettore in sola lettura per esporre al server le informazioni del catalogo. Il livello core fornisce accesso ai dati senza avviare modifiche al catalogo.

`core.mcp.audit` gestisce un database SQLite con le credenziali dei client e i metadati delle richieste. `record_request` registra le richieste ricevute per mantenerne la traccia.

`model.mcp` gestisce il server HTTP basato su FastMCP e il suo ciclo di vita in un thread. Le impostazioni configurano il servizio. `controller.mcp` collega server e impostazioni ai componenti Qt.
