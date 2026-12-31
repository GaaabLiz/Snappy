# Riferimento dei nodi degli script

Ogni nodo ha un ID stabile, un nome visualizzato e una descrizione facoltativa. I trigger stabiliscono quando parte un'esecuzione; le azioni vengono eseguite nell'ordine mostrato. Collega l'output compatibile di un nodo a un campo successivo oppure inserisci un valore direttamente.

## Destinazioni file

Nei nodi che modificano file, **Posizione** offre tre scelte: **File locale**, con percorso assoluto e pulsante di selezione; **Directory di lavoro**, con percorso relativo alla directory dell'esecuzione; oppure **Cartella associata allo snapshot**, con percorso relativo alla cartella selezionata. Per un'associazione scegli **Origine associazione** e un **ID cartella associata**. **Snapshot configurato** richiede anche gli ID di catalogo e snapshot; usa questa opzione quando vuoi fissare l'origine. **Snapshot del trigger** ricava catalogo e snapshot dall'evento automatico e richiede un trigger con snapshot ancora disponibile. **Installazione** usa la cartella locale registrata per uno snapshot appena installato e richiede un trigger automatico **Snapshot installato**. Se l'evento, lo snapshot, la cartella o la mappatura locale non sono più disponibili, l'azione fallisce senza uscire dall'associazione selezionata.

Prima del salvataggio, l'editor controlla campi obbligatori, destinazioni, riferimenti ai comandi e collegamenti. La validazione non garantisce che file, destinazione, permessi o snapshot siano ancora disponibili all'avvio. Se un'azione fallisce, Snappy registra il nodo e l'errore; l'opzione **Interrompi al primo errore** dello script stabilisce se proseguire con le azioni successive.

## Trigger e input

### Avvio manuale

Premi **Play** in Script per avviare l'esecuzione. Non ha campi aggiuntivi, porte di input o porte di output. Esempio: aggiungi un trigger manuale seguito da **Mostra avviso** per provare un nuovo flusso.

### Avvio automatico

Scegli **Snapshot installato**, **Snapshot creato**, **Snapshot modificato**, **Snapshot eliminato**, **Snapshot duplicato**, **Cartelle locali aggiornate**, **Backup manuale creato** o **Backup manuale eliminato**. Seleziona **Tutti i cataloghi** oppure un catalogo, poi aggiungi filtri facoltativi per ID snapshot o tag. I filtri per ID richiedono un catalogo selezionato. Se indichi più tag, l'evento corrisponde quando lo snapshot ne contiene almeno uno. Il trigger non ha porte dati. Esempio: avvia uno script dopo l'installazione di uno specifico snapshot in un catalogo scelto.

### Input

Scegli **Testo**, **Numero**, **Percorso**, **Snapshot** o **Booleano** e inserisci, se utile, il testo della richiesta. Se il testo è vuoto, Snappy usa il nome del nodo. Durante l'esecuzione viene richiesto un valore; il nodo fornisce un output `value` del tipo selezionato. Un percorso deve essere assoluto. Un numero deve essere finito. L'input Snapshot propone gli snapshot dei cataloghi correnti; senza snapshot disponibili l'esecuzione non può fornire quel valore. Esempio: chiedi la directory del progetto e collega l'output Percorso a un'azione file.

## Azioni su file e catalogo

### Sostituisci testo

Seleziona un file, un valore letterale **Trova** non vuoto e il testo di **Sostituzione**. L'azione sostituisce una corrispondenza esatta e pubblica il file in modo sicuro. Gli output sono `path` (Percorso) e `changed` (Booleano). Esempio: aggiorna una singola stringa di versione in un file di prova. L'azione fallisce se il percorso non è valido, il testo contiene un carattere NUL, la sorgente è troppo grande o la sostituzione richiesta non è possibile.

### Sostituisci testo con espressione regolare

Seleziona una destinazione, una **Espressione** valida, il testo sostitutivo e **Sostituisci solo la prima corrispondenza** (attivo per impostazione predefinita). Se disattivi quest'ultima opzione, vengono sostituite tutte le corrispondenze. Gli output sono `path` (Percorso) e `changed` (Booleano). Esempio: cambia il primo numero di build senza modificare le corrispondenze successive. Espressioni o sostituzioni non valide, timeout, file troppo grandi o destinazioni non sicure fanno fallire l'azione.

### Imposta valore INI

