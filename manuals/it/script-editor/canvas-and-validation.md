# Modificare uno script sul canvas

L'editor visuale rappresenta uno script come nodi con azioni ordinate e collegamenti dati facoltativi. I trigger definiscono quando inizia un'esecuzione. Le azioni eseguono i passaggi. I nodi Input chiedono valori tipizzati durante un avvio manuale o forniscono valori ai campi collegati.

## Costruire e salvare un flusso

1. Apri uno script nell'editor visuale e usa **Aggiungi un nodo** per scegliere trigger, input o azione.
2. Seleziona un nodo per modificarne le proprietà nell'inspector. Gli ID stabili distinguono nodi con lo stesso nome visibile.
3. Collega l'output di un nodo a un input compatibile quando vuoi riutilizzare un valore precedente. L'editor mostra i nodi precedenti compatibili; dove previsto, un campo non collegato può ricevere un valore diretto.
4. Sposta e ingrandisci il canvas per esaminare flussi più ampi. Mantieni chiari il trigger iniziale e l'ordine delle azioni.
5. Controlla il numero degli errori nell'editor. Risolvi i problemi di validazione e salva la definizione.

Uno script con un comando mancante, un campo non valido, una dipendenza assente o un collegamento incompatibile potrebbe non partire. La validazione controlla la definizione, ma non garantisce che un percorso esista o che l'utente possa scrivervi. Prova le nuove automazioni con dati sacrificabili e verifica il risultato prima di usarle su file importanti.

L'elenco completo delle azioni e dei relativi campi è nella [referenza dei nodi](node-reference.md).
