# Eseguire uno script e controllare il risultato

Usa **Play** nella pagina Script per avviare un flusso con trigger manuale. I trigger automatici partono quando corrispondono evento e filtri configurati per catalogo o snapshot.

## Avvio manuale

1. Apri lo script corretto e verifica trigger, input dei nodi, riferimenti ai comandi e destinazioni di scrittura.
2. Premi **Play**. Inserisci i valori richiesti dai nodi Input.
3. Controlla stato e output. A seconda dei nodi, lo script può fermarsi per una richiesta dell'utente, mostrare un avviso o aprire un terminale interattivo.
4. Al termine, apri **Script → Cronologia** per esaminare stato e output registrati.

## Interrompere o recuperare

Usa i controlli dell'esecuzione per annullare un flusso attivo. Un processo di comando può impiegare tempo a fermarsi mentre Snappy aspetta il periodo di grazia configurato. L'impostazione di chiusura del terminale stabilisce se chiuderlo interrompe o mantiene l'esecuzione. Controllala prima di usare la chiusura della finestra come metodo di annullamento.

Se l'esecuzione fallisce, parti dal primo errore di nodo o comando per identificare il passaggio. Controlla che file, comando, eseguibile, shell, sorgente, destinazione o snapshot siano ancora disponibili e accessibili. Prima di riavviare uno script che modifica dati, verifica quali nodi precedenti sono stati completati. Se necessario, usa i backup o una copia di recupero indipendente.
