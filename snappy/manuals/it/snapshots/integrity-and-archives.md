# Verificare l'integrità e gestire gli archivi

La verifica controlla i dati archiviati nello snapshot. Non li confronta con le cartelle locali attuali. Per esaminare le modifiche locali, usa [Aggiorna / Confronta](../comparison/compare-and-update.md).

## Verificare i dati salvati

1. Nel **Catalogo**, fai clic destro sullo snapshot.
2. Scegli **Verifica integrità**.
3. Attendi il risultato e leggi eventuali file mancanti o contenuti non validi.

Se la verifica fallisce, non installare lo snapshot finché non hai una copia utilizzabile. Reimporta un archivio sicuramente valido, se disponibile, e conserva i dettagli dell'errore per la diagnosi.

## Trasferimenti ZIP e copie originali conservate

Snappy offre l'esportazione ZIP dello snapshot acquisito e delle cartelle locali associate. Usa l'esportazione dello snapshot per trasferire lo stato salvato; usa quella delle cartelle associate per il loro stato locale corrente. Importa l'archivio con **Opzioni catalogo → Importa**.

Alcuni flussi di modifica ed eliminazione possono conservare copie originali. Apri **Opzioni catalogo → Copie originali conservate** per esaminarle. Non eliminarle finché non sai quale operazione le ha create e nessun flusso di recupero ne ha bisogno.
