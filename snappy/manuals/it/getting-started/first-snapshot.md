# Creare il primo snapshot

Uno snapshot acquisisce il contenuto corrente di una o più cartelle locali e lo conserva nel catalogo attivo. Crealo dopo aver scelto le cartelle di cui vuoi preservare lo stato.

## Prima di iniziare

- Verifica che il catalogo sia disponibile e abbia spazio sufficiente.
- Controlla che ogni cartella sorgente sia quella corretta e che sia leggibile.
- Decidi se includere tutti i file delle cartelle selezionate. Snappy acquisisce le cartelle scelte e non indovina quali file siano sacrificabili.

## Creare lo snapshot

1. Apri **Catalogo** e seleziona **Crea snapshot**.
2. In **Dettagli**, inserisci un nome non vuoto. Se utili, aggiungi descrizione, autore, tag o dati personalizzati configurati.
3. Apri **Cartelle** e aggiungi le cartelle locali da acquisire. Se hai configurato preferiti, nel selettore puoi scegliere una cartella preferita.
4. Controlla l'elenco delle cartelle e rimuovi dal menu contestuale quelle non desiderate.
5. Seleziona **CREA SNAPSHOT** e attendi il completamento.

Lo snapshot compare nel catalogo al termine dell'operazione. Se la creazione fallisce, leggi l'errore visualizzato e il log dell'applicazione per individuare il percorso inaccessibile o il problema di copia; correggilo e riprova.

## Verificare l'acquisizione

Seleziona la nuova riga e usa **Verifica integrità** per controllare i dati salvati. Usa **Aggiorna / Confronta** per confrontarli con le cartelle locali associate. Le due operazioni rispondono a domande diverse: la verifica controlla i dati conservati, il confronto rileva le differenze rispetto allo stato locale.

Continua con [il catalogo](../catalogue/catalogue.md), [il confronto delle modifiche locali](../comparison/compare-and-update.md) o [la creazione di un backup](../backups/backups-and-restores.md).
