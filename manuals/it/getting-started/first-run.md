# Configurare Snappy per la prima volta

Scegli dove Snappy conserva il catalogo e verifica le cartelle da gestire prima di creare uno snapshot. Le impostazioni dell'applicazione sono conservate separatamente dal catalogo.

## Scegliere una posizione per il catalogo

1. Apri **Impostazioni** dalla navigazione della dashboard.
2. Seleziona la scheda **Snapshot** e individua **Percorso del catalogo**.
3. Scegli una directory locale con spazio libero sufficiente per i file acquisiti.
4. Torna a **Catalogo** e attendi l'aggiornamento dell'elenco.

Se la directory si trova su un disco rimovibile o una condivisione, assicurati che sia disponibile ogni volta che apri Snappy. Se la directory manca, gli snapshot potrebbero non caricarsi. Il catalogo può usare un filesystem remoto configurato, ma disponibilità e permessi dipendono comunque da quel filesystem.

## Organizzazione e sicurezza

In **Impostazioni → Snapshot**, crea i tag che vuoi riutilizzare e definisci campi personalizzati se ti servono altri metadati. In **Impostazioni → Backup**, controlla la cartella di destinazione e le opzioni di backup automatico. Per impostazione predefinita sono attivi i backup prima di installazione, aggiornamento ed eliminazione; il backup prima della modifica è disattivato. Un backup richiede spazio aggiuntivo.

In **Impostazioni → Applicazione**, scegli lingua, tema, scala e schermata iniziale. Le modifiche a lingua, tema e scala richiedono il riavvio come indicato dall'impostazione.

## Verificare il risultato

La pagina **Catalogo** dovrebbe aprirsi senza avvisi di caricamento parziale. Se mostra snapshot non leggibili, premi **Visualizza dettagli** e usa il percorso e l'errore indicati per diagnosticare il problema. Vedi la [risoluzione dei problemi del catalogo](../troubleshooting/troubleshoot.md).
