# Guida alla vista

`snappy/view` contiene le viste Qt. I moduli presentano i dati e raccolgono le interazioni, mentre controller e model gestiscono rispettivamente i flussi applicativi e lo stato.

- `scripts/editor`, `scripts/nodes` e `scripts/definitions` raccolgono le viste per modificare script, nodi e definizioni.
- `scripts/repositories` gestisce le viste dei repository. `scripts/execution` mostra esecuzione e risultati. `scripts/common` contiene componenti condivisi.
- `catalogue/editing`, `catalogue/comparison` e `catalogue/associations` coprono modifica, confronto e associazioni del catalogo.
- `search` presenta la ricerca e i risultati. `settings` raccoglie le schermate di configurazione.
- `common` contiene widget e risorse riutilizzati dalle altre viste.

Le viste visualizzano lo stato esposto dal Model e comunicano le intenzioni dell’utente tramite segnali. Gli editor usano `model/scripts/editor.py` e `model/scripts/exchange.py` per validare le bozze e preparare gli scambi.
