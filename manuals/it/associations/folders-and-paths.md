# Gestire le cartelle associate

Ogni snapshot registra una o più associazioni a cartelle locali. Snappy usa questi percorsi per confrontare i file acquisiti con quelli presenti e per installare uno snapshot.

## Aggiungere o cambiare una cartella

1. Nel Catalogo seleziona lo snapshot e scegli **Modifica**.
2. Apri **Cartelle**.
3. Usa **Aggiungi cartella** per scegliere una directory locale. **Aggiungi cartella preferita** permette di selezionare un preferito configurato.
4. Controlla il percorso completo e rimuovi le voci che non appartengono allo snapshot.
5. Salva le modifiche.

Quando viene selezionata una nuova associazione, l'applicazione rifiuta cartelle mancanti o non valide. In seguito il percorso può diventare indisponibile se il disco viene scollegato, la condivisione non è raggiungibile o cambiano i permessi. Gli avvisi indicano i percorsi da correggere.

Prima dell'installazione verifica che le associazioni indichino le destinazioni corrette. Un'associazione è un metadato: non garantisce che il percorso sia montato o scrivibile. Vedi [installazione](../snapshots/install.md) e [opzioni di copia](copy-options.md).
