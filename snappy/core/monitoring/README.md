# Monitoraggio software

La fase 10 definisce `SoftwareData` nel dominio senza includere l’icona. `software.inspect_software` raccoglie i dati tramite sonde Pyliz iniettate, così l’ispezione resta separata dalle dipendenze concrete.

`model/snappy_update.py` esegue l’ispezione in un task. L’attivazione dalla dashboard mantiene il flusso esistente.
