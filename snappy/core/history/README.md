# Storico delle azioni

`snappy.core.history` conserva localmente le azioni dell’interfaccia. Importare `ActionHistoryStore`, `ActionRecorder`, `ActionCategory` e `ActionType` dal package.

Creare `store = ActionHistoryStore(path)` e chiamare `store.initialize()` prima dell’uso. `store.list_actions()` legge le azioni, `store.clear()` le rimuove e `store.append(screen_key, action_key, details='')` registra una voce.

Per registrare dal codice applicativo, creare `recorder = ActionRecorder(store)` e chiamare `recorder.log_action(...)`. `store.list_actions()` mostra prima le azioni più recenti e restituisce `None` se la lettura fallisce. `with recorder.defer():` accoda le registrazioni per quel recorder e contesto, poi le scarica in ordine quando termina, anche se il blocco solleva un’eccezione. Il flush avviene dopo il rilascio del lock.
