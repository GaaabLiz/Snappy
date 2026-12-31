# Flussi di lavoro pratici

## Conservare e confrontare una configurazione funzionante

1. Crea uno snapshot delle cartelle del progetto che vuoi preservare.
2. Assegna un nome legato a uno stato concreto, ad esempio un cambiamento di strumenti o ambiente, e aggiungi tag utili.
3. Modifica i file locali. Prima di salvarli nello snapshot, apri **Aggiorna / Confronta**.
4. Esamina file aggiunti, modificati e rimossi. Fai doppio clic su un file di testo modificato per vedere le differenze.
5. Scegli **Aggiorna con locali** solo se lo stato locale è la nuova versione da conservare.

## Tornare a uno stato precedente

1. Verifica le cartelle associate e conserva a parte il lavoro locale importante.
2. Controlla **Cancella cartelle allegate prima dell'installazione** e l'opzione di backup pre-installazione.
3. Installa lo snapshot scelto e verifica le cartelle locali risultanti.
4. Se ti serve una copia di recupero, controlla l'archivio creato in Backup prima dell'installazione.

## Automatizzare una modifica ripetibile

1. Crea uno script con trigger manuale mentre impari il flusso.
2. Aggiungi l'azione minima necessaria, ad esempio una sostituzione di testo o una modifica di valore INI/JSON.
3. Usa un file sacrificabile e avvia lo script dalla pagina Script.
4. Controlla output e cronologia. Aggiungi altri nodi solo dopo aver verificato il primo passaggio.
5. Prima di attivare un trigger automatico, controlla destinazione, backup e dipendenze dei comandi.

Per passare a un altro computer, segui la [procedura di trasferimento](move-between-computers.md).
