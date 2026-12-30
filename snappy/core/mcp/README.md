# Server MCP

`core.mcp.protocol` registra gli strumenti FastMCP per il catalogo. Le installazioni passano dalla conferma locale e dagli stessi worker usati dalla dashboard.

`core.mcp.server` gestisce il server HTTP locale, l’autenticazione e il ciclo di vita del thread. `model/mcp.py` espone lo stato osservabile del servizio e collega le impostazioni del server.

`controller.mcp` gestisce timer, avvio e arresto del server e collega lo stato del modello all’interfaccia Qt.

Ogni tool è una classe in `core.mcp.tools`. La classe dichiara gli argomenti, la
descrizione e l'esempio usato dalla dashboard. Il registro comune alimenta FastMCP e
gli schemi offline. Il test di parità verifica anche l'ordine.

Il protocollo applica audit e gestione degli errori prima di eseguire le operazioni
in un worker. Le letture dei file e il confronto dei backup passano dal lock del catalogo.

Il thread HTTP importa Uvicorn e FastMCP al primo avvio. Il bind resta sincrono per
segnalare subito una porta occupata. All'arresto vengono rilasciati il listener e
il riferimento al server, mentre Python mantiene i moduli importati fino all'uscita.
