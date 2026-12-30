# Server MCP

La fase 9 registra in `core.mcp.protocol` gli strumenti FastMCP di sola lettura per accedere al catalogo. Il protocollo espone le operazioni disponibili senza consentire modifiche ai dati.

`core.mcp.server` gestisce il server HTTP locale, l’autenticazione e il ciclo di vita del thread. `model/mcp.py` espone lo stato osservabile del servizio e collega le impostazioni del server.

`controller.mcp` gestisce timer, avvio e arresto del server e collega lo stato del modello all’interfaccia Qt.

La dashboard mostra gli schemi locali in `schemas.py` anche con MCP disattivato.
Quando cambiano gli strumenti, aggiornare gli schemi con gli `inputSchema` restituiti
da `create_protocol(...).list_tools()`. Il test di parità verifica anche l'ordine.

Il thread HTTP importa Uvicorn e FastMCP al primo avvio. Il bind resta sincrono per
segnalare subito una porta occupata. All'arresto vengono rilasciati il listener e
il riferimento al server, mentre Python mantiene i moduli importati fino all'uscita.