Seleziona un file `.ini`, una sezione e una chiave esistenti, quindi inserisci il nuovo testo. Gli output sono `path` (Percorso) e `changed` (Booleano). Esempio: imposta la chiave esistente `Scale` nella sezione `[Display]`. L'azione fallisce se il file non è INI o se la voce richiesta non è modificabile.

### Imposta valore JSON

Seleziona un file `.json`, una proprietà radice esistente e un valore JSON. I valori testo, numero e booleano mantengono il proprio tipo JSON. Gli output sono `path` (Percorso) e `changed` (Booleano). Esempio: imposta la proprietà radice `enabled` sul booleano `true`. L'azione fallisce se il file non è JSON, il documento è invalido, la proprietà non esiste o il numero non è finito.

### Crea backup

Scegli **Snapshot specifico**, **Snapshot fornito dal trigger** o **Cartella locale**. Per una sorgente snapshot, **Tipo di backup** sceglie **Snapshot** o **Cartelle locali**; lo snapshot specifico richiede catalogo e snapshot. La sorgente del trigger richiede un evento automatico che fornisca uno snapshot. Per **Cartella locale**, indica cartella sorgente e destinazione dell'archivio. L'input `snapshot` accetta un valore Snapshot compatibile; l'output è `archive` (Percorso). **Includi le versioni precedenti di Snappy** è disponibile solo per i backup di cartelle locali ed è disattivato per impostazione predefinita. Esempio: salva lo snapshot dell'evento prima di avviare un'altra azione. Snapshot, cartelle o destinazioni mancanti, non disponibili o non valide fanno fallire l'azione.

### Sostituisci file o cartella

Scegli una directory sorgente, un percorso relativo di file o cartella al suo interno e un percorso di destinazione assoluto. La voce di destinazione viene sostituita per intero; le altre voci vicine restano al loro posto. Non ci sono porte dati. Esempio: copia `settings/app.ini` da una struttura di prova a una destinazione completa. Sorgente mancante o modificata durante la copia, percorsi non sicuri, destinazioni protette o errori di copia fanno fallire l'azione.

### Estrazione ZIP

Scegli un archivio e la directory di esecuzione o una cartella assoluta personalizzata. **Sostituisci contenuto** stabilisce se le voci principali già presenti possono essere rimpiazzate; è disattivato per impostazione predefinita. L'output è `directory` (Percorso). Esempio: estrai un archivio di prova in una cartella di lavoro dedicata lasciando disattivata la sostituzione. Snappy rifiuta archivi mancanti o non validi, destinazioni protette o di sistema, voci non sicure e conflitti quando la sostituzione è disattivata.

### Installa snapshot

Scegli un catalogo e l'ID dello snapshot. Il nodo usa il flusso condiviso di installazione e mostra la normale conferma nell'applicazione. Non ha porte dati. Esempio: installa uno snapshot dopo aver controllato le sue associazioni. Il catalogo o lo snapshot devono essere ancora disponibili; restano valide conferma e verifiche delle destinazioni.

### Esegui comando

Scegli una definizione di comando riutilizzabile tramite ID. Il comando fornisce profilo shell, eseguibile, testo, variabili, timeout, codifica dell'output, caricamento del profilo e modalità interattiva. Gli output sono `output` (Testo) e `exit_code` (Numero). Esempio: esegui un comando che stampa uno stato e collega `output` al messaggio di **Mostra avviso**. Comando o variabile mancanti, shell o eseguibile non disponibili, timeout, annullamento o uscita con errore possono interrompere l'azione secondo le impostazioni del comando e dello script.

### Mostra avviso

Inserisci un messaggio o collega output precedenti compatibili al campo `message`. L'azione mostra il testo in Snappy e non ha porte di output. Esempio: mostra l'output prodotto da **Esegui comando**. Un messaggio vuoto non collegato non è valido.

## Porte di output

| Nodo | Output | Tipo |
|---|---|---|
| Input | `value` | Tipo scelto nell'input |
| Sostituisci testo, Sostituisci testo con espressione regolare, Imposta valore INI, Imposta valore JSON | `path`, `changed` | Percorso, Booleano |
| Crea backup | `archive` | Percorso |
| Estrazione ZIP | `directory` | Percorso |
| Esegui comando | `output`, `exit_code` | Testo, Numero |

Gli altri nodi non hanno output dati. Un collegamento deve andare da un nodo precedente a uno successivo e il tipo deve essere compatibile con il campo ricevente. Consulta [editor e validazione del flusso](canvas-and-validation.md) e [esecuzione degli script](../execution/run-and-diagnose.md).
