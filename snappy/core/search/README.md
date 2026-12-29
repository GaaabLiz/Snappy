# Ricerca nei cataloghi

La fase 8 prepara le query prima di avviare le ricerche sui singoli snapshot. Il livello applicativo coordina i task Qt, raccoglie i report e aggrega risultati, errori, limiti e stato di annullamento.

La cronologia conserva query, parametri, avanzamento ed esiti in SQLite. I risultati sono esportati anche in JSON per mantenere una copia portabile delle ricerche. Le anteprime mostrano righe troncate quando serve, con recupero della riga completa disponibile nella vista dei risultati.

`model.search` gestisce runner, task, tabella della cronologia, albero dei risultati e impostazioni. `controller.catalogue_searcher` collega questi modelli all’interfaccia. Il motore di ricerca degli snapshot in `core.snap` resta invariato.
