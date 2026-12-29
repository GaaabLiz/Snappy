# Aggiornamenti

Il package separa il dominio degli aggiornamenti in `domain.py`, la gestione delle release in `releases.py` e l’installazione in `installer.py`. `CheckSchedule` conserva il formato del timestamp del profilo e pianifica un nuovo tentativo dopo sei ore in caso di errore.

`model/updates.py` esegue il lavoro in background tramite un worker. `controller/updates.py` coordina il worker e collega i risultati all’interfaccia.
