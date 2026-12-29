# Server MCP

La fase 9 registra in `core.mcp.protocol` gli strumenti FastMCP di sola lettura per accedere al catalogo. Il protocollo espone le operazioni disponibili senza consentire modifiche ai dati.

`core.mcp.server` gestisce il server HTTP locale, l’autenticazione e il ciclo di vita del thread. `model/mcp.py` espone lo stato osservabile del servizio e collega le impostazioni del server.

`controller.mcp` gestisce timer, avvio e arresto del server e collega lo stato del modello all’interfaccia Qt.
