# Risolvere i problemi più comuni

## Catalogo o snapshot non disponibile

Apri **Catalogo** e controlla la presenza di un avviso di caricamento parziale. Premi **Visualizza dettagli** per identificare percorso ed errore dello snapshot non leggibile. Verifica che la directory del catalogo sia montata, leggibile e non modificata da un altro processo. Correggi percorso o permessi in **Impostazioni → Snapshot**, quindi aggiorna con F5.

## Una cartella non si confronta o non si installa

Apri **Modifica → Cartelle** nello snapshot e controlla il percorso completo. Verifica che il disco o la condivisione siano disponibili e che l'utente possa leggere o scrivere. Dopo aver corretto l'associazione, ripeti il confronto. Prima dell'installazione controlla destinazione e opzione di pulizia; non ripetere un'operazione distruttiva incerta senza verificare prima cosa è stato completato.

## La verifica di integrità fallisce

Non installare lo snapshot interessato. Conserva i dettagli e controlla se è disponibile un archivio esportato o backup sicuramente valido. Ripristina o importa una copia affidabile solo dopo aver verificato sorgente e destinazione.

## Backup mancante o ripristino non riuscito

Controlla il percorso backup e lo spazio disponibile in **Impostazioni → Backup**. Filtra per snapshot e tipo e verifica che l'archivio esista. Durante il ripristino, leggi l'anteprima delle destinazioni da creare o sostituire. Per un backup di cartelle associate usa **Recupera in un'altra cartella** se vuoi esaminarlo o recuperarlo altrove.

## La ricerca non trova risultati

Controlla ambito degli snapshot, obiettivo, tipo di query e lista di estensioni. Per file nascosti attiva **Includi elementi nascosti**. Una regex può superare il timeout o la durata complessiva: semplificala o restringi l'ambito. La ricerca nel contenuto non trova file esclusi dal filtro di estensione.

## Script o repository non funziona

Controlla il primo nodo fallito e il relativo file, ID comando, eseguibile, shell, snapshot o destinazione. Verifica Git in **Impostazioni → Script → Strumenti esterni** e la raggiungibilità del repository remoto. Consulta **Script → Cronologia** per vedere i passaggi completati: un flusso fallito può aver già eseguito azioni precedenti.

## Il client MCP non si collega

Verifica che il server sia attivo, usa l'endpoint e la porta mostrati e invia il token bearer corrente. Ricreare un token per lo stesso nome invalida quello precedente. Controlla stato del listener ed errori recenti nella pagina MCP.

Per problemi di aggiornamento, verifica la connessione a GitHub Releases e usa **Impostazioni → Informazioni → Controlla ora**. Per ulteriori verifiche, consulta il log nella cartella di lavoro di Snappy e annota errore, sistema operativo, versione e passaggi. Rimuovi token e percorsi privati prima di condividere i log.
