# Usare i repository degli script

I repository degli script forniscono modelli versionati. Un repository può essere locale o collegato a una sorgente remota. Snappy usa Git per le operazioni che lo richiedono; l'eseguibile si può scegliere in **Impostazioni → Script → Strumenti esterni** oppure cercare in `PATH`.

1. Apri il gestore dei repository dalla pagina **Script**.
2. Aggiungi o seleziona un repository e controlla i modelli disponibili.
3. Prima di importare o aggiornare uno script, verifica identità del repository, revisione del modello e dipendenze.
4. Prima di sostituire una definizione da una nuova revisione, considera le modifiche locali e le copie di recupero.

Il flusso del repository può inizializzare un repository remoto vuoto con `repo.json`. La disponibilità del repository non garantisce che sul computer esistano i percorsi, i comandi o le dipendenze usati dagli script. Controlla la definizione nell'editor prima di eseguirla.

Se Git non è disponibile, seleziona il programma in Impostazioni oppure ripristina **Usa PATH** dopo aver installato Git. In caso di errore di autenticazione o rete, verifica l'accesso remoto e riprova quando il servizio è raggiungibile.
