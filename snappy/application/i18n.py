"""
Internationalization (i18n) module for Snappy.
Provides a simple translation system with English (default) and Italian support.
"""

from snappy.application import app

_current_language = "en"

_translations: dict[str, dict[str, str]] = {
    "Replace file or folder": {"it": "Sostituisci file o cartella"},
    "Copies one file or folder to a destination, replacing it in full.": {
        "it": (
            "Copia un file o una cartella nella destinazione e sostituisce per intero "
            "ciò che trova."
        )
    },
    "Backs up a snapshot or a local folder.": {
        "it": "Crea un backup di uno snapshot o di una cartella locale."
    },
    "Backup directory": {"it": "Cartella dei backup"},
    "Include previous Snappy versions": {"it": "Includi le versioni precedenti di Snappy"},
    "Previous versions can only be included in a local folder backup": {
        "it": "Le versioni precedenti si possono includere solo nel backup di una cartella locale"
    },
    "Source folder": {"it": "Cartella sorgente"},
    "Relative path to copy": {"it": "Percorso relativo da copiare"},
    "Destination path": {"it": "Percorso di destinazione"},
    "Choose parent folder": {"it": "Scegli cartella superiore"},
    "Enter the full path of the file or folder to replace, including its name.": {
        "it": (
            "Inserisci il percorso completo del file o della cartella da sostituire, "
            "incluso il nome."
        )
    },
    "Source folder must be an absolute path without parent traversal": {
        "it": "Indica un percorso assoluto per la cartella sorgente, senza segmenti «..»."
    },
    "Source entry must be a relative path inside the source folder": {
        "it": "Indica un percorso relativo all’interno della cartella sorgente."
    },
    "Destination path must be an absolute path without parent traversal": {
        "it": "Indica un percorso assoluto per la destinazione, senza segmenti «..»."
    },
    "Local folder must be an absolute path without parent traversal": {
        "it": "Indica un percorso assoluto per la cartella locale, senza segmenti «..»."
    },
    "Backup directory must be an absolute path without parent traversal": {
        "it": "Indica un percorso assoluto per la cartella dei backup, senza segmenti «..»."
    },
    "Add a node": {"it": "Aggiungi un nodo"},
    "Choose a node to add to the canvas.": {"it": "Scegli un nodo da inserire nel canvas."},
    "Search nodes": {"it": "Cerca nodi"},
    "Inputs": {"it": "Input"},
    "Actions · Commands and messages": {"it": "Azioni · Comandi e messaggi"},
    "Actions · Files and archives": {"it": "Azioni · File e archivi"},
    "Actions · Snapshots and backups": {"it": "Azioni · Snapshot e backup"},
    "No matching nodes.": {"it": "Nessun nodo corrispondente."},
    "Starts on an application event.": {
        "it": "Si avvia in risposta a un evento dell’applicazione."
    },
    "This script already has a manual trigger.": {"it": "Questo script ha già un trigger manuale."},
    "ZIP extraction": {"it": "Estrazione ZIP"},
    "Extracts a ZIP file into a local folder.": {
        "it": "Estrae un file ZIP in una cartella locale."
    },
    "ZIP file": {"it": "File ZIP"},
    "Extract to": {"it": "Estrai in"},
    "Custom folder": {"it": "Cartella personalizzata"},
    "Replace contents": {"it": "Sostituisci contenuto"},
    "Replace files and entire folders that have the same name as entries in the ZIP.": {
        "it": (
            "Sostituisce i file e le intere cartelle che hanno lo stesso nome delle voci nello ZIP."
        )
    },
    "Extraction directory": {"it": "Cartella di estrazione"},
    "Installs a snapshot from the current catalogue.": {
        "it": "Installa uno snapshot del catalogo corrente."
    },
    "Installing snapshot": {"it": "Installazione dello snapshot"},
    "Checking snapshot…": {"it": "Verifica dello snapshot…"},
    "Node": {"it": "Nodo"},
    "Issues": {"it": "Errori"},
    "No issues": {"it": "Nessun errore"},
    "{count} issues": {"it": "{count} errori"},
    "Select a node on the canvas.": {"it": "Seleziona un nodo sul canvas."},
    "Choose or create command": {"it": "Scegli o crea un comando"},
    "Snapshot filters": {"it": "Filtri degli snapshot"},
    "Configuration": {"it": "Configurazione"},
    "Run this script from the Scripts page.": {"it": "Avvia questo script dalla pagina Script."},
    "Uses the node name when empty.": {"it": "Se lasci vuoto, viene usato il nome del nodo."},
    "Enter the message to show.": {"it": "Inserisci il messaggio da mostrare."},
    "Data links": {"it": "Collegamenti dati"},
    "Show data links": {"it": "Mostra collegamenti dati"},
    "Show alert": {"it": "Mostra avviso"},
    "Displays a message in Snappy.": {"it": "Mostra un messaggio in Snappy."},
    "Insert output": {"it": "Inserisci output"},
    "Linked value": {"it": "Valore collegato"},
    "Remove data link": {"it": "Rimuovi collegamento dati"},
    "Input prompt": {"it": "Richiesta di input"},
    "Script input": {"it": "Input dello script"},
    "The current catalogue has no snapshots.": {
        "it": "Il catalogo corrente non contiene snapshot."
    },
    "Enter a valid value.": {"it": "Inserisci un valore valido."},
    "Enter a finite number.": {"it": "Inserisci un numero finito."},
    "Enter an absolute local path.": {"it": "Inserisci un percorso locale assoluto."},
    "Waiting for input": {"it": "In attesa di input"},
    "waiting for input": {"it": "in attesa di input"},
    "Validating snapshot": {"it": "Verifica dello snapshot"},
    "Showing alert": {"it": "Visualizzazione dell’avviso"},
    "Where should the inputs come from?": {"it": "Da dove arrivano i valori di input?"},
    "Input values": {"it": "Valori di input"},
    "Enter values myself": {"it": "Imposta i valori manualmente"},
    "Use a previous node": {"it": "Usa un nodo precedente"},
    "Select a previous node": {"it": "Scegli un nodo precedente"},
    "There are no compatible previous nodes.": {"it": "Nessun nodo precedente compatibile."},
    "Enter a message or insert a linked output.": {
        "it": "Inserisci un messaggio o un output collegato."
    },
    "Input source": {"it": "Sorgente dei valori"},
    "Choose a linked value or clear the field.": {
        "it": "Scegli un valore collegato o svuota il campo."
    },
    "Linked snapshot": {"it": "Snapshot collegato"},
    "Command output": {"it": "Output del comando"},
    "Exit code": {"it": "Codice di uscita"},
    "File changed": {"it": "File modificato"},
    "Backup archive": {"it": "Archivio di backup"},
    "Update the linked fields first.": {"it": "Aggiorna prima i campi collegati."},
    "Select a replacement for the missing snapshot": {
        "it": "Seleziona un sostituto per lo snapshot mancante"
    },
    "No snapshot is available to replace the missing snapshot.": {
        "it": "Nessuno snapshot è disponibile per sostituire quello mancante."
    },
    "The replacement snapshots must belong to one catalogue.": {
        "it": "Gli snapshot sostitutivi devono appartenere allo stesso catalogo."
    },
    "The replacement snapshot has no selectable folders.": {
        "it": "Lo snapshot sostitutivo non contiene cartelle selezionabili."
    },
    "Select a folder in the replacement snapshot": {
        "it": "Seleziona una cartella nello snapshot sostitutivo"
    },
    "Use Add to choose a trigger and build the script’s steps.": {
        "it": "Usa Aggiungi per scegliere un trigger e comporre i passaggi dello script."
    },
    "Boolean": {"it": "Booleano"},
    "Local path": {"it": "Percorso locale"},
    "True": {"it": "Vero"},
    "False": {"it": "Falso"},
    "Partially staged": {"it": "Parzialmente preparato"},
    "Set repository remote": {"it": "Configura remoto repository"},
    "Set remote": {"it": "Configura remoto"},
    "This replaces the origin remote if one exists.": {
        "it": "Sostituisce il remoto origin, se già presente."
    },
    "New script": {"it": "Nuovo script"},
    "Another repository operation is in progress.": {
        "it": "Un’altra operazione sul repository è in corso."
    },
    "Continue": {"it": "Continua"},
    "Export JSON": {"it": "Esporta JSON"},
    "Replace the existing file?": {"it": "Sostituire il file esistente?"},
    "Definitions changed after the preview.": {
        "it": "Le definizioni sono cambiate dopo l’anteprima."
    },
    "Export completed.": {"it": "Esportazione completata."},
    "Save changes before exporting.": {"it": "Salva le modifiche prima di esportare."},
    "Import JSON": {"it": "Importa JSON"},
    "Select a script JSON file.": {"it": "Seleziona un file JSON con uno script."},
    "A script with this identity exists. Import a separate copy?": {
        "it": "Esiste uno script con questa identità. Importare una copia separata?"
    },
    "From repository": {"it": "Da repository"},
    "No repositories available.": {"it": "Nessun repository disponibile."},
    "Select repository": {"it": "Seleziona repository"},
    "No script templates available.": {"it": "Nessun template di script disponibile."},
    "Select template": {"it": "Seleziona template"},
    "The file contains a different definition type.": {
        "it": "Il file contiene un diverso tipo di definizione."
    },
    "Branch:": {"it": "Branch:"},
    "Repository": {"it": "Repository"},
    "JSON file": {"it": "File JSON"},
    "Export destination": {"it": "Destinazione esportazione"},
    "Definitions are already present.": {"it": "Le definizioni sono già presenti."},
    "Files to add:": {"it": "File da aggiungere:"},
    "Export to repository": {"it": "Esporta nel repository"},
    "Repository branch changed after the preview.": {
        "it": "Il branch del repository è cambiato dopo l’anteprima."
    },
    "Import source": {"it": "Origine importazione"},
    "No definitions available.": {"it": "Nessuna definizione disponibile."},
    "Select definition": {"it": "Seleziona definizione"},
    "Missing references:": {"it": "Riferimenti mancanti:"},
    "Source:": {"it": "Origine:"},
    "Script:": {"it": "Script:"},
    "Definition:": {"it": "Definizione:"},
    "Share definition": {"it": "Condividi definizione"},
    "Include dependencies": {"it": "Includi dipendenze"},
    "You are about to export this variable. Choose which values to include.": {
        "it": "Stai per esportare questa variabile. Scegli quali valori includere.",
    },
    "Include previous values": {"it": "Includi tutti i valori precedenti"},
    "Include current value": {"it": "Includi valore corrente"},
    "Could not start saving the repository.": {
        "it": "Impossibile avviare il salvataggio del repository."
    },
    "The selected definition is no longer available.": {
        "it": "La definizione selezionata non è più disponibile."
    },
    "Remove definition": {"it": "Rimuovi definizione"},
    "Remove the selected definition?": {"it": "Rimuovere la definizione selezionata?"},
    "New variable": {"it": "Nuova variabile"},
    "Include current value in repository": {"it": "Includi il valore attuale nel repository"},
    "Edit repository metadata": {"it": "Modifica metadati repository"},
    "Edit metadata": {"it": "Modifica metadati"},
    "Repository details": {"it": "Dettagli repository"},
    "Missing dependencies: {count}": {"it": "Dipendenze mancanti: {count}"},
    "Push not confirmed. Check the remote before retrying.": {
        "it": "Push non confermato. Controlla il remoto prima di riprovare."
    },
    "Push completed, but the repository status could not be refreshed.": {
        "it": "Push completato, ma non è stato possibile aggiornare lo stato del repository."
    },
    "Remove local checkout": {"it": "Rimuovi copia locale"},
    "Delete local copy": {"it": "Elimina copia locale"},
    "Remove local copy": {"it": "Rimuovi copia locale"},
    "Path: {path}": {"it": "Percorso: {path}"},
    "Local commits not in cached remote refs: {count}": {
        "it": "Commit locali non presenti nei riferimenti remoti memorizzati: {count}"
    },
    "Remote state has not been verified.": {"it": "Lo stato del remoto non è stato verificato."},
    "No remote is configured; local commits may exist only here.": {
        "it": "Non è configurato un remoto; i commit locali potrebbero esistere solo qui."
    },
    "Modified or added files:": {"it": "File modificati o aggiunti:"},
    "No changed files": {"it": "Nessun file modificato"},
    "Disconnect": {"it": "Scollega"},
    "Disconnect repository": {"it": "Scollega repository"},
    "Disconnect this repository? Its local files will be kept.": {
        "it": "Scollegare il repository? I file locali saranno conservati."
    },
    "Commit changes": {"it": "Crea commit"},
    "Commit": {"it": "Commit"},
    "Already staged": {"it": "Già preparato"},
    "Commit message": {"it": "Messaggio del commit"},
    "Select at least one file.": {"it": "Seleziona almeno un file."},
    "Enter a commit message.": {"it": "Inserisci un messaggio per il commit."},
    "Inspect status": {"it": "Verifica stato"},
    "Branch: {branch}": {"it": "Branch: {branch}"},
    "Detached": {"it": "Scollegato"},
    "Remote configured": {"it": "Remoto configurato"},
    "No remote": {"it": "Nessun remoto"},
    "Synchronize": {"it": "Sincronizza"},
    "Resolve Git conflicts manually, then refresh: {repositories}": {
        "it": "Risolvi manualmente i conflitti Git, poi aggiorna: {repositories}"
    },
    "Remote unavailable": {"it": "Remoto non disponibile"},
    "Remote branch not published": {"it": "Branch remoto non pubblicato"},
    "{ahead} ahead · {behind} behind": {"it": "{ahead} avanti · {behind} indietro"},
    "Up to date": {"it": "Aggiornato"},
    "Conflicts": {"it": "Conflitti"},
    "Local variables": {"it": "Variabili locali"},
    "Remote variables": {"it": "Variabili remote"},
    "Local commands": {"it": "Comandi locali"},
    "Remote commands": {"it": "Comandi remoti"},
    "Local scripts": {"it": "Script locali"},
    "Remote scripts": {"it": "Script remoti"},
    "Local changes": {"it": "Modifiche locali"},
    "No local changes": {"it": "Nessuna modifica locale"},
    "Repositories": {"it": "Repository"},
    "Repository operation failed: {error}": {
        "it": "Operazione sul repository non riuscita: {error}"
    },
    "Refresh": {"it": "Aggiorna"},
    "Fetch": {"it": "Fetch"},
    "Pull": {"it": "Pull"},
    "Push": {"it": "Push"},
    "Connect repository": {"it": "Collega repository"},
    "Create repository": {"it": "Crea repository"},
    "Manage repositories": {"it": "Gestisci repository"},
    "Remote URL": {"it": "URL remoto"},
    "Connect": {"it": "Collega"},
    "Enter a remote URL.": {"it": "Inserisci un URL remoto."},
    "Enter a repository name.": {"it": "Inserisci il nome del repository."},
    "Manage and synchronize reusable script repositories.": {
        "it": "Gestisci e sincronizza i repository di script condivisi."
    },
    "Create locally, or clone an empty remote and initialize repo.json.": {
        "it": "Crea in locale oppure clona un repository remoto vuoto e inizializza repo.json."
    },
    "Connect to a remote script repository. Empty remotes are initialized with repo.json.": {
        "it": "Collega un repository di script remoto. Nei repository vuoti viene creato repo.json."
    },
    "The remote is not empty and has no Snappy repo.json file.": {
        "it": "Il repository remoto non è vuoto e non contiene repo.json di Snappy."
    },
    "The remote has branches but no default branch.": {
        "it": "Il repository remoto contiene branch ma non ha un branch predefinito."
    },
    "Definitions": {"it": "Definizioni"},
    "Remote": {"it": "Remoto"},
    "Working tree": {"it": "Albero di lavoro"},
    "No repositories yet. Use Create or Connect above to add one.": {
        "it": "Non ci sono ancora repository. Usa Crea o Collega qui sopra per aggiungerne uno."
    },
    "Not inspected": {"it": "Non verificato"},
    "{variables} variables · {commands} commands · {scripts} scripts": {
        "it": "{variables} variabili · {commands} comandi · {scripts} script"
    },
    "Some repositories are unavailable or busy.": {
        "it": "Alcuni repository non sono disponibili o sono occupati."
    },
    "Variables: {variables} · Commands: {commands} · Scripts: {scripts}": {
        "it": "Variabili: {variables} · Comandi: {commands} · Script: {scripts}"
    },
    "External tools": {"it": "Strumenti esterni"},
    "Choose executable": {"it": "Scegli eseguibile"},
    "Git executable": {"it": "Eseguibile Git"},
    "Checking Git…": {"it": "Verifica di Git…"},
    "Use PATH": {"it": "Usa PATH"},
    "Choose Git executable": {"it": "Scegli eseguibile Git"},
    "Git available: {path}": {"it": "Git disponibile: {path}"},
    "Git is unavailable.": {"it": "Git non è disponibile."},
    "Yes": {"it": "Sì"},
    "No": {"it": "No"},
    "Discard": {"it": "Scarta"},
    "No available items.": {"it": "Nessun elemento disponibile."},
    "Choose an item": {"it": "Scegli un elemento"},
    "File path": {"it": "Percorso del file"},
    "Manual start": {"it": "Avvio manuale"},
    "Automatic start": {"it": "Avvio automatico"},
    "Run command": {"it": "Esegui comando"},
    "Replace text": {"it": "Sostituisci testo"},
    "Replace text with regex": {"it": "Sostituisci testo con espressione regolare"},
    "Set INI value": {"it": "Imposta valore INI"},
    "Set JSON value": {"it": "Imposta valore JSON"},
    "Choose an action type": {"it": "Scegli il tipo di azione"},
    "The wizard guides setup before adding the action to the sequence.": {
        "it": "La procedura guidata configura l’azione prima di aggiungerla alla sequenza."
    },
    "Runs a reusable command.": {"it": "Esegue un comando riutilizzabile."},
    "Finds and replaces text in a file.": {"it": "Trova e sostituisce del testo in un file."},
    "Finds and replaces a regular expression.": {
        "it": "Trova e sostituisce un’espressione regolare."
    },
    "Sets a key in an INI file.": {"it": "Imposta una chiave in un file INI."},
    "Sets a key in a JSON file.": {"it": "Imposta una chiave in un file JSON."},
    "Creates a snapshot backup.": {"it": "Crea una copia di backup di uno snapshot."},
    "Set the name, file, and values. The fields depend on the selected action.": {
        "it": "Imposta nome, file e valori. I campi dipendono dall’azione selezionata."
    },
    "Review the action": {"it": "Controlla il riepilogo dell’azione"},
    "The action enters the sequence only after you confirm this step.": {
        "it": "L’azione entra nella sequenza solo dopo aver confermato questo passaggio."
    },
    "Configuration is valid": {"it": "Configurazione valida"},
    "After confirmation, the action is added to the end of the sequence.": {
        "it": "Dopo la conferma, l’azione viene aggiunta in fondo alla sequenza."
    },
    "Choose an action type before continuing.": {
        "it": "Scegli un tipo di azione prima di continuare."
    },
    "Event": {"it": "Evento"},
    "Catalogue ID (empty means all)": {"it": "ID catalogo (vuoto per tutti)"},
    "Snapshot IDs (comma separated)": {"it": "ID snapshot (separati da virgola)"},
    "Tags (comma separated)": {"it": "Tag (separati da virgola)"},
    "Find": {"it": "Trova"},
    "Replace with": {"it": "Sostituisci con"},
    "Pattern": {"it": "Espressione"},
    "Section": {"it": "Sezione"},
    "Snapshot source": {"it": "Origine snapshot"},
    "Backup type": {"it": "Tipo di backup"},
    "Catalogue ID": {"it": "ID catalogo"},
    "Location": {"it": "Posizione"},
    "Association source": {"it": "Origine associazione"},
    "Associated folder ID": {"it": "ID cartella associata"},
    "Local": {"it": "Locale"},
    "Configured": {"it": "Configurato"},
    "All": {"it": "Tutti"},
    "Selected": {"it": "Selezionato"},
    "Configured snapshot": {"it": "Snapshot configurato"},
    "Event snapshot": {"it": "Snapshot dell’evento"},
    "Installation": {"it": "Installazione"},
    "Remove the selected script?": {"it": "Rimuovere lo script selezionato?"},
    "Execution details": {"it": "Dettagli esecuzione"},
    "Reopen terminal": {"it": "Riapri terminale"},
    "Open working directory": {"it": "Apri cartella di lavoro"},
    "Stop active executions before removing this script.": {
        "it": "Interrompi le esecuzioni attive prima di rimuovere questo script."
    },
    "An execution started. Stop it before removing this script.": {
        "it": "È iniziata un’esecuzione. Interrompila prima di rimuovere lo script."
    },
    "This execution is no longer active.": {"it": "Questa esecuzione non è più attiva."},
    "An active execution cannot be removed.": {
        "it": "Non è possibile rimuovere un’esecuzione attiva."
    },
    "This execution is active or no longer available.": {
        "it": "Questa esecuzione è attiva o non è più disponibile."
    },
    "This execution is not yet available.": {"it": "Questa esecuzione non è ancora disponibile."},
    "Open logs": {"it": "Apri registri"},
    "The script is no longer available.": {"it": "Lo script non è più disponibile."},
    "This script has no manual start.": {"it": "Questo script non prevede un avvio manuale."},
    "Preparing": {"it": "Preparazione"},
    "Scripts running": {"it": "Script in esecuzione"},
    "No scripts yet.": {"it": "Nessuno script configurato."},
    "Starts": {"it": "Avvii"},
    "Build your script": {"it": "Componi il tuo script"},
    "Use Add trigger to choose how the script starts.": {
        "it": "Usa Aggiungi trigger per scegliere come avviare lo script.",
    },
    "Use Add action to build its steps.": {
        "it": "Usa Aggiungi azione per definire i passaggi.",
    },
    "Appearance": {"it": "Aspetto"},
    "Execution": {"it": "Esecuzione"},
    "Enter a script name": {"it": "Inserisci il nome dello script"},
    "Icon": {"it": "Icona"},
    "Color": {"it": "Colore"},
    "No description": {"it": "Nessuna descrizione"},
    "Teal": {"it": "Verde petrolio"},
    "Blue": {"it": "Blu"},
    "Purple": {"it": "Viola"},
    "Amber": {"it": "Ambra"},
    "Green": {"it": "Verde"},
    "Rose": {"it": "Rosa"},
    "Clock": {"it": "Orologio"},
    "Play": {"it": "Avvio"},
    "Automatic folder": {"it": "Cartella automatica"},
    "Manual folder": {"it": "Cartella manuale"},
    "Error handling": {"it": "Gestione degli errori"},
    "Continue after an error": {"it": "Continua dopo un errore"},
    "View used commands and variables": {"it": "Vedi comandi e variabili usati"},
    "Used commands and variables": {"it": "Comandi e variabili usati"},
    "Choose a working directory.": {"it": "Scegli una cartella di lavoro."},
    "Saved": {"it": "Salvato"},
    "Red": {"it": "Rosso"},
    "Indigo": {"it": "Indaco"},
    "Cyan": {"it": "Ciano"},
    "Slate": {"it": "Ardesia"},
    "Orange": {"it": "Arancione"},
    "Lime": {"it": "Verde lime"},
    "Plum": {"it": "Prugna"},
    "Brown": {"it": "Marrone"},
    "Preview": {"it": "Anteprima"},
    "Could not save script": {
        "it": "Impossibile salvare lo script",
    },
    "Could not import script": {
        "it": "Impossibile importare lo script",
    },
    "Snappy could not confirm the save for “{name}”.": {
        "it": "Snappy non ha potuto confermare il salvataggio di «{name}».",
    },
    ("Add at least one trigger with Add trigger to choose how the script starts."): {
        "it": (
            "Premi Aggiungi trigger e crea almeno un trigger per scegliere come avviare lo script."
        ),
    },
    ("Add at least one action with Add action to choose what the script does."): {
        "it": (
            "Premi Aggiungi azione e crea almeno un’azione per scegliere cosa deve fare lo script."
        ),
    },
    ("Choose a working folder with Choose folder, or select Automatic folder."): {
        "it": (
            "Usa Scegli cartella per indicare una cartella di lavoro oppure "
            "seleziona Cartella automatica."
        ),
    },
    (
        "Action “{node}” refers to a missing command ({reference}). Edit the "
        "action and select an available command."
    ): {
        "it": (
            "L’azione «{node}» usa un comando mancante ({reference}). Modifica "
            "l’azione e scegli un comando disponibile."
        ),
    },
    (
        "Command “{command}” uses the missing variable “{variable}”. Create it "
        "in Manage variables or update the command."
    ): {
        "it": (
            "Il comando «{command}» usa la variabile mancante «{variable}». Creala "
            "in Gestione variabili oppure modifica il comando."
        ),
    },
    ("Variable “{variable}” has no value. Set its value in Manage variables."): {
        "it": ("La variabile «{variable}» non ha un valore. Impostalo in Gestione variabili."),
    },
    (
        "Node “{node}” refers to a catalogue that is unavailable on this "
        "computer ({reference}). Edit the node and choose a local catalogue."
    ): {
        "it": (
            "Il nodo «{node}» usa un catalogo non disponibile su questo computer "
            "({reference}). Modifica il nodo e scegli un catalogo locale."
        ),
    },
    (
        "Node “{node}” refers to a snapshot that is unavailable on this "
        "computer ({reference}). Edit the node and choose an available "
        "snapshot."
    ): {
        "it": (
            "Il nodo «{node}» usa uno snapshot non disponibile su questo computer "
            "({reference}). Modifica il nodo e scegli uno snapshot disponibile."
        ),
    },
    (
        "Command “{command}” has an invalid shell path. Open Manage commands "
        "and select a configured shell."
    ): {
        "it": (
            "Il percorso della shell del comando «{command}» non è valido. Apri "
            "Gestione comandi e scegli una shell configurata."
        ),
    },
    (
        "The shell for command “{command}” is unavailable on this computer. "
        "Open Manage commands and choose a local shell."
    ): {
        "it": (
            "La shell del comando «{command}» non è disponibile su questo "
            "computer. Apri Gestione comandi e scegli una shell locale."
        ),
    },
    "Action “{node}” is incompatible with trigger “{trigger}”. {reason}": {
        "it": ("L’azione «{node}» è incompatibile con il trigger «{trigger}». {reason}"),
    },
    ("Choose a snapshot installation trigger or change the file location in the action."): {
        "it": (
            "Scegli un trigger di installazione snapshot oppure cambia la "
            "posizione del file nell’azione."
        ),
    },
    "Use an automatic trigger or select a specific snapshot in the action.": {
        "it": ("Usa un trigger automatico oppure seleziona uno snapshot specifico nell’azione."),
    },
    ("Choose a trigger that provides an existing snapshot or select a snapshot in the action."): {
        "it": (
            "Scegli un trigger che fornisce uno snapshot esistente oppure "
            "seleziona uno snapshot nell’azione."
        ),
    },
    ("Set the trigger to the same catalogue as the action's selected snapshot."): {
        "it": (
            "Configura il trigger per lo stesso catalogo dello snapshot selezionato nell’azione."
        ),
    },
    ("Select each unresolved item and choose Resolve selected before continuing."): {
        "it": (
            "Per ogni voce da sistemare, selezionala e premi Risolvi selezionato "
            "prima di continuare."
        ),
    },
    "Add or import this definition.": {
        "it": "Aggiungi o importa questa definizione.",
    },
    "Choose how to resolve the conflicting definitions.": {
        "it": "Scegli come risolvere il conflitto tra le definizioni.",
    },
    "Enter a value for this variable.": {
        "it": "Inserisci un valore per questa variabile.",
    },
    (
        "This definition or one of its dependencies changed elsewhere. Reopen "
        "it to review the latest version before saving again."
    ): {
        "it": (
            "La definizione o una sua dipendenza è stata modificata altrove. "
            "Riaprila per controllare la versione aggiornata prima di salvare."
        ),
    },
    (
        "Snappy could not check the local shells or catalogues. Reopen the "
        "Scripts page and try again."
    ): {
        "it": (
            "Snappy non ha potuto verificare le shell o i cataloghi locali. Riapri "
            "la pagina Script e riprova."
        ),
    },
    (
        "A saved definition is unavailable. Reopen the Scripts page and check "
        "the affected script or dependency before trying again."
    ): {
        "it": (
            "Una definizione salvata non è disponibile. Riapri la pagina Script e "
            "controlla lo script o la dipendenza interessata prima di riprovare."
        ),
    },
    ("Another operation is using the script files. Wait for it to finish, then try again."): {
        "it": (
            "Un’altra operazione sta usando i file degli script. Attendi che finisca, poi riprova."
        ),
    },
    ("This file is not valid JSON. Select an intact Snappy export or correct line {line}."): {
        "it": (
            "Il file JSON non è valido. Seleziona un’esportazione integra di "
            "Snappy oppure correggi la riga {line}."
        ),
    },
    (
        "Snappy does not have permission to access a required file. Check the "
        "file or folder permissions and try again."
    ): {
        "it": (
            "Snappy non ha il permesso di accedere a un file necessario. Controlla "
            "i permessi del file o della cartella e riprova."
        ),
    },
    ("A required file could not be found. Check the selected file or folder and try again."): {
        "it": ("Manca un file necessario. Controlla il file o la cartella selezionati e riprova."),
    },
    (
        "Snappy could not confirm the save. Reopen the Scripts page to let it "
        "recover the pending changes before retrying."
    ): {
        "it": (
            "Snappy non ha potuto confermare il salvataggio. Riapri la pagina "
            "Script per recuperare le modifiche in sospeso prima di riprovare."
        ),
    },
    (
        "Snappy could not read or write a required file. Check the location "
        "and available space, then try again."
    ): {
        "it": (
            "Snappy non ha potuto leggere o scrivere un file necessario. Controlla "
            "la posizione e lo spazio disponibile, poi riprova."
        ),
    },
    ("The file contains missing or invalid fields. Select a fresh JSON export from Snappy."): {
        "it": (
            "Il file contiene campi mancanti o non validi. Seleziona una nuova "
            "esportazione JSON di Snappy."
        ),
    },
    "This file uses a script format this version of Snappy cannot read.": {
        "it": ("Il file usa un formato script che questa versione di Snappy non supporta."),
    },
    "Select a valid script or definition JSON exported by Snappy.": {
        "it": (
            "Seleziona un file JSON valido di uno script o di una definizione esportati da Snappy."
        ),
    },
    "Select a script or definition JSON exported by Snappy.": {
        "it": ("Seleziona il file JSON di uno script o di una definizione esportati da Snappy."),
    },
    "Select a regular Snappy JSON file within the import size limit.": {
        "it": ("Seleziona un normale file JSON di Snappy che rientri nel limite di importazione."),
    },
    "The selected file is too large to import.": {
        "it": "Il file selezionato è troppo grande per essere importato.",
    },
    ("The selected file changed while Snappy was reading it. Select it again."): {
        "it": ("Il file selezionato è cambiato durante la lettura. Selezionalo di nuovo."),
    },
    ("The import file changed after review. Import it again to review the latest contents."): {
        "it": (
            "Il file è cambiato dopo la verifica. Importalo di nuovo per "
            "controllare i contenuti aggiornati."
        ),
    },
    "Choose a writable folder and a valid filename for the export.": {
        "it": "Per esportare, scegli una cartella scrivibile e un nome file valido.",
    },
    ("The destination file changed after confirmation. Review the export destination again."): {
        "it": (
            "Il file di destinazione è cambiato dopo la conferma. Controlla di "
            "nuovo la destinazione."
        ),
    },
    ("A command used by this script is missing. Restore it or edit the action before exporting."): {
        "it": (
            "Manca un comando usato dallo script. Ripristinalo oppure modifica "
            "l’azione prima di esportare."
        ),
    },
    (
        "A variable used by a command is missing. Create it or remove it from "
        "the command before exporting."
    ): {
        "it": (
            "Manca una variabile usata da un comando. Creala oppure rimuovila dal "
            "comando prima di esportare."
        ),
    },
    ("Snappy could not read this script file. Select an intact UTF-8 JSON export."): {
        "it": (
            "Snappy non ha potuto leggere lo script. Seleziona un’esportazione "
            "JSON integra in UTF-8."
        ),
    },
    (
        "A node in this file uses an action or trigger that this version of "
        "Snappy does not support."
    ): {
        "it": (
            "Un nodo del file usa un’azione o un trigger non supportati da questa "
            "versione di Snappy."
        ),
    },
    ("The file has an invalid list of commands or variables. Export it again from Snappy."): {
        "it": (
            "Il file contiene un elenco di comandi o variabili non valido. "
            "Esportalo di nuovo da Snappy."
        ),
    },
    ("The file is missing required sharing information. Export it again from Snappy."): {
        "it": (
            "Nel file mancano informazioni necessarie per la condivisione. "
            "Esportalo di nuovo da Snappy."
        ),
    },
    ("This script could not be opened. Refresh the Scripts page and check that it still exists."): {
        "it": (
            "Impossibile aprire lo script. Aggiorna la pagina Script e verifica "
            "che sia ancora disponibile."
        ),
    },
    (
        "A command used by this script is unavailable. Check its actions and "
        "Manage commands before running it again."
    ): {
        "it": (
            "Un comando dello script non è disponibile. Controlla le azioni e "
            "Gestione comandi prima di rieseguirlo."
        ),
    },
    (
        "A variable used by this script is unavailable. Check its commands and "
        "Manage variables before running it again."
    ): {
        "it": (
            "Una variabile dello script non è disponibile. Controlla i comandi e "
            "Gestione variabili prima di rieseguirlo."
        ),
    },
    "Enter a name and remove any invalid characters.": {
        "it": "Inserisci un nome e rimuovi eventuali caratteri non validi.",
    },
    "Snappy could not complete the operation. Try again.": {
        "it": "Snappy non ha potuto completare l’operazione. Riprova.",
    },
    "Fix these problems before saving “{name}”.": {
        "it": "Correggi questi problemi prima di salvare «{name}».",
    },
    "Enter a name for the trigger or action.": {
        "it": "Inserisci un nome per il trigger o l’azione.",
    },
    "Correct the regular expression in the action and try again.": {
        "it": "Correggi l’espressione regolare nell’azione e riprova.",
    },
    "Enter a path relative to the selected folder.": {
        "it": "Inserisci un percorso relativo alla cartella selezionata.",
    },
    "Choose a local file or enter its full path.": {
        "it": "Scegli un file locale o inserisci il suo percorso completo.",
    },
    "Choose a catalogue for this trigger.": {
        "it": "Scegli un catalogo per questo trigger.",
    },
    "Choose a specific catalogue before choosing snapshots.": {
        "it": "Scegli un catalogo specifico prima di selezionare gli snapshot.",
    },
    "Choose both a catalogue and a snapshot for the action.": {
        "it": "Scegli sia un catalogo sia uno snapshot per l’azione.",
    },
    "Choose the file this action should change.": {
        "it": "Scegli il file che l’azione deve modificare.",
    },
    "Choose the snapshot folder that contains the file.": {
        "it": "Scegli la cartella dello snapshot che contiene il file.",
    },
    "Enter a command timeout of at least one second.": {
        "it": "Inserisci un timeout del comando di almeno un secondo.",
    },
    "Choose a supported encoding for the command output.": {
        "it": "Scegli una codifica supportata per l’output del comando.",
    },
    (
        "Use letters, numbers and underscores for the variable name. "
        "Start with a letter or underscore."
    ): {
        "it": (
            "Usa lettere, numeri e trattini bassi per il nome della variabile. "
            "Inizia con una lettera o un trattino basso."
        ),
    },
    "Keep one manual trigger and remove the duplicate.": {
        "it": "Mantieni un solo trigger manuale e rimuovi il duplicato.",
    },
    (
        "The connected repositories are unavailable or busy. "
        "Check Manage repositories and try again."
    ): {
        "it": (
            "I repository collegati sono occupati o non disponibili. "
            "Controlla Gestione repository e riprova."
        ),
    },
    "Connect a repository in Manage repositories before importing a script.": {
        "it": "Collega un repository in Gestione repository prima di importare uno script.",
    },
    "Configure the trigger": {
        "it": "Configura il trigger",
    },
    "Review the trigger": {
        "it": "Rivedi il trigger",
    },
    "Name the trigger and choose whether automatic starts should be enabled.": {
        "it": "Dai un nome al trigger e scegli se abilitare gli avvii automatici.",
    },
    "Review all trigger settings before saving.": {
        "it": "Controlla tutte le impostazioni del trigger prima di salvare.",
    },
    "Leave automatic starts disabled": {
        "it": "Lascia disattivati gli avvii automatici",
    },
    "You can enable automatic starts later in the script's execution settings.": {
        "it": (
            "Puoi abilitare gli avvii automatici più tardi nelle impostazioni di "
            "esecuzione dello script."
        ),
    },
    "Select command": {"it": "Seleziona comando"},
    "No command selected": {"it": "Nessun comando selezionato"},
    "Action details": {"it": "Dettagli azione"},
    "Choose the target file": {"it": "Scegli il file di destinazione"},
    "Action settings": {"it": "Impostazioni dell’azione"},
    "Installed snapshot": {"it": "Snapshot installato"},
    "Full file path": {"it": "Percorso completo del file"},
    "Path relative to the selected folder": {"it": "Percorso relativo alla cartella selezionata"},
    "Choose file": {"it": "Scegli file"},
    "Correct the JSON value at line {line}, column {column}.": {
        "it": "Correggi il valore JSON alla riga {line}, colonna {column}.",
    },
    "Notes": {"it": "Note"},
    "Stop script executions before changing the catalogue.": {
        "it": "Interrompi gli script prima di cambiare catalogo."
    },
    "Enable automatic starts": {"it": "Abilita avvii automatici"},
    "Manage scripts and their executions.": {"it": "Gestisci script ed esecuzioni."},
    "Executions": {"it": "Esecuzioni"},
    "Stopping": {"it": "Interruzione in corso"},
    "Manual": {"it": "Manuale"},
    "Automatic": {"it": "Automatico"},
    "Automatic disabled": {"it": "Avvio automatico disabilitato"},
    "running": {"it": "in esecuzione"},
    "Stop all active script executions before closing Snappy.": {
        "it": "Interrompi tutti gli script attivi prima di chiudere Snappy."
    },
    "Automatic working directory": {"it": "Cartella di lavoro automatica"},
    "Stop after the first error": {"it": "Interrompi al primo errore"},
    "Configure starts, then define what the script does in order.": {
        "it": "Configura gli avvii, poi definisci in ordine cosa deve fare lo script."
    },
    "Script name": {"it": "Nome script"},
    "Description (optional)": {"it": "Descrizione (facoltativa)"},
    "Notes (optional)": {"it": "Note (facoltative)"},
    "Choose folder": {"it": "Scegli cartella"},
    "If left blank, Snappy creates a separate working folder for each run.": {
        "it": "Se lasci vuoto, Snappy crea una cartella di lavoro separata per ogni esecuzione."
    },
    "Automatic starts": {"it": "Avvii automatici"},
    "Allow this script to start when one of its automatic triggers fires.": {
        "it": "Consenti allo script di avviarsi quando scatta uno dei suoi trigger automatici.",
    },
    "Skip later actions when one action fails.": {
        "it": "Salta le azioni successive se una fallisce."
    },
    "Allow automatic triggers to start this script.": {
        "it": "Consenti ai trigger automatici di avviare questo script."
    },
    "Triggers": {"it": "Trigger"},
    "Actions · execution sequence": {"it": "Azioni · sequenza di esecuzione"},
    "Add a manual or automatic trigger to start the script.": {
        "it": "Aggiungi un trigger manuale o automatico per avviare lo script."
    },
    "Add actions with the guided action wizard.": {
        "it": "Aggiungi azioni con la procedura guidata."
    },
    "{count} triggers · {actions} actions · Actions are added only after the wizard is complete.": {
        "it": (
            "{count} trigger · {actions} azioni · Le azioni vengono aggiunte dopo "
            "la procedura guidata."
        )
    },
    "Tags: {tags}": {"it": "Tag: {tags}"},
    "Node options": {"it": "Opzioni nodo"},
    "Nodes": {"it": "Nodi"},
    "Commands": {"it": "Comandi"},
    "Unsaved changes": {"it": "Modifiche non salvate"},
    "Save changes before closing?": {"it": "Salvare le modifiche prima di chiudere?"},
    "Save script": {"it": "Salva script"},
    "Configure node": {"it": "Configura nodo"},
    "Target file": {"it": "File di destinazione"},
    "Enter a node name.": {"it": "Inserisci il nome del nodo."},
    "Replace first match only": {"it": "Sostituisci solo la prima corrispondenza"},
    "Select a command.": {"it": "Seleziona un comando."},
    "Invalid node": {"it": "Nodo non valido"},
    (
        "Used only for new scripts. When unset, each execution gets its own directory. "
        "Existing scripts stay unchanged."
    ): {
        "it": (
            "Usata solo per i nuovi script. Se non impostata, ogni esecuzione ha una propria "
            "cartella. Gli script esistenti non vengono modificati."
        )
    },
    "Use automatic directory": {"it": "Usa cartella automatica"},
    "Closing an active terminal": {"it": "Chiusura di un terminale attivo"},
    "Choose whether closing the terminal stops or keeps the execution.": {
        "it": "Scegli se chiudere il terminale interrompe o mantiene l’esecuzione."
    },
    "Keep execution directories": {"it": "Conserva le cartelle di esecuzione"},
    "Remove expired automatic working directories. Once recovery is closed, dismissed run "
    "definitions and previews are cleared. Dismissed records and attached logs are permanently "
    "deleted after this period when any automatic directory has been removed.": {
        "it": (
            "Rimuove le cartelle di lavoro automatiche scadute. Quando il recupero è concluso, "
            "le definizioni e le anteprime delle esecuzioni rimosse vengono cancellate. I record "
            "e i log associati vengono eliminati definitivamente dopo questo periodo, quando la "
            "cartella automatica è stata rimossa."
        )
    },
    "Automatic per execution": {"it": "Automatica per ogni esecuzione"},
    "Script cancelled": {"it": "Script annullato"},
    "Script completed with errors": {"it": "Script terminato con errori"},
    "File…": {"it": "File…"},
    "Folder…": {"it": "Cartella…"},
    "Executable": {"it": "Eseguibile"},
    "Variables": {"it": "Variabili"},
    "Local value": {"it": "Valore locale"},
    "Shared value": {"it": "Valore condiviso"},
    "Shell profile": {"it": "Profilo shell"},
    "A definition with this identity already exists.": {
        "it": "Esiste già una definizione con questa identità."
    },
    "Affected scripts": {"it": "Script interessati"},
    "Disable automatic starts for: ": {"it": "Disattivare gli avvii automatici per: "},
    "Manage definitions": {"it": "Gestisci definizioni"},
    "Info": {"it": "Info"},
    "No previous values.": {"it": "Nessun valore precedente."},
    "Script variable information": {"it": "Informazioni sulla variabile dello script"},
    "Used by: ": {"it": "Utilizzata da: "},
    "Author:": {"it": "Autore:"},
    "Choose the local command or create a copy of the imported command.": {
        "it": "Scegli il comando locale o crea una copia del comando importato."
    },
    "Command conflict": {"it": "Conflitto tra comandi"},
    "Create copy": {"it": "Crea copia"},
    "Imported command:": {"it": "Comando importato:"},
    "Local command:": {"it": "Comando locale:"},
    "Replace this variable? Commands using it: ": {
        "it": "Sostituire la variabile? Comandi che la utilizzano: "
    },
    "Resolve all dependencies before continuing.": {
        "it": "Risolvi tutte le dipendenze prima di continuare."
    },
    "Resolve dependencies": {"it": "Risolvi dipendenze"},
    "Resolve selected": {"it": "Risolvi selezionata"},
    "Resolve this command conflict before continuing.": {
        "it": "Risolvi il conflitto tra comandi prima di continuare."
    },
    "Review command": {"it": "Esamina comando"},
    "Shell:": {"it": "Shell:"},
    "Use local": {"it": "Usa locale"},
    "Variable conflict": {"it": "Conflitto tra variabili"},
    "Choose a previous value": {"it": "Scegli un valore precedente"},
    "Edit script variable": {"it": "Modifica variabile dello script"},
    "New script variable": {"it": "Nuova variabile dello script"},
    "Created": {"it": "Creato"},
    "Enter a valid number.": {"it": "Inserisci un numero valido."},
    "Modified": {"it": "Modificato"},
    "Number": {"it": "Numero"},
    "Path": {"it": "Percorso"},
    "Previous values": {"it": "Valori precedenti"},
    "Select a path": {"it": "Seleziona un percorso"},
    "String": {"it": "Stringa"},
    "Type": {"it": "Tipo"},
    "Choose a shell available on this computer.": {
        "it": "Scegli una shell disponibile su questo computer."
    },
    "Reuse": {"it": "Riutilizza"},
    "Missing": {"it": "Mancante"},
    "Conflict": {"it": "Conflitto"},
    "Value required": {"it": "Valore richiesto"},
    "Variable": {"it": "Variabile"},
    "Check for updates automatically": {"it": "Controlla automaticamente gli aggiornamenti"},
    "Check GitHub Releases daily and download available updates.": {
        "it": "Controlla ogni giorno le release di GitHub e scarica gli aggiornamenti disponibili."
    },
    "Check now": {"it": "Controlla ora"},
    "Application updates": {"it": "Aggiornamenti dell’applicazione"},
    "Download an available update and install it when Snappy closes.": {
        "it": "Scarica gli aggiornamenti disponibili e installali alla chiusura di Snappy."
    },
    "Automatic updates": {"it": "Aggiornamenti automatici"},
    "Updates are available in the installed Snappy application.": {
        "it": "Gli aggiornamenti sono disponibili nell’applicazione Snappy installata."
    },
    "An update check is already running.": {
        "it": "È già in corso un controllo degli aggiornamenti."
    },
    "Updates are not available for this operating system or architecture.": {
        "it": "Gli aggiornamenti non sono disponibili per questo sistema operativo o architettura."
    },
    "Checking for updates…": {"it": "Controllo degli aggiornamenti…"},
    "Snappy is up to date.": {"it": "Snappy è aggiornato."},
    "You are using the latest Snappy version.": {
        "it": "Stai usando la versione più recente di Snappy."
    },
    "The update was downloaded, but its install folder is not writable.": {
        "it": "L’aggiornamento è stato scaricato, ma la cartella di installazione non è scrivibile."
    },
    (
        "The update is ready, but Snappy is installed in a protected folder. "
        "Move it to a folder writable by your user to enable automatic updates."
    ): {
        "it": (
            "L’aggiornamento è pronto, ma Snappy è installato in una cartella protetta. "
            "Spostalo in una cartella scrivibile dal tuo utente per abilitare gli aggiornamenti "
            "automatici."
        )
    },
    "Update downloaded": {"it": "Aggiornamento scaricato"},
    "Update ready": {"it": "Aggiornamento pronto"},
    "Version {version} will install when Snappy closes.": {
        "it": "La versione {version} verrà installata alla chiusura di Snappy."
    },
    "Snappy {version} has been downloaded. It will install automatically when you close Snappy.": {
        "it": (
            "Snappy {version} è stato scaricato. Verrà installato automaticamente alla chiusura "
            "di Snappy."
        )
    },
    "Could not check for updates.": {"it": "Impossibile controllare gli aggiornamenti."},
    "Update check failed": {"it": "Controllo degli aggiornamenti non riuscito"},
    "The current application version is unavailable.": {
        "it": "La versione corrente dell’applicazione non è disponibile."
    },
    "Execution mode": {"it": "Modalità di esecuzione"},
    "In background": {"it": "In background"},
    "Interactive terminal": {"it": "Terminale interattivo"},
    "Script terminal": {"it": "Terminale dello script"},
    "Stop script?": {"it": "Fermare lo script?"},
    "Closing the terminal will cancel the running script.": {
        "it": "Chiudere il terminale annullerà lo script in esecuzione."
    },
    "Invalid command execution mode.": {"it": "Modalità di esecuzione del comando non valida."},
    "Load the shell profile": {"it": "Carica il profilo della shell"},
    "Shell startup": {"it": "Avvio della shell"},
    "Invalid shell profile option.": {"it": "Opzione del profilo della shell non valida."},
    "Load the startup files supported by this shell.": {
        "it": "Carica i file di avvio supportati dalla shell."
    },
    "The selected shell does not support loading a startup profile.": {
        "it": "La shell selezionata non supporta il caricamento di un profilo di avvio."
    },
    "Client": {"it": "Client"},
    "Tool": {"it": "Strumento"},
    "Partial": {"it": "Parziale"},
    "Change": {"it": "Modifica"},
    "Starting…": {"it": "Avvio in corso…"},
    "The server is disabled in Settings.": {"it": "Il server è disattivato nelle impostazioni."},
    "The server is initializing.": {"it": "Inizializzazione del server."},
    "The server accepts authenticated clients.": {"it": "Il server accetta client autenticati."},
    "Server error": {"it": "Errore del server"},
    "The server could not listen on the configured port.": {
        "it": "Impossibile avviare il server sulla porta configurata."
    },
    "List snapshots in the active catalogue.": {"it": "Elenca gli snapshot del catalogo attivo."},
    "Returns snapshot metadata, total count, unreadable IDs and the next offset.": {
        "it": "Restituisce metadati, totale, ID illeggibili e posizione della pagina successiva."
    },
    "Read details for a snapshot by ID.": {
        "it": "Mostra i dettagli di uno snapshot tramite il suo ID."
    },
    "Returns metadata, custom fields and associated folders.": {
        "it": "Restituisce metadati, campi personalizzati e cartelle associate."
    },
    "Search file contents or names in stored snapshots.": {
        "it": "Cerca nei nomi o nei contenuti dei file archiviati."
    },
    "Returns matches with paths, line numbers and previews, plus pagination and scan issues.": {
        "it": "Restituisce percorsi, righe, anteprime, paginazione ed errori di scansione."
    },
    "Number of results to skip.": {"it": "Numero di risultati da saltare."},
    "Maximum number of results to return.": {"it": "Numero massimo di risultati da restituire."},
    "ID of the snapshot to read.": {"it": "ID dello snapshot da consultare."},
    "Text or regular expression to match.": {"it": "Testo o espressione regolare da cercare."},
    "Interpret the query as plain text or a regular expression.": {
        "it": "Interpreta la ricerca come testo semplice o espressione regolare."
    },
    "Search file contents or names.": {"it": "Cerca nel contenuto o nel nome dei file."},
    "Optional snapshot IDs. Omit to search the active catalogue.": {
        "it": "ID facoltativi. Se omessi, cerca nel catalogo attivo."
    },
    "Show details": {"it": "Mostra dettagli"},
    "Hide details": {"it": "Nascondi dettagli"},
    "Hide snapshots with no results": {"it": "Nascondi gli snapshot senza risultati"},
    "When opening saved search results, omit snapshots with zero matches.": {
        "it": (
            "Quando riapri i risultati di una ricerca salvata, nascondi gli snapshot "
            "senza corrispondenze."
        )
    },
    "Required": {"it": "Obbligatorio"},
    "Optional": {"it": "Facoltativo"},
    "Response": {"it": "Risposta"},
    "Copy request example": {"it": "Copia esempio richiesta"},
    "Request history": {"it": "Cronologia richieste"},
    "Tools": {"it": "Strumenti"},
    "MCP server": {"it": "Server MCP"},
    "HTTP endpoint": {"it": "Endpoint HTTP"},
    "Copy endpoint": {"it": "Copia endpoint"},
    "Endpoint copied": {"it": "Endpoint copiato"},
    "Copied to clipboard: {endpoint}": {"it": "Copiato negli appunti: {endpoint}"},
    "Monitor requests to the snapshot MCP server.": {
        "it": "Monitora le richieste al server MCP degli snapshot."
    },
    "No MCP tool requests recorded.": {"it": "Nessuna chiamata MCP registrata."},
    "Last request received: {datetime}": {"it": "Ultima richiesta ricevuta: {datetime}"},
    "MCP server is disabled.": {"it": "Il server MCP è disattivato."},
    "MCP server is unavailable.": {"it": "Il server MCP non è disponibile."},
    "Waiting for the MCP server…": {"it": "In attesa del server MCP…"},
    "Listening at {url}": {"it": "In ascolto su {url}"},
    "Could not start MCP on port {port}.": {"it": "Impossibile avviare MCP sulla porta {port}."},
    "The MCP request history is unavailable.": {
        "it": "Lo storico delle richieste MCP non è disponibile."
    },
    "Could not open MCP client credentials.": {
        "it": "Impossibile leggere le credenziali dei client MCP."
    },
    "Could not create an MCP client token.": {"it": "Impossibile creare il token del client MCP."},
    "Could not revoke the MCP client token.": {
        "it": "Impossibile revocare il token del client MCP."
    },
    "MCP client token": {"it": "Token del client MCP"},
    "Save this token in your MCP client. Snappy shows it only once.": {
        "it": "Salva questo token nel client MCP. Snappy lo mostra una volta sola."
    },
    "Copy token": {"it": "Copia token"},
    "Script execution workers": {"it": "Thread di esecuzione degli script"},
    "Fewer workers reduce peak memory but may delay queued commands.": {
        "it": "Meno thread riducono i picchi di memoria ma possono rallentare i comandi in coda."
    },
    "Automatic event workers": {"it": "Eventi automatici in parallelo"},
    "Limit parallel preparation of automatic scripts.": {
        "it": "Limita la preparazione simultanea degli script automatici."
    },
    "Concurrent MCP searches": {"it": "Ricerche MCP simultanee"},
    "Extra searches are rejected while all slots are busy.": {
        "it": "Quando il limite è raggiunto, le ulteriori richieste di ricerca vengono rifiutate."
    },
    "Enable MCP server": {"it": "Abilita server MCP"},
    "Allow authenticated clients to read the active catalogue.": {
        "it": "Consenti ai client autenticati di leggere il catalogo attivo."
    },
    "MCP port": {"it": "Porta MCP"},
    "Local listening port": {"it": "Porta di ascolto locale"},
    "Create token": {"it": "Crea token"},
    "Client name": {"it": "Nome del client"},
    "MCP client access": {"it": "Accesso client MCP"},
    "Create a bearer token for an MCP client. Reusing the name replaces its token.": {
        "it": "Crea un token bearer per un client MCP. Riutilizzando il nome sostituisci il token."
    },
    "Replace client token": {"it": "Sostituisci token del client"},
    "The existing token for {name} will stop working.": {
        "it": "Il token esistente per {name} verrà disattivato."
    },
    "Revoke token": {"it": "Revoca token"},
    "Revoke MCP access": {"it": "Revoca accesso MCP"},
    "Disable access for a previously authorized client.": {
        "it": "Disabilita l’accesso per un client già autorizzato."
    },
    "No MCP clients configured.": {"it": "Nessun client MCP configurato."},
    "MCP request history": {"it": "Cronologia richieste MCP"},
    "Delete all requests recorded in the MCP history.": {
        "it": "Elimina tutte le richieste registrate nella cronologia MCP."
    },
    "Permanently delete all recorded MCP requests.": {
        "it": "Elimina definitivamente tutte le richieste MCP registrate."
    },
    "Clear MCP request history": {"it": "Cancella la cronologia richieste MCP"},
    "This will permanently delete all requests recorded in the MCP history.": {
        "it": (
            "Verranno eliminate definitivamente tutte le richieste registrate nella cronologia MCP."
        )
    },
    "Requests to delete": {"it": "Richieste da eliminare"},
    "All recorded MCP requests": {"it": "Tutte le richieste MCP registrate"},
    "Could not clear MCP request history.": {
        "it": "Impossibile cancellare la cronologia delle richieste MCP."
    },
    "The MCP request history could not be cleared.": {
        "it": "Impossibile cancellare la cronologia delle richieste MCP."
    },
    "MCP request history cleared": {"it": "Cronologia richieste MCP cancellata"},
    "All MCP requests have been deleted.": {"it": "Tutte le richieste MCP sono state eliminate."},
    "Reading backups...": {"it": "Lettura dei backup…"},
    "There are no managed backups to delete.": {"it": "Non ci sono backup gestiti da eliminare."},
    "Only the backup archives listed below will be deleted.": {
        "it": "Verranno eliminati esclusivamente gli archivi elencati qui sotto."
    },
    "The confirmed backups were deleted successfully.": {
        "it": "I backup confermati sono stati eliminati."
    },
    "Waiting for the catalogue...": {"it": "In attesa di accedere al catalogo…"},
    "Catalogue unavailable": {"it": "Catalogo non disponibile"},
    "Preparing...": {"it": "Preparazione…"},
    "Checking the transaction journal...": {"it": "Controllo del registro delle transazioni…"},
    "Recovering an interrupted operation...": {"it": "Recupero di un’operazione interrotta…"},
    "Reading the catalogue...": {"it": "Lettura del catalogo…"},
    "Validating...": {"it": "Validazione…"},
    "Copying files...": {"it": "Copia dei file…"},
    "Creating backup...": {"it": "Creazione del backup…"},
    "Extracting archive...": {"it": "Estrazione dell’archivio…"},
    "Verifying files...": {"it": "Verifica dei file…"},
    "Applying changes...": {"it": "Applicazione delle modifiche…"},
    "Reverting changes...": {"it": "Annullamento delle modifiche…"},
    "Finalizing...": {"it": "Finalizzazione…"},
    "Operation completed": {"it": "Operazione completata"},
    "Operation cancelled": {"it": "Operazione annullata"},
    "Operation failed": {"it": "Operazione non riuscita"},
    "Checking associated folders...": {"it": "Controllo delle cartelle associate…"},
    "Cancel wait": {"it": "Annulla attesa"},
    "Choose an absolute catalogue path.": {"it": "Scegli un percorso assoluto per il catalogo."},
    "The backup path could not be saved: {error}": {
        "it": "Impossibile salvare il percorso dei backup: {error}"
    },
    "Invalid regular expression": {"it": "Espressione regolare non valida"},
    "Search error": {"it": "Errore di ricerca"},
    "The search could not be started: {error}": {"it": "Impossibile avviare la ricerca: {error}"},
    "Invalid regular expression: {error}": {"it": "Espressione regolare non valida: {error}"},
    "Search settings": {"it": "Impostazioni di ricerca"},
    "Case sensitive": {"it": "Distingui maiuscole/minuscole"},
    "Match whole word": {"it": "Cerca solo parole intere"},
    "Copy strategy": {"it": "Strategia di copia"},
    "Verified copies retry when the source changes during copying.": {
        "it": "La copia verificata riprova se la sorgente cambia durante la copia."
    },
    "Standard": {"it": "Standard"},
    "Verified": {"it": "Verificata"},
    "Metadata to preserve": {"it": "Metadati da conservare"},
    "Extended mode also preserves additional filesystem metadata where supported.": {
        "it": "La modalità estesa conserva anche i metadati aggiuntivi supportati dal filesystem."
    },
    "Basic": {"it": "Base"},
    "Extended": {"it": "Estesa"},
    "Temporary archive directory": {"it": "Cartella temporanea degli archivi"},
    "Automatic location": {"it": "Posizione automatica"},
    "Use automatic location": {"it": "Usa posizione automatica"},
    "Select the temporary archive directory": {
        "it": "Seleziona la cartella temporanea degli archivi"
    },
    "Maximum expanded archive size": {"it": "Dimensione massima dell’archivio decompresso"},
    "Maximum total uncompressed size in a snapshot archive.": {
        "it": "Dimensione totale massima dei dati decompressi in un archivio snapshot."
    },
    "Maximum archive entries": {"it": "Numero massimo di voci per archivio"},
    "Maximum number of files, folders and metadata entries in a snapshot archive.": {
        "it": "Numero massimo di file, cartelle e voci di metadati in un archivio snapshot."
    },
    "Backup ZIP compression": {"it": "Compressione ZIP dei backup"},
    (
        "Choose the tradeoff between backup speed and ZIP size. "
        "Already-compressed images and videos may shrink very little."
    ): {
        "it": (
            "Scegli il compromesso tra velocità e dimensione del backup ZIP. Immagini e video già "
            "compressi possono ridursi poco."
        )
    },
    "Faster (level 1)": {"it": "Più veloce (livello 1)"},
    "Default (level 6)": {"it": "Predefinito (livello 6)"},
    "More compact (level 9)": {"it": "Più compatto (livello 9)"},
    "Maximum results per snapshot": {"it": "Numero massimo di risultati per snapshot"},
    "Maximum number of matches displayed for each snapshot.": {
        "it": "Numero massimo di corrispondenze mostrate per ogni snapshot."
    },
    "Include hidden items": {"it": "Includi elementi nascosti"},
    "Include hidden files and folders in catalogue searches.": {
        "it": "Includi file e cartelle nascosti nelle ricerche del catalogo."
    },
    "Regex timeout": {"it": "Timeout delle regex"},
    "Search file extensions": {"it": "Estensioni dei file di ricerca"},
    "Manage the extensions available in catalogue search.": {
        "it": "Gestisci le estensioni disponibili nella ricerca del catalogo."
    },
    "Add extension": {"it": "Aggiungi estensione"},
    "Enter a file extension (for example .py)": {"it": "Inserisci un’estensione, ad esempio .py"},
    "The extension cannot be empty or already existing": {
        "it": "L’estensione non può essere vuota o già presente"
    },
    "Are you sure you want to delete this extension?": {
        "it": "Sei sicuro di voler eliminare questa estensione?"
    },
    "Time allowed for each regular-expression match operation.": {
        "it": "Tempo consentito per ogni operazione di corrispondenza delle espressioni regolari."
    },
    "Maximum search duration": {"it": "Durata massima ricerca"},
    "Stop a search after this total duration and keep the results found so far.": {
        "it": "Interrompe la ricerca dopo questo tempo totale e conserva i risultati già trovati."
    },
    "The search timed out. Waiting for active tasks to stop; partial results will be kept.": {
        "it": (
            "Tempo massimo superato. Attendo l’arresto delle attività e "
            "conservo i risultati parziali."
        )
    },
    "Search interrupted by timeout (partial results)": {
        "it": "Ricerca interrotta per timeout (risultati parziali)"
    },
    "search.failed": {"en": "search failed", "it": "ricerca non riuscita"},
    "search.partial": {
        "en": "search results are incomplete",
        "it": "risultati della ricerca incompleti",
    },
    "Search cancelled": {"it": "Ricerca annullata"},
    "Search results are incomplete": {"it": "I risultati della ricerca sono incompleti"},
    "More matches were found than can be displayed.": {
        "it": "Sono state trovate più corrispondenze di quante ne possano essere mostrate."
    },
    "Expand search": {"it": "Amplia ricerca"},
    "The file limit was reached. Some files were skipped.": {
        "it": "È stato raggiunto il limite di file. Alcuni file sono stati saltati."
    },
    "Grant Everyone full control": {"it": "Concedi il controllo completo a Everyone"},
    "On Windows, grant Everyone full control of installed folders and their contents.": {
        "it": (
            "Su Windows, concedi a Everyone il controllo completo sulle cartelle installate e "
            "sul loro contenuto."
        )
    },
    "Captured copies in the snapshot": {"it": "Copie catturate nello snapshot"},
    "Current files in the local folders": {"it": "File correnti nelle cartelle locali"},
    "Choose the source of the exported files": {"it": "Scegli l’origine dei file da esportare"},
    "Operation already in progress": {"it": "Operazione già in corso"},
    "Wait for the current operation to finish before starting another.": {
        "it": "Attendi il completamento dell’operazione in corso prima di avviarne un’altra."
    },
    "Automatic backup is disabled.": {"it": "Il backup automatico è disattivato."},
    "No backup of existing local destination folders will be created before installation.": {
        "it": (
            "Prima dell’installazione non verrà creato un backup delle cartelle locali di "
            "destinazione già esistenti."
        )
    },
    "The contents of existing local destination folders will be backed up here.": {
        "it": "Qui verrà salvato il contenuto delle cartelle locali di destinazione già esistenti."
    },
    "The current stored snapshot version will not be backed up before the operation.": {
        "it": (
            "La versione attuale dello snapshot nel catalogo non verrà salvata prima "
            "dell’operazione."
        )
    },
    "The current stored snapshot version will be backed up here before the operation.": {
        "it": (
            "Qui verrà salvata la versione attuale dello snapshot nel catalogo prima "
            "dell’operazione."
        )
    },
    "Stored snapshot": {"it": "Snapshot archiviato"},
    "Stored copies to remove": {"it": "Copie archiviate da rimuovere"},
    "Folders to capture": {"it": "Cartelle da acquisire"},
    "You are about to save changes to “{name}”.": {
        "it": "Stai per salvare le modifiche allo snapshot «{name}»."
    },
    "Catalogue destination": {"it": "Catalogo di destinazione"},
    "You are about to create the snapshot “{name}”.": {
        "it": "Stai per creare lo snapshot «{name}»."
    },
    "Source archive": {"it": "Archivio di origine"},
    "Replace folders": {"it": "Sostituzione delle cartelle"},
    "Merge folders": {"it": "Unione delle cartelle"},
    "The snapshot will replace the entire contents of these folders.": {
        "it": "Il contenuto delle cartelle seguenti verrà sostituito per intero."
    },
    "Matching files and folders at the top level will be replaced. Other contents will be kept.": {
        "it": (
            "Gli elementi con lo stesso nome al primo livello verranno sostituiti. "
            "Gli altri resteranno al loro posto."
        )
    },
    "Install snapshot": {"it": "Installa snapshot"},
    "You are about to install the snapshot “{name}” on this computer.": {
        "it": "Stai per installare lo snapshot «{name}» su questo computer."
    },
    "Captured copies to delete": {"it": "Copie acquisite da eliminare"},
    "These are the original paths of the copies stored in the snapshot.": {
        "it": "Questi sono i percorsi originali delle copie salvate nello snapshot."
    },
    (
        "You are about to remove the snapshot “{name}” from the catalogue. "
        "Local folders will be kept."
    ): {"it": "Stai per rimuovere «{name}» dal catalogo. Le cartelle locali verranno conservate."},
    "Catalogue folder": {"it": "Cartella del catalogo"},
    "Stored snapshot to delete": {"it": "Snapshot archiviato da eliminare"},
    "Source catalogue": {"it": "Catalogo di origine"},
    "Destination archive": {"it": "Archivio di destinazione"},
    "You are about to export a ZIP for “{name}”.": {
        "it": "Stai per esportare «{name}» in un file ZIP."
    },
    "Destination folder": {"it": "Cartella di destinazione"},
    "Local folders": {"it": "Cartelle locali"},
    "Backup folder": {"it": "Cartella dei backup"},
    "You are about to remove the local folders for “{name}”.": {
        "it": "Stai per rimuovere le cartelle locali di «{name}»."
    },
    "The folders will be backed up here before deletion.": {
        "it": "Le cartelle verranno salvate qui prima di essere eliminate."
    },
    "Local folders to delete": {"it": "Cartelle locali da eliminare"},
    "You are about to update “{name}” using the current local files.": {
        "it": "Stai per aggiornare «{name}» con i file locali correnti."
    },
    "Some stored copies will lose all their files.": {
        "it": "Da alcune copie archiviate verranno rimossi tutti i file."
    },
    "Pre-update backup: local folders": {"it": "Backup pre-aggiornamento: cartelle locali"},
    "Existing local folders will be backed up here before updating the snapshot.": {
        "it": "Le cartelle locali esistenti verranno salvate qui prima di aggiornare lo snapshot."
    },
    "Existing local folders will not be backed up before updating the snapshot.": {
        "it": "Le cartelle locali esistenti non verranno salvate prima di aggiornare lo snapshot."
    },
    "Local sources that will empty stored copies": {
        "it": "Cartelle locali che svuoteranno le copie archiviate"
    },
    "Created on {date}.": {"it": "Creato il {date}."},
    "You are about to restore the snapshot “{name}” in the catalogue.": {
        "it": "Stai per ripristinare lo snapshot «{name}» nel catalogo."
    },
    "Stored version": {"it": "Versione archiviata"},
    "You are about to recover the local folders for “{name}” in another folder.": {
        "it": "Stai per recuperare le cartelle locali di «{name}» in un’altra cartella."
    },
    "You are about to restore the local folders for “{name}”.": {
        "it": "Stai per ripristinare le cartelle locali di «{name}»."
    },
    "Destinations to replace": {"it": "Destinazioni da sostituire"},
    "Destinations to create": {"it": "Destinazioni da creare"},
    "Archive to delete": {"it": "Archivio da eliminare"},
    "Archives to delete": {"it": "Archivi da eliminare"},
    "Recover in another folder": {"it": "Recupera in un’altra cartella"},
    "Recover": {"it": "Recupera"},
    "Reading backup preview…": {"it": "Lettura dell’anteprima del backup…"},
    "This archive will be permanently deleted.": {
        "it": "Questo archivio verrà eliminato definitivamente."
    },
    "Import one snapshot. Its ID must be new to the catalogue.": {
        "it": "Importa uno snapshot. Il suo ID deve essere nuovo nel catalogo."
    },
    "Import snapshots from this archive. Existing snapshot IDs will be skipped.": {
        "it": "Importa gli snapshot dall’archivio. Gli ID già presenti verranno saltati."
    },
    "Create a new snapshot from the captured copy of {name}.": {
        "it": "Crea un nuovo snapshot dalla copia archiviata di {name}."
    },
    "Write a ZIP containing the snapshots stored in the catalogue.": {
        "it": "Crea uno ZIP con gli snapshot salvati nel catalogo."
    },
    "Back up the current contents of the local folders for {name}.": {
        "it": "Crea un backup dei contenuti correnti delle cartelle locali di {name}."
    },
    "Back up the stored copy of {name}.": {
        "it": "Crea un backup della copia archiviata di {name}."
    },
    "Use this folder as the catalogue for future operations.": {
        "it": "Usa questa cartella come catalogo per le prossime operazioni."
    },
    "Save future backups here. Existing archives stay in place.": {
        "it": "Salva qui i prossimi backup. Gli archivi esistenti restano nella cartella attuale."
    },
    "Use this folder": {"it": "Usa questa cartella"},
    "Create": {"it": "Crea"},
    "Catalogue partially loaded": {"it": "Catalogo caricato parzialmente"},
    "One or more snapshots could not be loaded.": {
        "it": "Uno o più snapshot non sono stati caricati."
    },
    "Snapshots that could not be loaded": {"it": "Snapshot non caricati"},
    "Reason": {"it": "Motivo"},
    "View details": {"it": "Visualizza dettagli"},
    "Update / Compare": {"it": "Aggiorna / Confronta"},
    "Verify integrity": {"it": "Verifica integrità"},
    "Verifying snapshot integrity…": {"it": "Verifica dell’integrità dello snapshot…"},
    "Integrity verification failed": {"it": "Verifica dell’integrità non riuscita"},
    "Snapshot integrity verified": {"it": "Integrità dello snapshot verificata"},
    "The integrity of snapshot “{name}” was verified.": {
        "it": "L’integrità dello snapshot “{name}” è stata verificata."
    },
    "Snapshot “{name}” failed integrity verification.": {
        "it": "La verifica dell’integrità dello snapshot “{name}” non è riuscita."
    },
    "The changes below show how the local files differ from the stored snapshot.": {
        "it": "Le modifiche riportate qui sotto mostrano le differenze tra i file locali "
        "e quelli dello snapshot."
    },
    "{path} (local path)": {"it": "{path} (percorso locale)"},
    "{path} (snapshot path)": {"it": "{path} (percorso dello snapshot)"},
    "Comparing captured and local files…": {"it": "Confronto tra file archiviati e locali…"},
    "Comparison error": {"it": "Errore di confronto"},
    "Some folders could not be compared.": {"it": "Impossibile confrontare alcune cartelle."},
    "Added files": {"it": "File aggiunti"},
    "Modified files": {"it": "File modificati"},
    "Removed files": {"it": "File eliminati"},
    "Local folder": {"it": "Cartella locale"},
    "Relative file path": {"it": "Percorso relativo"},
    "Size (bytes)": {"it": "Dimensione (byte)"},
    "File differences": {"it": "Differenze del file"},
    "Text preview unavailable for this file.": {"it": "Anteprima testuale non disponibile."},
    "View file differences": {"it": "Visualizza modifiche"},
    "Loading file differences…": {"it": "Caricamento delle modifiche…"},
    "Snapshot version": {"it": "Versione dello snapshot"},
    "Local version": {"it": "Versione locale"},
    "Viewing differences in binary files is not supported.": {
        "it": "La visualizzazione delle differenze nei file binari non è supportata."
    },
    "The file is too large for a text preview.": {"it": "Il file è troppo grande per l’anteprima."},
    "The decoded text is the same. Only encoding or line endings differ.": {
        "it": "Il testo decodificato è identico. Cambiano solo la codifica o i fine riga."
    },
    "The two file versions now have identical contents.": {
        "it": "Ora le due versioni del file hanno lo stesso contenuto."
    },
    "Catalogue options": {"it": "Opzioni catalogo"},
    "Import snapshot": {"it": "Importa snapshot"},
    "Import catalogue": {"it": "Importa catalogo"},
    "Export catalogue": {"it": "Esporta catalogo"},
    "Exporting catalogue…": {"it": "Esportazione del catalogo…"},
    "Export complete": {"it": "Esportazione completata"},
    "There are no snapshots to export.": {"it": "Non ci sono snapshot da esportare."},
    "Catalogue exported to {path}.": {"it": "Catalogo esportato in {path}."},
    "Configure": {"it": "Configura"},
    "Edit custom field": {"it": "Modifica campo personalizzato"},
    "Add custom field": {"it": "Aggiungi campo personalizzato"},
    "Free text": {"it": "Testo libero"},
    "Predefined values": {"it": "Valori predefiniti"},
    "New allowed value": {"it": "Nuovo valore consentito"},
    "Remove": {"it": "Rimuovi"},
    "Allowed values": {"it": "Valori consentiti"},
    "Key": {"it": "Chiave"},
    "Value type": {"it": "Tipo di valore"},
    "Apply": {"it": "Applica"},
    "Save": {"it": "Salva"},
    "Allowed values must be non-empty and unique.": {
        "it": "I valori consentiti devono essere non vuoti e univoci."
    },
    "The field key must be non-empty and unique.": {
        "it": "La chiave deve essere non vuota e univoca."
    },
    "Add the pending value before applying the field.": {
        "it": "Aggiungi il valore inserito prima di applicare il campo."
    },
    "Add at least one allowed value.": {"it": "Aggiungi almeno un valore consentito."},
    "Unable to save custom fields. {error}": {
        "it": "Impossibile salvare i campi personalizzati. {error}"
    },
    "Custom data save service is unavailable.": {
        "it": "Il servizio di salvataggio dei dati personalizzati non è disponibile."
    },
    "No value": {"it": "Nessun valore"},
    "Historical value: {value}": {"it": "Valore storico: {value}"},
    "Home": {"it": "Home"},
    "Columns": {"it": "Colonne"},
    "Backup": {"it": "Backup"},
    "Filter by snapshot": {"it": "Filtra per snapshot"},
    "Filter by type": {"it": "Filtra per tipologia"},
    "All types": {"it": "Tutte le tipologie"},
    "Showing {count} of {total} backups": {"it": "Visualizzati {count} di {total} backup"},
    "Filter": {"it": "Filtra"},
    "All snapshots": {"it": "Tutti gli snapshot"},
    "Create backup": {"it": "Crea backup"},
    "Backup created": {"it": "Backup creato"},
    "The backup has been created successfully.": {"it": "Il backup è stato creato correttamente."},
    "Backup error": {"it": "Errore backup"},
    "The backup folder is not configured.": {"it": "La cartella dei backup non è configurata."},
    "View columns": {"it": "Visualizza"},
    "Custom data: {name}": {"it": "Dato personalizzato: {name}"},
    "Last Modified": {"it": "Ultima modifica"},
    "Last Installation": {"it": "Ultima installazione"},
    "Last Backup": {"it": "Ultimo backup"},
    "Local folder availability": {"it": "Disponibilità cartelle locali"},
    "No folders are associated with this snapshot": {
        "it": "Nessuna cartella associata a questo snapshot"
    },
    "{available} of {total} associated folders are locally available": {
        "it": "{available} di {total} cartelle associate sono disponibili in locale"
    },
    "Snapshot Count": {"it": "Numero Snapshot"},
    "Total Size": {"it": "Dimensione Totale"},
    "Total Files": {"it": "File Totali"},
    "Total Folders": {"it": "Cartelle Totali"},
    "Heaviest File": {"it": "File più Pesante"},
    "Folder Associations": {"it": "Cartelle associate"},
    "Counts the folders configured as sources across all snapshots.": {
        "it": "Conta le cartelle configurate come sorgenti in tutti gli snapshot."
    },
    "Latest Recorded Installation": {"it": "Ultima installazione registrata"},
    "Shows the latest installation date recorded on a snapshot in this catalogue.": {
        "it": "Mostra la data di installazione più recente registrata nel catalogo."
    },
    "No installation recorded": {"it": "Nessuna installazione registrata"},
    "Snapshot {snapshot} · Association {folder}\n{path}": {
        "it": "Snapshot {snapshot} · Associazione {folder}\n{path}"
    },
    "No file found": {"it": "Nessun file trovato"},
    "Unavailable": {"it": "Non disponibile"},
    "The backup folder changed. Select a backup from the current folder.": {
        "it": "La cartella dei backup è cambiata. Seleziona un backup dalla cartella corrente."
    },
    "Catalogue": {"it": "Catalogo"},
    "Import": {"it": "Importa"},
    "Import ZIP": {"it": "Importa ZIP"},
    "Single snapshot": {"it": "Singolo snapshot"},
    "Whole catalogue": {"it": "Intero catalogo"},
    "Choose the archive type": {"it": "Scegli il tipo di archivio"},
    "Select a ZIP archive": {"it": "Seleziona un archivio ZIP"},
    "ZIP archives (*.zip)": {"it": "Archivi ZIP (*.zip)"},
    "Importing archive": {"it": "Importazione dell’archivio"},
    "Import complete": {"it": "Importazione completata"},
    "Imported snapshots are available in the catalogue.": {
        "it": "Gli snapshot importati sono disponibili nel catalogo."
    },
    "Import incomplete": {"it": "Importazione incompleta"},
    "Archive processed": {"it": "Archivio elaborato"},
    "Imported: {imported}. Already present: {skipped}. Failed: {failed}.": {
        "it": "Importati {imported}, già presenti {skipped}, non riusciti {failed}."
    },
    "First failure in {entry}: {error}": {"it": "Primo errore in {entry}: {error}"},
    "See the log for the other failures.": {"it": "Consulta il log per gli altri errori."},
    "Imported {count} new snapshots. See the log for skipped entries and errors.": {
        "it": "Importati {count} nuovi snapshot. Consulta il log per le voci saltate e gli errori."
    },
    "catalogue.snapshots.imported": {"en": "archive imported", "it": "archivio importato"},
    "Edit": {"it": "Modifica"},
    "Sort": {"it": "Ordina"},
    "Ascending": {"it": "Ascendente"},
    "Descending": {"it": "Discendente"},
    "Search content": {"it": "Cerca contenuto"},
    "Search": {"it": "Cerca"},
    "Action History": {"it": "Cronologia azioni"},
    "Help": {"it": "Aiuto"},
    "Timestamp": {"it": "Data/Ora"},
    "Screen": {"it": "Schermata"},
    "Action": {"it": "Azione"},
    "Details": {"it": "Dettagli"},
    "No actions recorded yet.": {"it": "Nessuna azione registrata."},
    "History unavailable": {"it": "Cronologia non disponibile"},
    "Clear history": {"it": "Svuota cronologia"},
    "Clear action history": {"it": "Svuota cronologia azioni"},
    "Delete all actions recorded in the application history.": {
        "it": "Elimina tutte le azioni registrate nella cronologia dell'applicazione."
    },
    "Permanently delete all recorded actions from the application history.": {
        "it": (
            "Elimina definitivamente tutte le azioni registrate nella cronologia dell'applicazione."
        )
    },
    "This will permanently delete all actions recorded in the action history.": {
        "it": (
            "Questa operazione eliminerà definitivamente tutte le azioni registrate "
            "nella cronologia."
        )
    },
    "Actions to delete": {"it": "Azioni da eliminare"},
    "All recorded actions": {"it": "Tutte le azioni registrate"},
    "The action history could not be cleared.": {
        "it": "Impossibile svuotare la cronologia azioni."
    },
    "History cleared": {"it": "Cronologia svuotata"},
    "All actions recorded in the application history have been deleted.": {
        "it": "Tutte le azioni registrate nella cronologia sono state eliminate."
    },
    (
        "The history database could not be initialized. Existing history may be unavailable "
        "and new actions may not be recorded."
    ): {
        "it": (
            "Impossibile inizializzare il database della cronologia. Lo storico esistente "
            "potrebbe non essere disponibile e i nuovi eventi potrebbero non essere registrati."
        )
    },
    "Action history is unavailable. New actions may not be recorded.": {
        "it": "Cronologia non disponibile. I nuovi eventi potrebbero non essere registrati."
    },
    (
        "The Action History screen keeps a chronological record of important operations in "
        "Snappy.\n\n"
        "It includes snapshot creation, edits, installation, deletion and export, along "
        "with backup creation, restore, deletion and cleanup.\n\n"
        "It also records catalogue imports, integrity checks, saved search management, "
        "script runs and MCP access changes.\n\n"
        "Understanding the Log:\n"
        "• Timestamp: The exact date and time the action occurred.\n"
        "• Screen: Identifies which module of Snappy triggered the event (e.g., Catalogue, "
        "Backups or Settings).\n"
        "• Action: Describes what happened, such as a snapshot installation or backup restore.\n"
        "• Details: Context-specific information, such as the snapshot name or backup file.\n\n"
        "This screen is invaluable for retracing your steps. If you return to a project "
        "after a long break and wonder, 'Which snapshot did I install last?', the Action "
        "History provides the definitive answer."
    ): {
        "it": (
            "La Cronologia azioni registra in ordine cronologico le operazioni importanti "
            "eseguite in Snappy.\n\n"
            "Include la creazione, la modifica, l'installazione, l'eliminazione e "
            "l'esportazione degli snapshot, oltre alla creazione, al ripristino, "
            "all'eliminazione e alla pulizia dei backup.\n\n"
            "Registra anche le importazioni del catalogo, i controlli d'integrità, la gestione "
            "delle ricerche salvate, le esecuzioni degli script e le modifiche agli accessi "
            "MCP.\n\n"
            "Informazioni sulle voci:\n"
            "• Data/Ora: Il momento esatto in cui è avvenuta l'operazione.\n"
            "• Schermata: Il modulo di Snappy che ha avviato l'operazione (ad es. "
            "Catalogo, Backup o Impostazioni).\n"
            "• Azione: Descrive l'operazione, ad esempio l'installazione di uno snapshot o "
            "il ripristino di un backup.\n"
            "• Dettagli: Informazioni contestuali, come il nome dello snapshot o il file "
            "di backup.\n\n"
            "La cronologia aiuta a ricostruire le operazioni eseguite. Se vuoi sapere "
            "quale snapshot hai installato per ultimo, puoi consultare le voci più recenti."
        )
    },
    "Dashboard": {"it": "Dashboard"},
    "Settings": {"it": "Impostazioni"},
    "History": {"it": "Cronologia"},
    "Name": {"it": "Nome"},
    "General": {"it": "Generale"},
    "Interface": {"it": "Interfaccia"},
    "Logs": {"it": "Log"},
    "Permissions": {"it": "Permessi"},
    "Compatibility": {"it": "Compatibilità"},
    "Shell settings": {"it": "Shell"},
    "Advanced": {"it": "Avanzate"},
    "Automatic backups": {"it": "Backup automatici"},
    "Enable pre-update backup": {"it": "Abilita il backup pre-aggiornamento"},
    "Back up the stored snapshot and existing local folders before updating with local files": {
        "it": (
            "Salva lo snapshot archiviato e le cartelle locali esistenti prima dell’aggiornamento "
            "con i file locali"
        )
    },
    (
        "Create one backup of the current snapshot and one of its existing local folders "
        "before updating it"
    ): {
        "it": (
            "Crea un backup dello snapshot corrente e uno delle cartelle locali esistenti prima "
            "di aggiornarlo"
        )
    },
    "Danger zone": {"it": "Zona di pericolo"},
    "Clear search history": {"it": "Cancella la cronologia delle ricerche"},
    "This permanently deletes all saved searches and their local result files.": {
        "it": (
            "Elimina definitivamente tutte le ricerche salvate e i relativi file dei risultati "
            "locali."
        )
    },
    "Permanently delete all saved searches and their result files.": {
        "it": "Elimina definitivamente tutte le ricerche salvate e i relativi file dei risultati."
    },
    "Search in progress": {"it": "Ricerca in corso"},
    "Stop the current search before clearing search history.": {
        "it": "Interrompi la ricerca corrente prima di cancellare la cronologia."
    },
    "Search history deletion error": {"it": "Errore durante la cancellazione della cronologia"},
    "Could not clear search history: {error}": {
        "it": "Impossibile cancellare la cronologia delle ricerche: {error}"
    },
    "Search history cleared": {"it": "Cronologia delle ricerche cancellata"},
    "All saved searches and result files have been deleted.": {
        "it": "Tutte le ricerche salvate e i relativi file dei risultati sono stati eliminati."
    },
    "Snapshot tags": {"it": "Tag degli snapshot"},
    "Add one or more tags to assign to snapshots": {
        "it": "Aggiungi uno o più tag da assegnare agli snapshot"
    },
    "Manage the tags available for your snapshots": {
        "it": "Gestisci i tag disponibili per i tuoi snapshot"
    },
    "No triggers configured": {"it": "Nessun trigger configurato"},
    "No actions configured": {"it": "Nessuna azione configurata"},
    "On action failure": {"it": "In caso di errore"},
    "Continue with the remaining actions": {"it": "Continua con le azioni successive"},
    "Author": {"it": "Autore"},
    "Creation date": {"it": "Data creazione"},
    "Modification date": {"it": "Data modifica"},
    "Snapshot path": {"it": "Percorso snapshot"},
    "Custom data": {"it": "Dati personalizzati"},
    "Copied": {"it": "Copiato"},
    "{item} copied to clipboard": {"it": "Copiato negli appunti: {item}"},
    "Size": {"it": "Dimensione"},
    "Total configurations: {count} ({size})": {"it": "Totale configurazioni: {count} ({size})"},
    "Export": {"it": "Esporta"},
    "Snapshot (.zip)": {"it": "Snapshot (.zip)"},
    "Associated folders (.zip)": {"it": "Cartelle associate (.zip)"},
    "Delete": {"it": "Cancella"},
    "Installed folders": {"it": "Cartelle installate"},
    "Entire snapshot": {"it": "Snapshot intero"},
    "Open": {"it": "Apri"},
    "Snapshot folder": {"it": "Cartella snapshot"},
    "Associated local folder: {name}": {"it": "Cartella locale associata: {name}"},
    "Install": {"it": "Installa"},
    "Update with local": {"it": "Aggiorna con locali"},
    "Duplicate": {"it": "Duplica"},
    "Description": {"it": "Descrizione"},
    "Date/Time": {"it": "Data/Ora"},
    "Tags": {"it": "Tag"},
    "Import a configuration": {"it": "Importa una configurazione"},
    "Edit a configuration": {"it": "Modifica una configurazione"},
    "CREATE CONFIGURATION": {"it": "CREA CONFIGURAZIONE"},
    "CREATE SNAPSHOT": {"it": "CREA SNAPSHOT"},
    "SAVE CHANGES": {"it": "SALVA MODIFICHE"},
    "CLOSE": {"it": "CHIUDI"},
    "Error": {"it": "Errore"},
    "An error occurred while creating the data.": {
        "it": "Si è verificato un errore durante la creazione dei dati."
    },
    "The 'Name' field cannot be empty.": {"it": "Il campo 'Nome' non può essere vuoto."},
    "The selected folders cannot be used for installation. {error}": {
        "it": "Le cartelle selezionate non possono essere usate per l’installazione. {error}"
    },
    "At least one folder must be associated with the configuration.": {
        "it": "Deve essere associata almeno una cartella alla configurazione."
    },
    "ID:": {"it": "ID:"},
    "Name:": {"it": "Nome:"},
    "Description:": {"it": "Descrizione:"},
    "Tags:": {"it": "Tag:"},
    "Add tag...": {"it": "Aggiungi tag..."},
    "No tags": {"it": "Nessun tag"},
    "No tags found. Please create them in the Settings.": {
        "it": "Nessun tag configurato. Creane uno nelle Impostazioni."
    },
    "The name contains invalid characters for a folder.": {
        "it": "Il nome contiene caratteri non validi per una cartella."
    },
    "Add folder": {"it": "Aggiungi cartella"},
    "Remove selected folder": {"it": "Rimuovi cartella selezionata"},
    "Add starred folder": {"it": "Aggiungi cartella preferita"},
    "Select a folder to add to the list": {"it": "Seleziona una cartella da aggiungere alla lista"},
    "Warning": {"it": "Attenzione"},
    "The selected folder is already in the list.": {
        "it": "La cartella selezionata è già presente nella lista."
    },
    "The selected folder does not exist on the system.": {
        "it": "La cartella selezionata non esiste nel sistema."
    },
    "The selected folder is not a valid folder.": {
        "it": "La cartella selezionata non è una cartella valida."
    },
    "Folders": {"it": "Cartelle"},
    "An error occurred while collecting the data.": {
        "it": "Si è verificato un errore durante la raccolta dei dati."
    },
    "Configuration created": {"it": "Configurazione creata"},
    "Configuration modified": {"it": "Configurazione modificata"},
    "The configuration has been created successfully.": {
        "it": "La configurazione è stata creata con successo."
    },
    "The snapshot has been created successfully.": {
        "it": "Lo snapshot è stato creato correttamente."
    },
    "The configuration has been modified successfully.": {
        "it": "La configurazione è stata modificata con successo."
    },
    "An error occurred: {error}": {"it": "Si è verificato un errore: {error}"},
    "The installation mode changed. Review the confirmation and try again.": {
        "it": "La modalità di installazione è cambiata. Rivedi la conferma e riprova."
    },
    "Install configuration": {"it": "Installa configurazione"},
    "Check the installation destinations and try again.\n\n{error}": {
        "it": "Controlla le destinazioni dell’installazione e riprova.\n\n{error}"
    },
    "Installation error": {"it": "Errore di installazione"},
    "An error occurred during installation: {error}": {
        "it": "Si è verificato un errore durante l'installazione: {error}"
    },
    "Edit error": {"it": "Errore di modifica"},
    "An error occurred during editing: {error}": {
        "it": "Si è verificato un errore durante la modifica: {error}"
    },
    "Delete configuration": {"it": "Elimina configurazione"},
    (
        "Are you sure you want to delete the selected snapshot?\n\nAll associated files will be "
        "deleted in "
    ): {
        "it": (
            "Sei sicuro di voler eliminare lo snapshot selezionato?\n\nVerranno eliminati "
            "tutti i file associati in "
        )
    },
    "Deletion error": {"it": "Errore di eliminazione"},
    "With captured snapshot folders": {"it": "Con cartelle snapshot associate"},
    "With current local folders": {"it": "Con cartelle attuali locali"},
    "With current local folders (manual)": {"it": "Con cartelle attuali locali (manuale)"},
    "Create “{name}” from the selected local folders.": {
        "it": "Crea «{name}» dalle cartelle locali selezionate."
    },
    "{name} Copy": {"it": "Copia di {name}"},
    "Duplicate configuration": {"it": "Duplica configurazione"},
    "Are you sure you want to duplicate the selected configuration?": {
        "it": "Sei sicuro di voler duplicare la configurazione selezionata?"
    },
    "Duplication error": {"it": "Errore di duplicazione"},
    "An error occurred during duplication: {error}": {
        "it": "Si è verificato un errore durante la duplicazione: {error}"
    },
    "Export snapshot": {"it": "Esporta snapshot"},
    "Are you sure you want to export the selected snapshot?": {
        "it": "Sei sicuro di voler esportare lo snapshot selezionato?"
    },
    "Select the save folder for the snapshot": {
        "it": "Seleziona la cartella di salvataggio dello snapshot"
    },
    "Export error": {"it": "Errore di esportazione"},
    "An error occurred during export: {error}": {
        "it": "Si è verificato un errore durante l'esportazione: {error}"
    },
    "Export associated folders": {"it": "Esporta cartelle associate"},
    "Are you sure you want to export the folders associated with the selected snapshot?": {
        "it": "Sei sicuro di voler esportare le cartelle associate allo snapshot selezionato?"
    },
    "Select the save folder for the associated folders": {
        "it": "Seleziona la cartella di salvataggio delle cartelle associate"
    },
    "Delete installed folders": {"it": "Elimina cartelle installate"},
    "Console": {"it": "Console"},
    "Text preview": {"it": "Anteprima testuale"},
    "Additional details": {"it": "Dettagli aggiuntivi"},
    "Export logs": {"it": "Esporta log"},
    "All streams": {"it": "Tutti i flussi"},
    "Wrap output lines": {"it": "Vai a capo automaticamente"},
    "{count} lines": {"it": "Righe: {count}"},
    "{ms} ms": {"it": "{ms} ms"},
    "Process exited with code {code}": {"it": "Processo terminato con codice {code}"},
    "{done} of {total} completed": {"it": "{done} di {total} completati"},
    "Succeeded": {"it": "Riuscito"},
    "Failed": {"it": "Fallito"},
    "Time zone": {"it": "Fuso orario"},
    "Logs exported.": {"it": "Log esportati."},
    "Console stream": {"it": "Flusso della console"},
    "Running": {"it": "In esecuzione"},
    "Cancelled": {"it": "Annullato"},
    "Process finished successfully": {"it": "Processo terminato correttamente"},
    "Process finished with an error": {"it": "Processo terminato con un errore"},
    "Process is still active": {"it": "Processo ancora attivo"},
    "Maximum execution time exceeded": {"it": "Tempo massimo di esecuzione superato"},
    "Execution interrupted": {"it": "Esecuzione interrotta"},
    "Waiting to run": {"it": "In attesa di esecuzione"},
    "Close Snappy and stop the script?": {
        "it": "Vuoi chiudere Snappy e interrompere lo script in esecuzione?"
    },
    "Close and stop script": {"it": "Chiudi e interrompi lo script"},
    "Cancel and wait": {"it": "Annulla e attendi"},
    "Monitor": {"it": "Monitora"},
    "Stop script": {"it": "Ferma script"},
    "Stopping script…": {"it": "Interruzione dello script…"},
    "Script cancelled.": {"it": "Script annullato."},
    "The command process tree could not be stopped.": {
        "it": "Impossibile interrompere il comando e i suoi processi figli."
    },
    "Import script": {"it": "Importa script"},
    "Export script": {"it": "Esporta script"},
    "Script options": {"it": "Opzioni script"},
    "View latest execution": {"it": "Vedi l’ultima esecuzione"},
    "This script has no recorded executions.": {
        "it": "Nessuna esecuzione registrata per questo script."
    },
    "Filter by script": {"it": "Filtra per script"},
    "All scripts": {"it": "Tutti gli script"},
    "Checking script compatibility…": {"it": "Verifica della compatibilità dello script…"},
    "The file includes any command and variable values used by this script.": {
        "it": "Il file include i comandi e i valori delle variabili usati dallo script."
    },
    "Import the script and its dependencies? The automatic trigger will be disabled.": {
        "it": "Importare lo script e le sue dipendenze? Il trigger automatico resterà disattivato."
    },
    "Import the script and its required commands and variables?": {
        "it": "Importare lo script con i comandi e le variabili necessari?"
    },
    "The script file is too large.": {"it": "Il file dello script è troppo grande."},
    "Unsupported Snappy script format.": {"it": "Formato dello script Snappy non supportato."},
    "The Snappy script is invalid or incomplete.": {
        "it": "Lo script Snappy è invalido o incompleto."
    },
    "Open this script's catalogue before importing it.": {
        "it": "Apri il catalogo dello script prima di importarlo."
    },
    "The script refers to a missing snapshot: {id}": {
        "it": "Lo script fa riferimento a uno snapshot mancante: {id}"
    },
    "Configure the required shell before importing: {path}": {
        "it": "Configura la shell necessaria prima di importare: {path}"
    },
    "A different command already uses the imported identifier: {name}": {
        "it": "L’identificatore importato è già usato da un altro comando: {name}"
    },
    "A different value already exists for variable {name}.": {
        "it": "Esiste già un valore diverso per la variabile {name}."
    },
    "Verify backup before deletion": {
        "it": "Verifica integrità del backup prima dell’eliminazione"
    },
    "Verify the backup and keep the original folders in hidden recovery folders nearby.": {
        "it": "Verifica il backup e conserva gli originali in cartelle nascoste adiacenti."
    },
    (
        "The local folders differ from the backup. Deletion was cancelled and the folders were "
        "restored. {error}"
    ): {
        "it": (
            "Le cartelle locali differiscono dal backup. L’eliminazione è stata annullata e le "
            "cartelle sono state ripristinate. {error}"
        )
    },
    "No associated folders exist on this computer.": {
        "it": "Nessuna cartella associata è presente su questo computer."
    },
    "The catalogue changed. Review the folder list and try again.": {
        "it": "Il catalogo è cambiato. Controlla l’elenco delle cartelle e riprova."
    },
    "The associated folders changed. Review the list and try again.": {
        "it": "Le cartelle associate sono cambiate. Controlla l’elenco e riprova."
    },
    "Update": {"it": "Aggiorna"},
    "Update anyway": {"it": "Aggiorna comunque"},
    "Update associated folders": {"it": "Aggiorna cartelle associate"},
    (
        "Are you sure you want to update the associated folders of the selected snapshot with "
        "the currently installed ones?"
    ): {
        "it": (
            "Sei sicuro di voler aggiornare le cartelle associate allo snapshot selezionato "
            "con quelle attualmente installate nel sistema?"
        )
    },
    "Update error": {"it": "Errore di aggiornamento"},
    "An error occurred during update: {error}": {
        "it": "Si è verificato un errore durante l'aggiornamento: {error}"
    },
    "Dashboard refresh failed. The displayed data may be outdated. Error: {error}": {
        "it": (
            "Aggiornamento della dashboard non riuscito. "
            "I dati visualizzati potrebbero essere obsoleti. Errore: {error}"
        )
    },
    "The folder no longer exists in {path}": {"it": "La cartella non esiste più in {path}"},
    "This snapshot is no longer in the catalogue.": {
        "it": "Lo snapshot non è più disponibile nel catalogo."
    },
    "Catalogue Search": {"it": "Ricerca nel Catalogo"},
    "Snapshot": {"it": "Snapshot"},
    "All Snapshots": {"it": "Tutti gli snapshot"},
    "View": {"it": "Visualizzazione"},
    "Snapshot Table": {"it": "Tabella degli snapshot"},
    "Results List": {"it": "Lista di risultati"},
    "Open parent folder": {"it": "Apri cartella genitore"},
    "Open file": {"it": "Apri file"},
    "Start": {"it": "Avvia"},
    "Stop": {"it": "Ferma"},
    "Target": {"it": "Target"},
    "Search type": {"it": "Tipo ricerca"},
    "Ignore case": {"it": "Ignora maiuscole/minuscole"},
    "Extensions": {"it": "Estensioni"},
    "Any extension": {"it": "Qualsiasi"},
    "Enter the text to search...": {"it": "Inserisci il testo da cercare..."},
    "Waiting...": {"it": "In attesa..."},
    "Remove from search": {"it": "Rimuovi dalla ricerca"},
    "File name": {"it": "Nome del file"},
    "File name or relative path": {"it": "Nome o percorso relativo"},
    "File content": {"it": "Contenuto del file"},
    "Search the content of a file": {"it": "Cerca il contenuto di un file"},
    "Search the content of a file using a regex": {
        "it": "Cerca il contenuto di un file usando una regex"
    },
    "Search the name of a file": {"it": "Cerca il nome di un file"},
    "Search the name of a file using a regex": {"it": "Cerca il nome di un file usando una regex"},
    "Search the file name or its relative path": {
        "it": "Cerca il nome del file o il percorso relativo"
    },
    "Search the file name or its relative path using a regex": {
        "it": "Cerca il nome del file o il percorso relativo usando una regex"
    },
    "dashboard.application.started": {"en": "application started", "it": "applicazione avviata"},
    "backup.created": {"en": "automatic backup created", "it": "backup automatico creato"},
    "backup.created.manually": {"en": "manual backup created", "it": "backup manuale creato"},
    "dashboard.f5.pressed": {"en": "F5 pressed", "it": "F5 premuto"},
    "dashboard.refresh.started": {
        "en": "dashboard refresh started",
        "it": "aggiornamento dashboard avviato",
    },
    "dashboard.refresh.completed": {
        "en": "dashboard refresh completed",
        "it": "aggiornamento dashboard completato",
    },
    "Update already in progress": {"it": "Aggiornamento già in corso"},
    "Wait for the current update to finish before starting another.": {
        "it": "Attendi il completamento dell’aggiornamento corrente prima di avviarne un altro."
    },
    "dashboard.data.loaded": {"en": "dashboard data loaded", "it": "dati dashboard caricati"},
    "dashboard.page.changed": {"en": "page changed", "it": "pagina cambiata"},
    "search.page.opened": {"en": "search screen opened", "it": "schermata cerca aperta"},
    "search.completed.with.errors": {
        "en": "search completed with errors",
        "it": "ricerca completata con errori",
    },
    "catalogue.config.dialog.opened": {
        "en": "configuration dialog opened",
        "it": "dialog configurazione aperto",
    },
    "catalogue.snapshot.created": {"en": "snapshot created", "it": "snapshot creato"},
    "catalogue.snapshot.updated": {"en": "snapshot modified", "it": "snapshot modificato"},
    "catalogue.snapshot.installed": {"en": "snapshot installed", "it": "snapshot installato"},
    "catalogue.snapshot.deleted": {"en": "snapshot deleted", "it": "snapshot eliminato"},
    "catalogue.snapshot.duplicated": {"en": "snapshot duplicated", "it": "snapshot duplicato"},
    "catalogue.snapshot.exported": {"en": "snapshot exported", "it": "snapshot esportato"},
    "catalogue.exported": {"en": "catalogue exported", "it": "catalogo esportato"},
    "catalogue.integrity.verified": {
        "en": "snapshot integrity verified",
        "it": "integrità snapshot verificata",
    },
    "catalogue.local.folder.mapping.saved": {
        "en": "local folder mapping saved",
        "it": "associazione cartelle locali salvata",
    },
    "catalogue.associated.folders.exported": {
        "en": "associated folders exported",
        "it": "cartelle associate esportate",
    },
    "catalogue.installed.folders.deleted": {
        "en": "installed folders deleted",
        "it": "cartelle installate eliminate",
    },
    "catalogue.associated.folders.updated": {
        "en": "associated folders updated",
        "it": "cartelle associate aggiornate",
    },
    "script.created": {"en": "script created", "it": "script creato"},
    "script.updated": {"en": "script modified", "it": "script modificato"},
    "script.deleted": {"en": "script deleted", "it": "script eliminato"},
    "script.enabled": {"en": "script enabled", "it": "script attivato"},
    "script.disabled": {"en": "script disabled", "it": "script disattivato"},
    "script.order.updated": {"en": "script order changed", "it": "ordine degli script modificato"},
    "script.variables.updated": {
        "en": "script variables updated",
        "it": "variabili degli script aggiornate",
    },
    "script.commands.updated": {
        "en": "script commands updated",
        "it": "comandi degli script aggiornati",
    },
    "script.execution.succeeded": {
        "en": "script execution completed",
        "it": "esecuzione dello script completata",
    },
    "script.execution.failed": {
        "en": "script execution failed",
        "it": "esecuzione dello script non riuscita",
    },
    "script.execution.cancelled": {
        "en": "script execution cancelled",
        "it": "esecuzione dello script annullata",
    },
    "script.stop.requested": {
        "en": "script stop requested",
        "it": "arresto dello script richiesto",
    },
    "script.imported": {"en": "script imported", "it": "script importato"},
    "script.exported": {"en": "script exported", "it": "script esportato"},
    "mcp.client.token.issued": {
        "en": "MCP client token issued",
        "it": "token client MCP creato",
    },
    "mcp.client.access.revoked": {
        "en": "MCP client access revoked",
        "it": "accesso client MCP revocato",
    },
    "mcp.request.history.cleared": {
        "en": "MCP request history cleared",
        "it": "cronologia richieste MCP cancellata",
    },
    "Manual execution": {"it": "esecuzione manuale"},
    "Automatic trigger: {trigger}": {"it": "attivazione automatica: {trigger}"},
    "Script: {name} · {context}": {"it": "Script: {name} · {context}"},
    "Exit code: {code}": {"it": "Codice di uscita: {code}"},
    "Script: {name} · Changed: {items}": {"it": "Script: {name} · Modificati: {items}"},
    "Added: {items}": {"it": "Aggiunte: {items}"},
    "Updated: {items}": {"it": "Modificate: {items}"},
    "Removed: {items}": {"it": "Rimosse: {items}"},
    "Order changed": {"it": "Ordine modificato"},
    "Script order changed": {"it": "Ordine degli script modificato"},
    "search.snapshot.removed": {
        "en": "snapshot removed from search",
        "it": "snapshot rimosso dalla ricerca",
    },
    "search.saved.run.deleted": {
        "en": "saved search deleted",
        "it": "ricerca salvata eliminata",
    },
    "search.history.cleared": {
        "en": "search history cleared",
        "it": "cronologia ricerche cancellata",
    },
    "search.started": {"en": "search started", "it": "ricerca avviata"},
    "search.stopped": {"en": "search stopped", "it": "ricerca fermata"},
    "search.completed": {"en": "search completed", "it": "ricerca completata"},
    "settings.restart.confirmed": {"en": "restart confirmed", "it": "riavvio confermato"},
    "settings.catalogue.path.changed": {
        "en": "catalogue path modified",
        "it": "percorso catalogo modificato",
    },
    "settings.backup.cleaned": {"en": "backup cleaned", "it": "backup pulito"},
    "settings.custom.fields.updated": {
        "en": "custom fields updated",
        "it": "campi personalizzati aggiornati",
    },
    "settings.action.history.cleared": {
        "en": "action history cleared",
        "it": "cronologia azioni cancellata",
    },
    "help.card.opened": {"en": "help card opened", "it": "card aiuto aperta"},
    "Close": {"it": "Chiudi"},
    (
        "This page gives you a complete guide to every screen and workflow in Snappy. Click a "
        "card to open advanced details."
    ): {
        "it": (
            "Questa pagina offre una guida completa a ogni schermata e flusso di lavoro di "
            "Snappy. Clicca una card per aprire i dettagli avanzati."
        )
    },
    "This page explains all key features of Snappy and the recommended workflow.": {
        "it": (
            "Questa pagina spiega tutte le funzionalità principali di Snappy e il flusso di "
            "lavoro consigliato."
        )
    },
    "Catalogue summary": {"it": "Riepilogo del catalogo"},
    "Size distribution": {"it": "Distribuzione delle dimensioni"},
    "Share of the largest file": {"it": "Quota del file più pesante"},
    "Other contents": {"it": "Altri contenuti"},
    "Snapshot timeline": {"it": "Cronologia degli snapshot"},
    "First snapshot": {"it": "Primo snapshot"},
    "First and latest snapshots are on the same day.": {
        "it": "Il primo e l’ultimo snapshot risalgono allo stesso giorno."
    },
    "1 day between first and latest snapshot.": {
        "it": "1 giorno tra il primo e l’ultimo snapshot."
    },
    "{days} days between first and latest snapshot.": {
        "it": "{days} giorni tra il primo e l’ultimo snapshot."
    },
    "No snapshots in the catalogue": {"it": "Nessuno snapshot nel catalogo"},
    "Average per snapshot": {"it": "Media per snapshot"},
    "Catalogue contents": {"it": "Contenuti del catalogo"},
    "Files": {"it": "File"},
    "Storage and contents": {"it": "Archiviazione e contenuti"},
    "Latest backup": {"it": "Ultimo backup"},
    "No backups available": {"it": "Nessun backup disponibile"},
    "Timeline and activity": {"it": "Cronologia e attività"},
    "Script activity": {"it": "Attività degli script"},
    "Enabled automations": {"it": "Automazioni attive"},
    "Open scripts": {"it": "Apri Script"},
    "Overview": {"it": "Panoramica"},
    "What Snappy is for": {"it": "A cosa serve Snappy"},
    (
        "Snappy manages snapshot-based configurations of folders/files. It helps you save, "
        "restore, duplicate and compare project states quickly."
    ): {
        "it": (
            "Snappy gestisce configurazioni basate su snapshot di cartelle/file. Ti aiuta a "
            "salvare, ripristinare, duplicare e confrontare rapidamente gli stati dei progetti."
        )
    },
    "Home screen": {"it": "Schermata Home"},
    "System and snapshot indicators": {"it": "Indicatori di sistema e snapshot"},
    (
        "Home shows a quick summary: number of snapshots, total size, number of files/folders "
        "and the heaviest file across saved data."
    ): {
        "it": (
            "Home mostra un riepilogo rapido: numero di snapshot, dimensione totale, numero di "
            "file/cartelle e file più pesante tra i dati salvati."
        )
    },
    "Catalogue screen": {"it": "Schermata Catalogo"},
    "Manage snapshot configurations": {"it": "Gestione configurazioni snapshot"},
    (
        "Use Catalogue to import, edit, install, duplicate, sort, export and delete snapshots. "
        "Context menus expose advanced actions per snapshot."
    ): {
        "it": (
            "Usa Catalogo per importare, modificare, installare, duplicare, ordinare, "
            "esportare ed eliminare snapshot. I menu contestuali espongono azioni avanzate per "
            "ogni snapshot."
        )
    },
    "Search screen": {"it": "Schermata Cerca"},
    "Search inside snapshots": {"it": "Ricerca dentro gli snapshot"},
    (
        "Use Search to scan snapshot content or file names. You can choose target, query type "
        "(text/regex), file extensions and inspect detailed results."
    ): {
        "it": (
            "Usa Cerca per analizzare il contenuto degli snapshot o i nomi file. Puoi "
            "scegliere target, tipo query (testo/regex), estensioni file e ispezionare "
            "risultati dettagliati."
        )
    },
    "Settings screen": {"it": "Schermata Impostazioni"},
    "Customize the application": {"it": "Personalizza l'applicazione"},
    (
        "Settings lets you configure catalogue path, tags, custom fields, favorites, backups, "
        "theme and language. Theme/language changes require restart."
    ): {
        "it": (
            "Impostazioni permette di configurare percorso catalogo, tag, campi "
            "personalizzati, preferiti, backup, tema e lingua. Le modifiche di tema/lingua "
            "richiedono il riavvio."
        )
    },
    "Backup and safety": {"it": "Backup e sicurezza"},
    "Protect local data": {"it": "Proteggi i dati locali"},
    (
        "Enable pre-install/edit/delete backups to preserve current local folders before "
        "applying changes. You can clean backup storage from Settings."
    ): {
        "it": (
            "Abilita backup pre-installazione/modifica/eliminazione per preservare le cartelle "
            "locali correnti prima di applicare modifiche. Puoi pulire lo storage backup da "
            "Impostazioni."
        )
    },
    "Refresh and shortcuts": {"it": "Aggiornamento e scorciatoie"},
    "Keep data updated": {"it": "Mantieni i dati aggiornati"},
    (
        "Press F5 to refresh the dashboard data from all screens. During refresh, the page "
        "shows progress until the new snapshot data is loaded."
    ): {
        "it": (
            "Premi F5 per aggiornare i dati dashboard da tutte le schermate. Durante "
            "l'aggiornamento, la pagina mostra il progresso fino al caricamento dei nuovi dati "
            "snapshot."
        )
    },
    "Recommended workflow": {"it": "Flusso di lavoro consigliato"},
    "Suggested daily usage": {"it": "Utilizzo giornaliero suggerito"},
    (
        "1) Configure catalogue/favorites in Settings. 2) Create or import snapshots in "
        "Catalogue. 3) Use Search for inspection. 4) Install/export when needed."
    ): {
        "it": (
            "1) Configura catalogo/preferiti in Impostazioni. 2) Crea o importa snapshot in "
            "Catalogo. 3) Usa Cerca per l'ispezione. 4) Installa/esporta quando necessario."
        )
    },
    "Overview details": {
        "it": (
            "Snappy è uno strumento per salvare e gestire stati di lavoro tramite snapshot. "
            "Ogni snapshot rappresenta una configurazione composta da metadati (nome, "
            "descrizione, tag, campi personalizzati) e associazioni verso cartelle "
            "locali.\n\nFunzioni principali:\n- centralizzare configurazioni in un catalogo\n- "
            "ripristinare rapidamente una configurazione sul sistema locale\n- duplicare e "
            "versionare configurazioni\n- esportare snapshot o cartelle associate\n- cercare "
            "contenuti nei dati salvati\n\nQuando usare Snappy:\n- preparare ambienti di "
            "progetto\n- mantenere setup ripetibili\n- ridurre errori manuali durante passaggi "
            "tra versioni o clienti"
        )
    },
    "Home details": {
        "it": (
            "La schermata Home mostra una panoramica rapida dello stato del catalogo:\n- numero "
            "totale snapshot\n- dimensione complessiva dei dati\n- numero totale file e "
            "cartelle\n- file più pesante\n\nUtilità operativa:\n- verifica immediata della "
            "crescita dati\n- controllo della dimensione del catalogo\n- identificazione di file "
            "anomali o troppo grandi\n\nAggiornamento:\n- premendo F5 la Home entra in stato di "
            "aggiornamento\n- a fine refresh vengono ricalcolate tutte le statistiche"
        )
    },
    "Catalogue details": {
        "it": (
            "Catalogo è la schermata principale di gestione snapshot.\n\nAzioni disponibili:\n- "
            "Import: crea una nuova configurazione snapshot\n- Edit: modifica snapshot "
            "esistente\n- Sort: ordina per nome, autore, date, dimensione\n- Search content: "
            "apre la schermata Cerca\n\nMenu contestuale per snapshot:\n- Install\n- "
            "Edit\n- Search content sul singolo snapshot\n- Update with local\n- Duplicate\n- "
            "Export (snapshot zip / cartelle associate zip)\n- Delete (intero snapshot o sole "
            "cartelle installate)\n- Open (cartella snapshot e cartelle locali associate)\n\n"
            "Footer:\n- "
            "totale configurazioni\n- dimensione aggregata"
        )
    },
    "Search details": {
        "it": (
            "Cerca permette di eseguire ricerche trasversali nei dati "
            "snapshot.\n\nConfigurazione ricerca:\n- Target: nome file o contenuto file\n- Type: "
            "testo semplice o regex\n- Extensions: filtro su estensioni supportate\n\nDurante la "
            "ricerca:\n- stato operazione e progress bar\n- percentuale e ETA\n- avanzamento per "
            "singolo snapshot\n\nRisultati:\n- tabella riepilogativa per snapshot\n- albero "
            "dettagliato dei file trovati\n- doppio click su file per aprirlo\n- rimozione "
            "snapshot dalla sessione di ricerca"
        )
    },
    "Settings details": {
        "it": (
            "Impostazioni consente la personalizzazione completa dell'app.\n\nArea Snapshots:\n- "
            "percorso catalogo\n- gestione tag configurazione\n- campi personalizzati\n- backup "
            "pre-install / pre-edit / pre-delete\n- pulizia cartelle allegate prima "
            "installazione\n\nArea Preferiti:\n- cartelle preferite\n- file preferiti\n\nArea "
            "Applicazione:\n- cartella di lavoro\n- pulizia backup\n- tema\n- lingua\n\nArea "
            "Informazioni:\n- versione applicazione\n\nNota:\n- modifiche a tema e lingua "
            "richiedono riavvio"
        )
    },
    "Backup details": {
        "it": (
            "La strategia backup protegge i dati locali prima di operazioni "
            "distruttive.\n\nBackup supportati:\n- pre-installazione\n- pre-modifica\n- "
            "pre-eliminazione\n\nVantaggi:\n- rollback rapido in caso di errori\n- riduzione "
            "rischio perdita dati\n- maggiore confidenza nelle operazioni di massa\n\nGestione "
            "spazio:\n- da Impostazioni puoi pulire la cartella backup\n- monitorare "
            "periodicamente dimensione totale consigliato"
        )
    },
    "Refresh details": {
        "it": (
            "Il refresh globale sincronizza l'intera dashboard.\n\nComportamento:\n- scorciatoia "
            "F5 da qualsiasi schermata\n- tutte le pagine principali entrano in stato di "
            "aggiornamento\n- aggiornamento modello dati e ricalcolo viste\n\nCosa viene "
            "aggiornato:\n- elenco snapshot e metadati\n- statistiche Home\n- dati sorgente per "
            "la schermata Cerca\n\nBuone pratiche:\n- eseguire refresh dopo "
            "import/install/export/delete\n- usare refresh prima di analisi o confronti"
        )
    },
    "Workflow details": {
        "it": (
            "Flusso consigliato per uso quotidiano:\n\n1) Setup iniziale\n- definisci percorso "
            "catalogo\n- configura backup e preferiti\n- imposta lingua/tema\n\n2) Gestione "
            "configurazioni\n- crea/importa snapshot\n- aggiungi tag e metadati utili\n- "
            "organizza con ordinamenti\n\n3) Verifica e ricerca\n- usa Cerca per controlli su "
            "nomi/contenuti\n- filtra per estensioni e target\n\n4) Applicazione operativa\n- "
            "installa snapshot quando necessario\n- aggiorna snapshot con stato locale se "
            "richiesto\n- esporta per condivisione o archivio\n\n5) Manutenzione\n- refresh "
            "periodico con F5\n- pulizia backup quando opportuno"
        )
    },
    "Missing text": {"it": "Testo mancante"},
    "Please enter a text before starting the search.": {
        "it": "Per favore, inserisci un testo prima di avviare la ricerca."
    },
    "Search completed with errors": {"it": "Ricerca completata con errori"},
    "The search finished, but some snapshots could not be analyzed:": {
        "it": "La ricerca è terminata, ma non è stato possibile analizzare alcuni snapshot:"
    },
    "Cause: {error}": {"it": "Causa: {error}"},
    "No error details available.": {"it": "Nessun dettaglio dell’errore disponibile."},
    "Unknown snapshot": {"it": "Snapshot sconosciuto"},
    "Snapshot name": {"it": "Nome snapshot"},
    "Date and time": {"it": "Data e ora"},
    "Search text": {"it": "Testo cercato"},
    "Matches": {"it": "Corrispondenze"},
    "Duration": {"it": "Durata"},
    "In progress": {"it": "In corso"},
    "Completed": {"it": "Completata"},
    "Search results": {"it": "Risultati della ricerca"},
    "Set search parameters": {"it": "Imposta parametri"},
    "Search parameters error": {"it": "Errore nei parametri di ricerca"},
    "Could not restore search parameters: {error}": {
        "it": "Impossibile ripristinare i parametri della ricerca: {error}"
    },
    "Delete search result": {"it": "Elimina"},
    "Delete saved search": {"it": "Elimina ricerca"},
    "Are you sure you want to delete this saved search and its local results?": {
        "it": "Vuoi eliminare questa ricerca salvata e i relativi risultati locali?"
    },
    "Search deletion error": {"it": "Errore durante l'eliminazione"},
    "Could not delete the saved search: {error}": {
        "it": "Impossibile eliminare la ricerca salvata: {error}"
    },
    "Could not load saved search results: {error}": {
        "it": "Impossibile caricare i risultati salvati: {error}"
    },
    "A command uses a variable that does not exist.": {
        "it": "Un comando usa una variabile inesistente."
    },
    "Any snapshot": {"it": "Qualsiasi snapshot"},
    "Associated folder": {"it": "Cartella associata"},
    "Back": {"it": "Indietro"},
    "Backup source": {"it": "Origine del backup"},
    "Browse…": {"it": "Sfoglia…"},
    "Catalogue, outcome, snapshot ID and name": {"it": "Catalogo, esito, ID e nome dello snapshot"},
    "Choose a file outside the catalogue and backup directories.": {
        "it": "Scegli un file esterno alle cartelle del catalogo e dei backup."
    },
    "Choose a snapshot to back up.": {"it": "Scegli uno snapshot di cui creare il backup."},
    "Choose an installation snapshot and associated folder.": {
        "it": "Scegli lo snapshot da installare e una cartella associata."
    },
    "Command": {"it": "Comando"},
    "Commands still used by: {names}": {"it": "Comandi ancora usati da: {names}"},
    "Could not load script history: {error}": {
        "it": "Impossibile caricare lo storico degli script: {error}"
    },
    "Could not load scripts: {error}": {"it": "Impossibile caricare gli script: {error}"},
    "Could not save scripts: {error}": {"it": "Impossibile salvare gli script: {error}"},
    "Could not start the configured shell.": {"it": "Impossibile avviare la shell configurata."},
    "Show script details": {"it": "Mostra dettagli dello script"},
    "Hide script details": {"it": "Nascondi dettagli dello script"},
    "Automatic scripts": {"it": "Script automatici"},
    "Active automations": {"it": "Automazioni attive"},
    "Last execution": {"it": "Ultima esecuzione"},
    "Manual scripts": {"it": "Script manuali"},
    "Custom CLI script": {"it": "Personalizzato da CLI"},
    "No automatic scripts yet.": {"it": "Non ci sono ancora script automatici."},
    "No manual scripts yet.": {"it": "Non ci sono ancora script ad avvio manuale."},
    "This script runs on its trigger.": {"it": "Questo script si avvia quando scatta il trigger."},
    "A script is already running.": {"it": "Un altro script è in esecuzione."},
    "Create script": {"it": "Crea script"},
    "Identity:": {"it": "Identità:"},
    "Repository file:": {"it": "File del repository:"},
    "Current and incoming values:": {"it": "Valori attuali e in arrivo:"},
    "Create copy assigns a new identity and updates references included in this export.": {
        "it": (
            "Crea una copia con una nuova identità e aggiorna i riferimenti inclusi in "
            "questa esportazione."
        )
    },
    "Review repository definition": {"it": "Rivedi definizione del repository"},
    "Confirm replacement": {"it": "Conferma sostituzione"},
    "Replace the saved definition at this identity?": {
        "it": "Sostituire la definizione salvata con questa identità?"
    },
    "Existing resources that keep this identity:": {
        "it": "Risorse esistenti che mantengono questa identità:"
    },
    "No saved commands or scripts reference this identity.": {
        "it": "Nessun comando o script salvato usa questa identità."
    },
    "Files to add or replace:": {"it": "File da aggiungere o sostituire:"},
    "automatic starts enabled": {"it": "avvii automatici abilitati"},
    "automatic starts disabled": {"it": "avvii automatici disabilitati"},
    "This definition is already present with the same content.": {
        "it": "Questa definizione è già presente con lo stesso contenuto."
    },
    "Review imported definition": {"it": "Rivedi definizione importata"},
    "Current and imported values:": {"it": "Valori attuali e importati:"},
    "Replace the local definition at this identity?": {
        "it": "Sostituire la definizione locale con questa identità?"
    },
    "Create snapshot backup": {"it": "Crea backup dello snapshot"},
    "Script activation status": {"it": "Stato di attivazione dello script"},
    "Activate immediately": {"it": "Attiva immediatamente"},
    "Keep disabled": {"it": "Lascia disattivato"},
    "The script runs automatically when its trigger occurs.": {
        "it": "Lo script è subito attivo e partirà al verificarsi del trigger."
    },
    "Enable the script manually from the Scripts page when ready.": {
        "it": "Puoi attivare lo script manualmente dalla pagina Script."
    },
    "Catalogue filter": {"it": "Filtro catalogo"},
    "All catalogues": {"it": "Tutti i cataloghi"},
    "Selected snapshots": {"it": "Snapshot selezionati"},
    "Snapshots with tags": {"it": "Snapshot con tag"},
    "Select snapshots": {"it": "Seleziona snapshot"},
    "Select tags": {"it": "Seleziona tag"},
    "{count} snapshots selected": {"it": "Snapshot selezionati ({count})"},
    " · tags: {tags}": {"it": " · tag: {tags}"},
    "Select at least one snapshot.": {"it": "Seleziona almeno uno snapshot."},
    "Select at least one tag.": {"it": "Seleziona almeno un tag."},
    "Include the target snapshot in the snapshot filter.": {
        "it": "Includi nel filtro lo snapshot di destinazione."
    },
    "This action uses the selected snapshot in the current catalogue.": {
        "it": "Questa azione usa lo snapshot selezionato nel catalogo corrente."
    },
    "Where to apply changes": {"it": "Luogo di intervento"},
    "Specific snapshot": {"it": "Snapshot specifico"},
    "Associated folders": {"it": "Cartelle associate"},
    "All associated folders": {"it": "Tutte le cartelle associate"},
    "One associated folder": {"it": "Una cartella associata"},
    "The relative file will be updated wherever it exists in the installed folders.": {
        "it": "Il file verrà aggiornato in tutte le cartelle installate in cui esiste."
    },
    "The file is changed in the local folders associated with this snapshot.": {
        "it": "Il file viene modificato nelle cartelle locali associate a questo snapshot."
    },
    "The target snapshot is unavailable on this system.": {
        "it": "Lo snapshot di destinazione non è disponibile su questo sistema."
    },
    "The relative file was not found in any associated folder.": {
        "it": "Il file non è stato trovato in nessuna cartella associata."
    },
    "The selected associated folder is unavailable.": {
        "it": "La cartella associata selezionata non è disponibile."
    },
    "Choose the snapshot installed trigger.": {"it": "Scegli il trigger Snapshot installato."},
    "The target files changed. Review the confirmation and try again.": {
        "it": "I file di destinazione sono cambiati. Rivedi la conferma e riprova."
    },
    "Script execution details": {"it": "Dettagli esecuzione script"},
    "No command output available.": {"it": "Nessun output disponibile."},
    "Output": {"it": "Output"},
    "Output was truncated.": {"it": "L’output ha superato il limite di visualizzazione."},
    "Script text size": {"it": "Dimensione del testo degli script"},
    "Used in the execution console and shell command editor.": {
        "it": "Usato nella console di esecuzione e nell’editor dei comandi shell."
    },
    "Choose a destination outside the execution logs.": {
        "it": "Scegli una destinazione esterna alla cartella dei log di esecuzione."
    },
    "The requested execution logs are unavailable.": {
        "it": "I log di esecuzione richiesti non sono disponibili."
    },
    "Keep script logs": {"it": "Conserva i log degli script"},
    "Automatically delete expired console logs and clear their output previews from history. "
    "Dismissed runs and attached logs are removed after the execution retention period when "
    "recovery is closed.": {
        "it": (
            "Elimina automaticamente i log della console scaduti e cancella le relative anteprime "
            "dallo storico. Le esecuzioni rimosse e i log associati vengono eliminati dopo il "
            "periodo di conservazione delle esecuzioni, quando il recupero è concluso."
        )
    },
    "Forever": {"it": "Sempre"},
    "30 days": {"it": "30 giorni"},
    "90 days": {"it": "90 giorni"},
    "1 year": {"it": "1 anno"},
    "Notify when automatic scripts succeed": {"it": "Notifica il successo degli script automatici"},
    "Errors and warnings are always shown.": {"it": "Errori e avvisi vengono sempre mostrati."},
    "Console logs are no longer available for this execution.": {
        "it": "I log della console di questa esecuzione non sono più disponibili."
    },
    "Show CLI output while scripts run": {"it": "Mostra l’output live degli script CLI"},
    "Continue script after a command fails": {"it": "Continua lo script se un comando fallisce"},
    "Run remaining commands and treat the script as successful.": {
        "it": "Esegui i comandi successivi e considera riuscito lo script."
    },
    "Wait before force-stopping a command": {
        "it": "Attesa prima di forzare l’arresto di un comando"
    },
    (
        "After cancellation, send SIGTERM and wait before forcing command termination "
        "on macOS and Linux."
    ): {
        "it": (
            "Dopo l’annullamento, invia SIGTERM e attende prima di forzare l’arresto del "
            "comando su macOS e Linux."
        )
    },
    "Open a separate window that stays open after execution.": {
        "it": "Apre una finestra separata che resta aperta al termine dello script."
    },
    "Shells": {"it": "Shell"},
    "Interpreters available when creating CLI commands.": {
        "it": "Interpreti disponibili per la creazione dei comandi CLI."
    },
    "Add shell": {"it": "Aggiungi shell"},
    "Enter a name and choose an executable file with an absolute path.": {
        "it": "Inserisci un nome e scegli il percorso assoluto di un file eseguibile."
    },
    "This shell is already listed.": {"it": "Questa shell è già presente nell’elenco."},
    "Saved shell": {"it": "Shell salvata"},
    "Add a shell in Scripts settings to continue.": {
        "it": "Aggiungi una shell nelle impostazioni degli script per continuare."
    },
    "Command Prompt is available on Windows only.": {
        "it": "Il prompt dei comandi è disponibile solo su Windows."
    },
    "Create shell command": {"it": "Crea comando shell"},
    "Edit shell command": {"it": "Modifica comando shell"},
    "Add an environment variable…": {"it": "Aggiungi variabile…"},
    "Remove variable {name}": {"it": "Rimuovi variabile {name}"},
    "This variable name cannot be inserted for the selected shell.": {
        "it": "Il nome di questa variabile non è compatibile con la shell selezionata."
    },
    "Insert variable": {"it": "Inserisci variabile"},
    "Passed to the command": {"it": "Passata al comando"},
    "Not passed to the command": {"it": "Non passata al comando"},
    "System environment": {"it": "Ambiente di sistema"},
    "Enter a command name.": {"it": "Inserisci un nome per il comando."},
    "Choose a shell.": {"it": "Scegli una shell."},
    "Enter the shell command.": {"it": "Inserisci il comando shell."},
    "Cut": {"it": "Taglia"},
    "Copy": {"it": "Copia"},
    "Paste": {"it": "Incolla"},
    "Select all": {"it": "Seleziona tutto"},
    "Create variable": {"it": "Crea variabile"},
    "Snappy variables": {"it": "Variabili Snappy"},
    "The command timed out and its process tree could not be stopped.": {
        "it": "Il comando ha superato il timeout e non è stato possibile fermare tutti i processi."
    },
    "The script history must be a regular file.": {
        "it": "Lo storico degli script deve essere un file regolare."
    },
    "Snapshot duplicated": {"it": "Snapshot duplicato"},
    "Local folders updated": {"it": "Cartelle locali aggiornate"},
    "The snapshot was duplicated, but scripts could not identify the copy.": {
        "it": "Lo snapshot è stato duplicato, ma gli script non hanno potuto identificare la copia."
    },
    "Checking target files…": {"it": "Controllo dei file di destinazione…"},
    "The files {first} and {second} are linked to the same data.": {
        "it": "I file {first} e {second} sono collegati agli stessi dati."
    },
    (
        "The backup was deleted. Scripts filtered by tags were skipped because the "
        "snapshot is unavailable in the catalogue."
    ): {
        "it": (
            "Il backup è stato eliminato. Gli script con filtro per tag sono stati saltati "
            "perché lo snapshot non è disponibile nel catalogo."
        )
    },
    "Choose a file outside Snappy’s managed directories.": {
        "it": "Scegli un file esterno alle cartelle gestite da Snappy."
    },
    "Invalid definition JSON": {"it": "JSON della definizione non valido"},
    "Invalid definition file": {"it": "File della definizione non valido"},
    "Definition requires recovery": {"it": "La definizione richiede il recupero"},
    "A required command is unavailable": {"it": "Un comando richiesto è indisponibile"},
    "Unavailable definitions": {"it": "Definizioni indisponibili"},
    "Removal blocked. Dependencies of unavailable definitions cannot be checked.": {
        "it": (
            "Rimozione bloccata. Snappy non può verificare le dipendenze delle "
            "definizioni indisponibili."
        )
    },
    "Recovery copies": {"it": "Copie di recupero"},
    "Verify retained copy again": {"it": "Verifica di nuovo la copia conservata"},
    "Remove registry reference": {"it": "Rimuovi il riferimento dal registro"},
    "Removing registry reference...": {"it": "Rimozione del riferimento dal registro..."},
    "Could not remove registry reference": {
        "it": "Impossibile rimuovere il riferimento dal registro"
    },
    "The registry reference was kept. Error: {error}": {
        "it": "Il riferimento al registro è stato mantenuto. Errore: {error}"
    },
    "Removing this reference leaves files untouched. Continue?": {
        "it": "La rimozione del riferimento lascia intatti i file. Continuare?"
    },
    "Verification result:": {"it": "Esito della verifica:"},
    "Registry reference removed. The files on disk were left unchanged.": {
        "it": "Riferimento rimosso dal registro. I file sul disco non sono stati modificati."
    },
    "Registry reference removed.": {"it": "Riferimento rimosso dal registro."},
    "Refreshing retained-copy status...": {
        "it": "Aggiornamento dello stato delle copie conservate..."
    },
    "Refresh status": {"it": "Aggiorna stato"},
    "Available": {"it": "Disponibile"},
    "Deletion pending": {"it": "Eliminazione in sospeso"},
    "Identity changed": {"it": "Identità cambiata"},
    "Reference removal pending": {"it": "Rimozione del riferimento in sospeso"},
    "Unknown status": {"it": "Stato sconosciuto"},
    "Retained original copies": {"it": "Copie originali conservate"},
    "These copies were kept after snapshot operations so later saves can be reviewed. "
    "They are never deleted automatically.": {
        "it": (
            "Queste copie sono state conservate dopo operazioni sugli snapshot per poter "
            "recuperare eventuali salvataggi successivi. Non vengono mai eliminate automaticamente."
        )
    },
    "Stale references can be removed without deleting files.": {
        "it": "I riferimenti obsoleti si possono rimuovere senza eliminare i file."
    },
    "No retained original copies were found.": {
        "it": "Non sono state trovate copie originali conservate."
    },
    "Operation": {"it": "Operazione"},
    "Loading retained copies...": {"it": "Caricamento delle copie conservate..."},
    "Could not read retained copies": {"it": "Impossibile leggere le copie conservate"},
    "Deleting retained copy...": {"it": "Eliminazione della copia conservata..."},
    "Could not delete retained copy": {"it": "Impossibile eliminare la copia conservata"},
    "The retained copy was kept. Error: {error}": {
        "it": "La copia conservata è stata mantenuta. Errore: {error}"
    },
    "Previous version": {"it": "Versione precedente"},
    "Rollback copy": {"it": "Copia del rollback"},
    "Current destination:": {"it": "Destinazione attuale:"},
    "Previous version path:": {"it": "Percorso della versione precedente:"},
    "Retained copy path:": {"it": "Percorso della copia conservata:"},
    "Created:": {"it": "Creata:"},
    "Current size:": {"it": "Dimensione attuale:"},
    "Recorded size:": {"it": "Dimensione registrata:"},
    "Calculate current size": {"it": "Calcola dimensione attuale"},
    "Scanning retained copy...": {"it": "Scansione della copia conservata..."},
    "Scanned {count} entries": {"it": "Elementi analizzati: {count}"},
    "Measured size:": {"it": "Dimensione misurata:"},
    "Open previous version folder": {"it": "Apri cartella della versione precedente"},
    "Open retained copy folder": {"it": "Apri cartella della copia conservata"},
    "Restore previous version": {"it": "Ripristina versione precedente"},
    "Delete previous version": {"it": "Elimina versione precedente"},
    "Delete retained copy": {"it": "Elimina copia conservata"},
    "Deleting this previous version cannot be undone. Continue?": {
        "it": "L’eliminazione di questa versione precedente è definitiva. Continuare?"
    },
    "Previous version restored.": {"it": "Versione precedente ripristinata."},
    "Previous version deleted.": {"it": "Versione precedente eliminata."},
    "Deleting this retained copy cannot be undone. Continue?": {
        "it": "L’eliminazione di questa copia conservata è definitiva. Continuare?"
    },
    "Retained copy deleted.": {"it": "Copia conservata eliminata."},
    "Recovery state:": {"it": "Stato del recupero:"},
    "Cleanup pending": {"it": "Pulizia in sospeso"},
    "Registration pending": {"it": "Registrazione in sospeso"},
    "Retry this publication": {"it": "Riprova questa pubblicazione"},
    "Retry all publications": {"it": "Riprova tutte le pubblicazioni"},
    "Selected recovery completed.": {"it": "Recupero selezionato completato."},
    "Recovery completed": {"it": "Recupero completato"},
    "Recovery still needs attention": {"it": "Il recupero richiede ancora attenzione"},
    "Problem:": {"it": "Problema:"},
    "Ready": {"it": "Pronto"},
    "Damaged": {"it": "Danneggiato"},
    "No recovery copies need review.": {"it": "Nessuna copia di recupero da esaminare."},
    "Replacement published": {"it": "Sostituzione pubblicata"},
    "Replacement not published": {"it": "Sostituzione non pubblicata"},
    "Replacement outcome uncertain": {"it": "Esito della sostituzione incerto"},
    "Marking this record as reviewed allows normal cleanup to resume.": {
        "it": "Segnando il record come esaminato, la pulizia automatica può riprendere."
    },
    "Open recovery folder": {"it": "Apri cartella di recupero"},
    "Mark as reviewed": {"it": "Segna come esaminato"},
    "Review the recovery copies before removing this execution.": {
        "it": "Esamina le copie di recupero prima di rimuovere questa esecuzione."
    },
    "Recovery copy is unavailable.": {"it": "La copia di recupero non è disponibile."},
    "Files already updated: {paths}": {"it": "File già aggiornati: {paths}"},
    "Output encoding": {"it": "Codifica dell’output"},
    "Automatic, or enter a text encoding": {"it": "Automatica, oppure indica una codifica"},
    "Enter a valid text encoding.": {"it": "Inserisci una codifica di testo valida."},
    "The replacement was already published at {path}.": {
        "it": "La sostituzione è già stata applicata a {path}."
    },
    "The previous file was preserved at {path}.": {
        "it": "La versione precedente è stata conservata in {path}."
    },
    "The destination selected in Configuration requires the current catalogue.": {
        "it": "La destinazione scelta in Configurazione vincola lo script al catalogo corrente."
    },
    "This script will run only for events in the destination catalogue ({path}).": {
        "it": "Lo script partirà solo per eventi del catalogo di destinazione ({path})."
    },
    "Current catalogue only": {"it": "Solo catalogo corrente"},
    "Custom script": {"it": "Personalizzato"},
    "Disabled": {"it": "Disattivato"},
    "Default working directory for new scripts": {
        "it": "Cartella di lavoro predefinita per i nuovi script"
    },
    "Edit script": {"it": "Modifica script"},
    "Enabled": {"it": "Attivo"},
    "Enter a command, an absolute shell path and a positive timeout.": {
        "it": "Inserisci un comando, il percorso assoluto della shell e un timeout positivo."
    },
    "Enter a file and text to find.": {"it": "Inserisci un file e il testo da cercare."},
    "Enter a relative path inside the associated folder.": {
        "it": "Inserisci un percorso relativo dentro la cartella associata."
    },
    "Enter a script name.": {"it": "Inserisci un nome per lo script."},
    "Enter an absolute file path.": {"it": "Inserisci il percorso assoluto del file."},
    "Enter an absolute working directory.": {
        "it": "Inserisci il percorso assoluto della cartella di lavoro."
    },
    "Execution history": {"it": "Storico esecuzioni"},
    "The selected catalogue changed while waiting": {
        "it": "Il catalogo selezionato è cambiato durante l’attesa."
    },
    "The selected catalogue is unavailable": {"it": "Il catalogo selezionato non è disponibile."},
    "The selected snapshot is unavailable": {"it": "Lo snapshot selezionato non è disponibile."},
    "Logs are no longer available for this execution.": {
        "it": "I log non sono più disponibili per questa esecuzione."
    },
    "Another catalogue operation is running.": {
        "it": "È già in corso un’altra operazione sul catalogo."
    },
    "Reload the catalogue before installing.": {"it": "Ricarica il catalogo prima di installare."},
    "The catalogue operation could not start.": {
        "it": "Impossibile avviare l’operazione sul catalogo."
    },
    "Started by {name}": {"it": "Avviato da {name}"},
    "{duration} s": {"it": "{duration} s"},
    "Search executions…": {"it": "Cerca esecuzioni…"},
    "All statuses": {"it": "Tutti gli stati"},
    "Copy errors": {"it": "Copia gli errori"},
    "Remove from history": {"it": "Rimuovi dalla cronologia"},
    "Finishing": {"it": "Completamento"},
    "Completed with errors": {"it": "Completata con errori"},
    "Interrupted": {"it": "Interrotta"},
    "Waiting": {"it": "In attesa"},
    "Skipped": {"it": "Ignorata"},
    "Triggered": {"it": "Avviata"},
    "Not triggered": {"it": "Non avviata"},
    "No recorded result": {"it": "Nessun risultato registrato"},
    "Manual trigger": {"it": "Avvio manuale"},
    "Automatic trigger": {"it": "Avvio automatico"},
    "Replace regular expression": {"it": "Sostituisci con espressione regolare"},
    "Edit INI": {"it": "Modifica INI"},
    "Edit JSON": {"it": "Modifica JSON"},
    "No error message was recorded.": {"it": "Non è stato registrato alcun messaggio di errore."},
    "Output preview": {"it": "Anteprima dell’output"},
    "Copy output": {"it": "Copia l’output"},
    "No matching executions.": {"it": "Nessuna esecuzione corrispondente."},
    "No executions yet.": {"it": "Non ci sono ancora esecuzioni."},
    "Select an execution": {"it": "Seleziona un’esecuzione"},
    "Previous page": {"it": "Pagina precedente"},
    "Next page": {"it": "Pagina successiva"},
    "Page {page} of {total}": {"it": "Pagina {page} di {total}"},
    "Loading execution details…": {"it": "Caricamento dei dettagli dell’esecuzione…"},
    "Copy error": {"it": "Copia l’errore"},
    "Actions": {"it": "Azioni"},
    "Options": {"it": "Opzioni"},
    "Definition": {"it": "Definizione"},
    "Input": {"it": "Input"},
    "None": {"it": "Nessuno"},
    "Message": {"it": "Messaggio"},
    "Choose a command": {"it": "Scegli un comando"},
    "Internal script": {"it": "Script interno"},
    "Local file": {"it": "File locale"},
    "Reusable shell commands available to scripts.": {
        "it": "Comandi shell riutilizzabili negli script.",
    },
    "Search commands by name, description or command": {
        "it": "Cerca per nome, descrizione o testo del comando",
    },
    "1 command": {"it": "1 comando"},
    "{count} commands": {"it": "{count} comandi"},
    "No commands match your search.": {"it": "Nessun comando corrisponde alla ricerca."},
    "No commands defined yet.": {"it": "Nessun comando definito."},
    "Command options": {"it": "Opzioni comando"},
    "Manage commands": {"it": "Gestione comandi"},
    "Manage local scripts, commands and triggers.": {
        "it": "Gestisci script locali, comandi e trigger."
    },
    "Manage variables": {"it": "Gestisci variabili"},
    "Variables shared across this Snappy profile's scripts.": {
        "it": "Definizioni condivise tra gli script del profilo Snappy."
    },
    "Search variables by key or description": {"it": "Cerca variabile per chiave o descrizione"},
    "{count} variables": {"it": "{count} variabili"},
    "Variable value is not set": {"it": "Valore non configurato"},
    "No variables match your search.": {"it": "Nessuna variabile corrisponde alla ricerca."},
    "No variables defined yet.": {"it": "Non hai ancora definito variabili."},
    "Variable options": {"it": "Opzioni variabile"},
    "More variable actions": {"it": "Altre azioni sulle variabili"},
    "Manually": {"it": "Manualmente"},
    "Move down": {"it": "Sposta giù"},
    "Move up": {"it": "Sposta su"},
    "New command": {"it": "Nuovo comando"},
    "Next": {"it": "Avanti"},
    "Not configured": {"it": "Non configurato"},
    "On trigger": {"it": "Su trigger"},
    "Open this script's catalogue before editing it.": {
        "it": "Apri il catalogo di questo script prima di modificarlo."
    },
    "Parameters": {"it": "Parametri"},
    "Relative file": {"it": "Percorso relativo del file"},
    "Remove script": {"it": "Rimuovi script"},
    "Remove this script from Snappy?": {"it": "Rimuovere questo script da Snappy?"},
    "Replace text in a file": {"it": "Sostituisci testo in un file"},
    "Replacement": {"it": "Testo sostitutivo"},
    "Run": {"it": "Esegui"},
    "Run script": {"it": "Esegui script"},
    "Running “{name}”…": {"it": "Esecuzione di “{name}”…"},
    "Script": {"it": "Script"},
    "Script completed": {"it": "Script completato"},
    "Execution history could not be saved": {
        "it": "Impossibile salvare lo storico dell’esecuzione"
    },
    "Script failed": {"it": "Script fallito"},
    "Launch": {"it": "Avvio"},
    "Review": {"it": "Riepilogo"},
    "Select": {"it": "Seleziona"},
    "Filter options…": {"it": "Filtra opzioni…"},
    "Add command": {"it": "Aggiungi comando"},
    "Choose what the script will do.": {"it": "Scegli cosa deve fare lo script."},
    "Choose an action": {"it": "Scegli un’azione"},
    "Setup": {"it": "Configurazione"},
    "Script details": {"it": "Dettagli dello script"},
    "Name the script and choose what it can do.": {
        "it": "Assegna un nome allo script e scegli che cosa deve fare."
    },
    "e.g. Configure local paths": {"it": "Es. Configura i percorsi locali"},
    "Enable this script": {"it": "Attiva questo script"},
    "Use an action built into Snappy.": {"it": "Usa un’azione integrata in Snappy."},
    "Run an ordered sequence of shell commands.": {
        "it": "Esegui una sequenza ordinata di comandi shell."
    },
    "When should it run?": {"it": "Quando deve partire?"},
    "Choose how Snappy starts this script.": {"it": "Scegli come Snappy avvierà questo script."},
    "Start it from the Scripts page.": {"it": "Avvialo dalla pagina Script."},
    "Start it after a selected operation succeeds.": {
        "it": "Avvialo quando l’operazione scelta riesce."
    },
    "Configure the action": {"it": "Configura l’azione"},
    "Choose the target and provide the action details.": {
        "it": "Scegli il bersaglio e imposta i dettagli dell’azione."
    },
    "Select snapshot": {"it": "Seleziona snapshot"},
    "Choose a snapshot": {"it": "Scegli uno snapshot"},
    "Select associated folder": {"it": "Seleziona cartella associata"},
    "Choose an associated folder": {"it": "Scegli una cartella associata"},
    "Back up the captured copy in the catalogue.": {"it": "Salva la copia catturata nel catalogo."},
    "Back up the current files on this computer.": {
        "it": "Salva i file attualmente presenti su questo computer."
    },
    "Review your script": {"it": "Controlla lo script"},
    "Check the settings before saving.": {"it": "Verifica le impostazioni prima di salvare."},
    "Command sequence": {"it": "Sequenza di comandi"},
    "Add commands in the order they should run.": {
        "it": "Aggiungi i comandi nell’ordine in cui devono essere eseguiti."
    },
    "{name} (unavailable)": {"it": "{name} (non disponibile)"},
    "Set the target and what this script will do.": {
        "it": "Scegli su cosa deve intervenire lo script."
    },
    "Remove the matching text": {"it": "Rimuovi il testo trovato"},
    "Script type": {"it": "Tipo di script"},
    "Script variable": {"it": "Variabile dello script"},
    "Scripts": {"it": "Script"},
    "Total scripts": {"it": "Script totali"},
    "Scripts must have unique identifiers.": {
        "it": "Gli script devono avere identificativi univoci."
    },
    "Choose an associated folder.": {"it": "Scegli una cartella associata."},
    "File": {"it": "File"},
    "Select a file": {"it": "Seleziona un file"},
    "Select a folder": {"it": "Seleziona una cartella"},
    "Select at least one existing command.": {"it": "Seleziona almeno un comando esistente."},
    (
        "Separate names with commas. For example, use ${SNAPPY_VAR_NAME} in Bash "
        "or $env:SNAPPY_VAR_NAME in PowerShell."
    ): {
        "it": (
            "Separa i nomi con virgole. Usa ad esempio ${SNAPPY_VAR_NAME} in Bash "
            "o $env:SNAPPY_VAR_NAME in PowerShell."
        )
    },
    "Shell command": {"it": "Comando di shell"},
    "Shell commands": {"it": "Comandi di shell"},
    "Shell executable": {"it": "Eseguibile della shell"},
    "Shell family": {"it": "Tipo di shell"},
    "Shell scripts can only run manually.": {
        "it": "Gli script di shell si possono eseguire solo manualmente."
    },
    "Snappy Scripts folder": {"it": "Cartella Script di Snappy"},
    "Snappy is already running": {"it": "Snappy è già in esecuzione"},
    "Startup screen": {"it": "Schermata iniziale"},
    "Choose which dashboard page to open when Snappy starts.": {
        "it": "Scegli quale schermata della dashboard aprire all’avvio di Snappy."
    },
    "Launch Snappy at system startup": {"it": "Avvia Snappy all’avvio del sistema"},
    (
        "Start automatically when you sign in. On Windows, this entry appears in "
        "Task Manager under Startup apps."
    ): {
        "it": (
            "Avvia Snappy automaticamente quando accedi. Su Windows, la voce compare in "
            "Gestione attività nella sezione App di avvio."
        )
    },
    "Startup integration error": {"it": "Errore dell’avvio automatico"},
    "Could not update the startup setting: {error}": {
        "it": "Impossibile aggiornare l’impostazione di avvio automatico: {error}"
    },
    "Only one instance of Snappy can be open at a time.": {
        "it": "È possibile aprire una sola istanza di Snappy alla volta."
    },
    "Select the default working directory for new scripts": {
        "it": "Seleziona la cartella di lavoro predefinita per i nuovi script"
    },
    "Use Snappy Scripts folder": {"it": "Usa la cartella Script di Snappy"},
    (
        "Used only for new scripts; if unset, commands use the Snappy Scripts folder. "
        "Existing scripts stay unchanged."
    ): {
        "it": (
            "Usata solo per i nuovi script; se non impostata, i comandi usano la cartella "
            "Script di Snappy. Gli script esistenti restano invariati."
        )
    },
    "Snapshot filter": {"it": "Filtro snapshot"},
    "Snapshot from the trigger": {"it": "Snapshot fornito dal trigger"},
    "Text to find": {"it": "Testo da cercare"},
    "The command exceeded its timeout.": {"it": "Il comando ha superato il tempo massimo."},
    "The event did not provide a snapshot to back up.": {
        "it": "Il trigger non ha fornito uno snapshot di cui creare il backup."
    },
    "The operation succeeded, but these scripts failed: {names}": {
        "it": "Operazione riuscita. Script falliti: {names}"
    },
    "The operation will run without scripts. Check the script configuration.": {
        "it": "L’operazione proseguirà senza script. Controlla la configurazione degli script."
    },
    "The script configuration changed. Reload it and try again.": {
        "it": "La configurazione degli script è cambiata. Ricaricala e riprova."
    },
    "The script configuration is being saved by another instance.": {
        "it": "Un’altra istanza sta salvando la configurazione degli script."
    },
    "The script could not start.": {"it": "Impossibile avviare lo script."},
    "The script ran, but its history could not be saved.": {
        "it": "Lo script è stato eseguito. Impossibile salvare lo storico."
    },
    "Simple replacement": {"it": "Sostituzione semplice"},
    "Regular expression": {"it": "Espressione regolare"},
    "Custom formatter": {"it": "Formatter personalizzato"},
    "Replacement mode": {"it": "Modalità di sostituzione"},
    "Search pattern": {"it": "Espressione da cercare"},
    "Replacement template": {"it": "Modello di sostituzione"},
    "Replace the first match only": {"it": "Sostituisci solo la prima occorrenza"},
    "Use \\1 or \\g<name> to reuse captured text. Uncheck to replace all matches.": {
        "it": "Riusa i gruppi con \\1 o \\g<name>. Togli la spunta per sostituirli tutti."
    },
    "Occurrences": {"it": "Occorrenze"},
    "First match": {"it": "Prima occorrenza"},
    "All matches": {"it": "Tutte le occorrenze"},
    "File format": {"it": "Formato del file"},
    "Maximum file size for text replacement": {
        "it": "Dimensione massima dei file per la sostituzione del testo"
    },
    "Increasing this limit uses more memory and can make replacements take longer.": {
        "it": "Aumentare questo limite usa più memoria e può allungare le sostituzioni."
    },
    "Maximum time allowed for a single regex replacement.": {
        "it": "Tempo massimo per una singola sostituzione tramite regex."
    },
    "INI section": {"it": "Sezione INI"},
    "Regex replacement timeout": {"it": "Timeout delle regex di sostituzione"},
    "Replacement value": {"it": "Nuovo valore"},
    "JSON value": {"it": "Valore JSON"},
    'Use a root-level key and a JSON value, such as "text", 42 or true.': {
        "it": 'Chiave al livello principale e valore JSON, ad esempio "testo", 42 o true.'
    },
    "Choose a file for the replacement.": {
        "it": "Scegli il file su cui applicare la sostituzione."
    },
    "Choose a {extension} file.": {"it": "Scegli un file {extension}."},
    "Enter a regular expression.": {"it": "Inserisci un’espressione regolare."},
    "The regular expression found no matches.": {
        "it": "L’espressione regolare non ha trovato corrispondenze."
    },
    "The replacement regular expression timed out.": {
        "it": "La sostituzione con l’espressione regolare ha superato il tempo massimo."
    },
    "Text replacements are limited to {size} MiB per file.": {
        "it": "La sostituzione del testo è limitata a {size} MiB per file."
    },
    "The script requires a text file.": {"it": "Seleziona un file di testo."},
    "The file could not be decoded as text.": {"it": "Impossibile leggere il file come testo."},
    "The replacement cannot be written in the file's encoding.": {
        "it": "La codifica del file non supporta i caratteri della sostituzione."
    },
    "The replacement contains a NUL character.": {
        "it": "La sostituzione contiene un carattere NUL."
    },
    "Could not read the INI file: {error}": {"it": "Impossibile leggere il file INI. {error}"},
    "Enter an INI section and key.": {"it": "Inserisci la sezione e la chiave INI."},
    "INI replacements must be single-line text.": {
        "it": "I campi per la sostituzione INI devono contenere testo su una sola riga."
    },
    "The INI section or key does not exist.": {"it": "La sezione o la chiave INI non esiste."},
    "The INI key is inherited or cannot be updated in place.": {
        "it": "La chiave INI è ereditata o non può essere aggiornata nella sezione indicata."
    },
    "Could not read the JSON file: {error}": {"it": "Impossibile leggere il file JSON. {error}"},
    "Enter a JSON key.": {"it": "Inserisci una chiave JSON."},
    "Enter a valid JSON value.": {"it": "Inserisci un valore JSON valido."},
    "The JSON file must contain an object at the root.": {
        "it": "Il file JSON deve contenere un oggetto al livello principale."
    },
    "The JSON key does not exist: {name}": {
        "it": "La chiave JSON «{name}» non esiste al livello principale."
    },
    "JSON values must be finite.": {"it": "I valori numerici JSON devono essere finiti."},
    "JSON contains a duplicate key.": {"it": "Il JSON contiene una chiave duplicata."},
    "The script target must be an existing regular file.": {
        "it": "Il bersaglio dello script deve essere un file regolare esistente."
    },
    "The selected association is missing from this installation.": {
        "it": "La cartella associata selezionata manca da questa installazione."
    },
    "The shell command failed.": {"it": "Il comando di shell è fallito."},
    "The snapshot or backup folder is unavailable.": {
        "it": "Lo snapshot o la cartella dei backup non è disponibile."
    },
    "The target file changed while the script was running.": {
        "it": "Il file è cambiato durante l’esecuzione dello script."
    },
    "The text to replace must appear exactly once.": {
        "it": "Il testo da sostituire deve comparire esattamente una volta."
    },
    "This script is configured for a different catalogue.": {
        "it": "Questo script è configurato per un altro catalogo."
    },
    "This script is configured for manual execution.": {
        "it": "Questo script è configurato per l’esecuzione manuale."
    },
    "This script is disabled.": {"it": "Questo script è disattivato."},
    "This script requires its configured trigger.": {
        "it": "Questo script richiede il trigger configurato."
    },
    "Timeout (seconds)": {"it": "Timeout (secondi)"},
    "Trigger": {"it": "Trigger"},
    "Trigger list": {"it": "Elenco dei trigger"},
    "Add trigger": {"it": "Aggiungi trigger"},
    "Add action": {"it": "Aggiungi azione"},
    "New automatic trigger": {"it": "Nuovo trigger automatico"},
    "Edit automatic trigger": {"it": "Modifica trigger automatico"},
    "Scope": {"it": "Ambito"},
    "Activation": {"it": "Attivazione"},
    "Filter step": {"it": "Filtro"},
    "Configure when and on which snapshots this script starts.": {
        "it": "Configura quando e su quali snapshot deve partire questo script."
    },
    "Which event should start the script?": {"it": "Quale evento deve avviare lo script?"},
    "Choose an event. The trigger runs after the operation has completed successfully.": {
        "it": "Scegli un evento. Il trigger parte dopo il completamento corretto dell’operazione."
    },
    "Snapshot installed.": {"it": "Dopo l’installazione di uno snapshot."},
    "A new snapshot is created.": {"it": "Quando viene creato un nuovo snapshot."},
    "A snapshot is modified.": {"it": "Dopo una modifica allo snapshot."},
    "A snapshot is removed.": {"it": "Quando uno snapshot viene rimosso."},
    "A snapshot is duplicated.": {"it": "Dopo la duplicazione di uno snapshot."},
    "Associated folders change.": {"it": "Quando cambiano le cartelle associate."},
    "A manual backup is created.": {"it": "Dopo la creazione di un backup manuale."},
    "A manual backup is removed.": {"it": "Quando viene rimosso un backup manuale."},
    "Where should it apply?": {"it": "Dove si applica?"},
    "Choose all catalogues or limit this trigger to one catalogue.": {
        "it": "Scegli tutti i cataloghi oppure limita il trigger a un catalogo specifico."
    },
    "The trigger listens for events from every available catalogue.": {
        "it": "Il trigger ascolta gli eventi di ogni catalogo disponibile."
    },
    "A specific catalogue": {"it": "Un catalogo specifico"},
    "The trigger starts only for the catalogue you select.": {
        "it": "Il trigger parte solo per il catalogo che selezioni."
    },
    "Choose a catalogue": {"it": "Scegli un catalogo"},
    "Select a catalogue before continuing.": {"it": "Seleziona un catalogo prima di continuare."},
    "No catalogues are available.": {"it": "Nessun catalogo disponibile."},
    "Which snapshots should activate it?": {"it": "Quali snapshot devono attivarlo?"},
    "Add a filter only if the script should react to some snapshots.": {
        "it": "Aggiungi un filtro solo se lo script deve reagire ad alcuni snapshot."
    },
    "No additional filter.": {"it": "Nessun filtro aggiuntivo."},
    "Choose one or more snapshots.": {"it": "Scegli uno o più snapshot."},
    "At least one matching tag starts the script.": {
        "it": "È sufficiente che corrisponda almeno un tag."
    },
    "Selected snapshots need one specific catalogue.": {
        "it": "Gli snapshot selezionati richiedono un catalogo specifico."
    },
    "For duplicate events, IDs match the source and tags match the new snapshot.": {
        "it": (
            "Negli eventi di duplicazione, gli ID filtrano lo snapshot sorgente "
            "e i tag quello creato."
        )
    },
    "No snapshots are available in this catalogue.": {
        "it": "Non ci sono snapshot disponibili in questo catalogo."
    },
    "Snapshots included": {"it": "Snapshot inclusi"},
    "Edit selection": {"it": "Modifica selezione"},
    "Search snapshots": {"it": "Cerca snapshot"},
    "Enter at least one tag.": {"it": "Indica almeno un tag."},
    "Tags separated by commas": {"it": "Tag separati da virgole"},
    "Review and activate": {"it": "Controlla e attiva"},
    "Review the trigger settings before adding it to the script.": {
        "it": "Verifica le impostazioni del trigger prima di aggiungerlo allo script."
    },
    "Activate this trigger immediately": {"it": "Attiva questo trigger subito"},
    "The script will be ready to start when the configured event occurs.": {
        "it": "Lo script sarà pronto a partire appena avviene l’evento configurato."
    },
    "Trigger summary": {"it": "Riepilogo trigger"},
    "Trigger name": {"it": "Nome trigger"},
    "Trigger description": {"it": "Descrizione trigger"},
    "This trigger is inactive until automatic starts are enabled.": {
        "it": "Questo trigger resta inattivo finché non abiliti gli avvii automatici."
    },
    "Save trigger": {"it": "Salva trigger"},
    "Unsupported script configuration version.": {
        "it": "Versione della configurazione degli script non supportata."
    },
    "Use uppercase letters, digits and underscores for variable names.": {
        "it": "Usa lettere maiuscole, cifre e trattini bassi nei nomi delle variabili."
    },
    "Value": {"it": "Valore"},
    "Variables and commands must have unique identifiers.": {
        "it": "Variabili e comandi devono avere identificativi univoci."
    },
    "Variables still used by: {names}": {"it": "Variabili ancora usate da: {names}"},
    "Variables to pass": {"it": "Variabili da passare"},
    "Working directory": {"it": "Cartella di lavoro"},
    "Working directory mode": {"it": "Modalità della cartella di lavoro"},
    "Favorite folder": {"it": "Cartella preferita"},
    "Choose a folder saved in Snappy favorites.": {
        "it": "Scegli una cartella salvata tra i preferiti di Snappy."
    },
    "Add favorite folders in Settings to enable this choice.": {
        "it": "Aggiungi cartelle preferite nelle Impostazioni per usare questa opzione."
    },
    "Custom path": {"it": "Percorso personalizzato"},
    "Enter a path or browse for a folder.": {
        "it": "Inserisci un percorso o seleziona una cartella."
    },
    "Choose a favorite folder.": {"it": "Scegli una cartella preferita."},
    "You are about to run “{name}”.": {"it": "Stai per eseguire “{name}”."},
    "{common}, archive path": {"it": "{common}, percorso dell’archivio"},
    "{common}, confirmed associated folders": {"it": "{common}, cartelle associate confermate"},
    "{seconds:.2f} s": {"it": "{seconds:.2f} s"},
    "Snapshot installed": {"it": "Snapshot installato"},
    "Snapshot created": {"it": "Snapshot creato"},
    "Snapshot modified": {"it": "Snapshot modificato"},
    "Snapshot deleted": {"it": "Snapshot eliminato"},
    "Manual backup created": {"it": "Backup manuale creato"},
    "Manual backup deleted": {"it": "Backup manuale eliminato"},
    "Status": {"it": "Stato"},
    "Values found": {"it": "Valori trovati"},
    "Progress": {"it": "Progresso"},
    "Pending": {"it": "In attesa"},
    "Results": {"it": "Risultati"},
    "Results ({count})": {"it": "Risultati ({count})"},
    "Starting...": {"it": "Avvio..."},
    "Searching...": {"it": "Ricerca in corso..."},
    "Scan: {file_name}": {"it": "Scansione: {file_name}"},
    "Choose directory": {"it": "Scegli directory"},
    "Catalogue path": {"it": "Percorso del catalogo"},
    "Catalogue storage": {"it": "Archiviazione del catalogo"},
    "Network share": {"it": "Condivisione di rete"},
    "Storage type": {"it": "Tipo di archiviazione"},
    "Choose a catalogue folder": {"it": "Scegli una cartella per il catalogo"},
    "Use catalogue": {"it": "Usa catalogo"},
    "Configure catalogue storage": {"it": "Configura l’archiviazione del catalogo"},
    "Checking catalogue access…": {"it": "Verifica accesso al catalogo…"},
    "Catalogue ready": {"it": "Catalogo pronto"},
    "The catalogue selection has been saved.": {"it": "La selezione del catalogo è stata salvata."},
    "Catalogue setup failed": {"it": "Configurazione del catalogo non riuscita"},
    "The verified selection could not be saved: {error}": {
        "it": "Impossibile salvare la selezione verificata: {error}"
    },
    "The catalogue could not be configured: {error}": {
        "it": "Impossibile configurare il catalogo: {error}"
    },
    "Select a local folder for the snapshot catalogue.": {
        "it": "Seleziona una cartella locale per il catalogo degli snapshot."
    },
    "Select an existing, mounted network share. Snappy checks this account's create, modify, "
    "rename and delete access, then verifies both catalogue locks.": {
        "it": "Seleziona una condivisione di rete esistente e montata. Snappy verifica i permessi "
        "di creazione, modifica, rinomina ed eliminazione di questo account, poi controlla "
        "i lock del catalogo."
    },
    "Snappy will verify the selection before saving. Remote setup creates or reads its identity "
    "marker.": {
        "it": "Snappy verificherà la selezione prima di salvarla. Per la condivisione remota, "
        "creerà o leggerà il marcatore d’identità."
    },
    "Use this local folder as the catalogue for future operations.": {
        "it": "Usa questa cartella locale per le operazioni future sul catalogo."
    },
    "Remote catalogue unavailable": {"it": "Catalogo remoto non disponibile"},
    "Retry": {"it": "Riprova"},
    "Unknown filesystem": {"it": "File system sconosciuto"},
    "Unknown share": {"it": "Condivisione sconosciuta"},
    "Unknown identity": {"it": "Identità sconosciuta"},
    "The private catalogue state folder cannot be a symbolic link.": {
        "it": "La cartella privata dello stato del catalogo non può essere un collegamento "
        "simbolico."
    },
    "The private catalogue state folder is not private.": {
        "it": "La cartella privata dello stato del catalogo non ha permessi riservati al profilo."
    },
    "The selected folder is on a local filesystem ({filesystem}), not a mounted network share.": {
        "it": "La cartella selezionata si trova su un file system locale ({filesystem}), "
        "non su una "
        "condivisione di rete montata."
    },
    "The share changed the contents of the permission-check file.": {
        "it": "La condivisione ha modificato il contenuto del file di verifica dei permessi."
    },
    "The remote catalogue identity is incomplete. Configure the share again.": {
        "it": "L’identità del catalogo remoto è incompleta. Configura di nuovo la condivisione."
    },
    "The remote catalogue identity is invalid. Configure the share again.": {
        "it": "L’identità del catalogo remoto non è valida. Configura di nuovo la condivisione."
    },
    "The catalogue is locked by another Snappy instance. Wait for its operation to finish, "
    "then retry.": {
        "it": "Il catalogo è bloccato da un’altra istanza di Snappy. Attendi che termini "
        "l’operazione, "
        "poi riprova."
    },
    "A different share is mounted at the selected path. Expected {filesystem} share {source}.": {
        "it": "Nel percorso selezionato è montata una condivisione diversa. Attesa: {filesystem} "
        "{source}."
    },
    "The share is mounted, but its catalogue identity does not match the saved UUID "
    "{catalogue_id}. Check that this is the intended catalogue.": {
        "it": "La condivisione è montata, ma l’identità del catalogo non corrisponde all’UUID "
        "salvato {catalogue_id}. Verifica che sia il catalogo previsto."
    },
    "Access to the catalogue share was denied. Check this account's share permissions.": {
        "it": "Accesso negato alla condivisione del catalogo. Verifica i permessi di "
        "questo account."
    },
    "The expected share is absent or unavailable at {path}. Mount it and retry.": {
        "it": "La condivisione attesa non è presente o non è disponibile in {path}. "
        "Montala e riprova."
    },
    "This account cannot read the catalogue identity. Check the share permissions.": {
        "it": "Questo account non può leggere l’identità del catalogo. Verifica i permessi della "
        "condivisione."
    },
    "The share or its catalogue identity could not be verified: {error}": {
        "it": "Impossibile verificare la condivisione o l’identità del catalogo: {error}"
    },
    "This account does not have the required access to the catalogue: {error}": {
        "it": "Questo account non dispone dei permessi necessari per il catalogo: {error}"
    },
    "The selected catalogue folder is unavailable: {error}": {
        "it": "La cartella selezionata per il catalogo non è disponibile: {error}"
    },
    "The catalogue could not be opened: {error}": {"it": "Impossibile aprire il catalogo: {error}"},
    "Map folders on this computer": {"it": "Associa le cartelle su questo computer"},
    "Choose the local destination for each folder in {name}. These paths apply only to this "
    "Snappy profile.": {
        "it": "Scegli la destinazione locale di ogni cartella in {name}. Questi percorsi valgono "
        "solo per questo profilo Snappy."
    },
    "Choose a local folder": {"it": "Scegli una cartella locale"},
    "Folder {index} · {name}": {"it": "Cartella {index} · {name}"},
    "Save mappings": {"it": "Salva associazioni"},
    "Folder mapping required": {"it": "Associazioni delle cartelle richieste"},
    "Choose an absolute local path for every snapshot folder.": {
        "it": "Scegli un percorso locale assoluto per ogni cartella dello snapshot."
    },
    "Save local folder mapping": {"it": "Salva le associazioni locali delle cartelle"},
    "Saving this computer's folder mapping…": {
        "it": "Salvataggio delle associazioni delle cartelle di questo computer…"
    },
    "Check local folder mapping": {"it": "Verifica le associazioni locali delle cartelle"},
    "Checking folders for this computer…": {"it": "Verifica delle cartelle per questo computer…"},
    "Folder mapping error": {"it": "Errore nelle associazioni delle cartelle"},
    "The folder mapping could not be saved: {error}": {
        "it": "Impossibile salvare le associazioni delle cartelle: {error}"
    },
    "The local folder mapping could not be loaded: {error}": {
        "it": "Impossibile caricare le associazioni locali delle cartelle: {error}"
    },
    "Last installation in catalogue": {"it": "Ultima installazione nel catalogo"},
    "Installed on this PC": {"it": "Installato su questo PC"},
    "Installed": {"it": "Installato"},
    "Not installed": {"it": "Non installato"},
    "Unknown": {"it": "Sconosciuto"},
    "This PC has no confirmed installation record for this snapshot.": {
        "it": "Questo PC non ha un registro di installazione confermato per questo snapshot."
    },
    "No installed folders are recorded for this PC.": {
        "it": "Non risultano cartelle installate registrate per questo PC."
    },
    "Unreadable snapshot · {folder}": {"it": "Snapshot illeggibile · {folder}"},
    "This snapshot entry could not be read: {reason}": {
        "it": "Impossibile leggere questa voce dello snapshot: {reason}"
    },
    "Installed locally": {"it": "Installato localmente"},
    "The folders were installed. Snappy will retry applying the directory "
    "permissions when the catalogue is opened again.": {
        "it": "Le cartelle sono state installate. Snappy riproverà ad applicare i permessi "
        "delle cartelle alla prossima apertura del catalogo."
    },
    "Installed locally; shared update pending": {
        "it": "Installato localmente; aggiornamento condiviso in attesa"
    },
    "The folders were installed on this PC, but the shared catalogue update ({field}) is "
    "pending. This profile will retry it when the catalogue is opened again.": {
        "it": "Le cartelle sono state installate su questo PC, ma l’aggiornamento condiviso del "
        "catalogo ({field}) è in attesa. Questo profilo riproverà alla prossima apertura "
        "del catalogo."
    },
    "Configuration tags": {"it": "Tag configurazioni"},
    "Add tag": {"it": "Aggiungi tag"},
    "Add one or more tags to assign to configurations": {
        "it": "Aggiungi uno o più tag da assegnare alle configurazioni"
    },
    "Enter the tag name": {"it": "Inserisci il nome del tag"},
    "Add": {"it": "Aggiungi"},
    "Cancel": {"it": "Annulla"},
    "The tag cannot be empty or already existing": {
        "it": "Il tag non può essere vuoto o già esistente"
    },
    "Confirm deletion": {"it": "Conferma eliminazione"},
    "Are you sure you want to delete this tag?": {
        "it": "Sei sicuro di voler eliminare questo tag?"
    },
    "Snapshots - Custom data": {"it": "Snapshot - Dati personalizzati"},
    "Add variable": {"it": "Aggiungi variabile"},
    "Add one or more custom variables to assign to snapshots": {
        "it": "Aggiungi una o più variabili personalizzate da assegnare agli snapshot"
    },
    "Enter the variable name": {"it": "Inserisci il nome della variabile"},
    "The variable cannot be empty or already existing": {
        "it": "La variabile non può essere vuota o già esistente"
    },
    "Are you sure you want to delete this variable?": {
        "it": "Sei sicuro di voler eliminare questa variabile?"
    },
    "Enable pre-installation backup": {"it": "Abilita backup pre-installazione"},
    "Back up the contents of existing local destination folders before installing the snapshot": {
        "it": (
            "Crea un backup del contenuto delle cartelle locali di destinazione già esistenti "
            "prima di installare lo snapshot."
        )
    },
    "Enable pre-edit backup": {"it": "Abilita backup pre-modifica"},
    "Back up the current snapshot version stored in the catalogue before editing or updating it": {
        "it": (
            "Salva una copia della versione dello snapshot archiviata nel catalogo prima "
            "di modificarlo o aggiornarlo."
        )
    },
    "Enable pre-deletion backup": {"it": "Abilita backup pre-eliminazione"},
    "Back up the current snapshot version stored in the catalogue before deleting it": {
        "it": (
            "Salva una copia della versione dello snapshot archiviata nel catalogo prima "
            "di eliminarlo."
        )
    },
    "Clear attached folders before installation": {
        "it": "Cancella cartelle allegate prima dell'installazione"
    },
    "Before installing a configuration, clear the local attached folders (on this PC)": {
        "it": (
            "Prima di installare una configurazione, cancella le cartelle allegate locali "
            "(presenti su questo pc)"
        )
    },
    "Snapshots": {"it": "Snapshot"},
    "Starred folders": {"it": "Cartelle preferite"},
    "Add one or more starred folders": {"it": "Aggiungi una o più cartelle preferite"},
    "Select folder": {"it": "Seleziona cartella"},
    "Starred files": {"it": "File preferiti"},
    "Add file": {"it": "Aggiungi file"},
    "Add one or more starred files": {"it": "Aggiungi uno o più file preferiti"},
    "Select file": {"it": "Seleziona file"},
    "All Files (*.*)": {"it": "Tutti i file (*.*)"},
    "All Files (*)": {"it": "Tutti i file (*)"},
    "Starred executables": {"it": "Eseguibili preferiti"},
    "Choose an executable": {"it": "Scegli un eseguibile"},
    "Add executable files to your favorites.": {
        "it": "Aggiungi file eseguibili ai tuoi preferiti."
    },
    "Add one or more starred executables to monitor on the home screen": {
        "it": "Aggiungi uno o più file preferiti da monitorare nella home"
    },
    "Select executable": {"it": "Seleziona eseguibile"},
    "Executable Files (*.exe);;All Files (*.*)": {
        "it": "File eseguibili (*.exe);;Tutti i file (*.*)"
    },
    "Starred services": {"it": "Servizi preferiti"},
    "Add service": {"it": "Aggiungi servizio"},
    (
        "Save a Windows service name, a macOS launchd label, or a Linux systemd unit as a favorite."
    ): {
        "it": (
            "Salva nei preferiti un nome di servizio Windows, un'etichetta launchd di macOS "
            "o un'unità systemd di Linux."
        )
    },
    "Enter a service name or identifier": {
        "it": "Inserisci il nome o l'identificatore del servizio"
    },
    "Use the service identifier for this operating system.": {
        "it": "Usa l'identificatore del servizio previsto da questo sistema operativo."
    },
    "Add one or more Windows services to monitor on the home screen": {
        "it": "Aggiungi uno o più servizi di Windows da monitorare nella home"
    },
    "Enter the Windows service name (e.g. Spooler)": {
        "it": "Inserisci il nome del servizio di Windows (es. Spooler)"
    },
    "The service name cannot be empty or already existing": {
        "it": "Il nome del servizio non può essere vuoto o già esistente"
    },
    "Are you sure you want to delete this service?": {
        "it": "Sei sicuro di voler eliminare questo servizio?"
    },
    "Favorites": {"it": "Preferiti"},
    "Open Folder": {"it": "Apri Cartella"},
    "Working folder of {name}": {"it": "Cartella di lavoro di {name}"},
    "Clear backups": {"it": "Cancella backup"},
    "Clear Backups of {name}": {"it": "Cancella Backup di {name}"},
    "This operation will delete all backup files created by the application.": {
        "it": "Questa operazione eliminerà tutti i file di backup creati dall'applicazione."
    },
    "Application theme": {"it": "Tema dell'applicazione"},
    "Select the application theme": {"it": "Seleziona il tema dell'applicazione"},
    "Interface scale": {"it": "Scala dell'interfaccia"},
    "Use system display scaling or apply an additional scale to Snappy. Changes require restart.": {
        "it": (
            "Usa la scala dello schermo oppure applica un fattore aggiuntivo a Snappy. "
            "La modifica richiede il riavvio."
        )
    },
    "System": {"it": "Sistema"},
    "Compress application logs": {"it": "Comprimi i log dell'applicazione"},
    "Compress rotated daily logs into ZIP archives. Changes apply at next startup.": {
        "it": (
            "Comprimi in archivi ZIP i log giornalieri ruotati. La modifica si applica al "
            "prossimo avvio."
        )
    },
    "Log retention days": {"it": "Conservazione dei log (giorni)"},
    "Log retention": {"it": "Conservazione dei log"},
    "Choose how many days to keep application logs. Changes apply at next startup.": {
        "it": (
            "Scegli per quanti giorni conservare i log dell'applicazione. La modifica si "
            "applica al prossimo avvio."
        )
    },
    "1 day": {"it": "1 giorno"},
    "{days} days": {"it": "{days} giorni"},
    "Auto": {"it": "Automatico"},
    "Light": {"it": "Chiaro"},
    "Dark": {"it": "Scuro"},
    "Application": {"it": "Applicazione"},
    "Information": {"it": "Informazioni"},
    "About {name}": {"it": "Informazioni su {name}"},
    "Select the catalogue folder": {"it": "Seleziona la cartella del catalogo"},
    "The catalogue path could not be changed: {error}": {
        "it": "Impossibile modificare il percorso del catalogo: {error}"
    },
    "Backup folder cleanup": {"it": "Pulizia cartella di backup"},
    (
        "Are you sure you want to delete all backups created by the application? Other files "
        "in the folder will be preserved."
    ): {
        "it": (
            "Vuoi eliminare tutti i backup creati dall'applicazione? Gli altri file presenti "
            "nella cartella verranno conservati."
        )
    },
    "An error occurred while cleaning the backup folder: {error}": {
        "it": "Si è verificato un errore durante la pulizia della cartella di backup: {error}"
    },
    "Dashboard Update": {"it": "Aggiornamento Dashboard"},
    "Dashboard data update": {"it": "Aggiornamento dati della dashboard"},
    "Retrieving Monitored Software": {"it": "Recupero Software Monitorati"},
    "Retrieving saved snapshots": {"it": "Recupero snapshot salvati"},
    "Updating, please wait": {"it": "Aggiornamento in corso, attendere"},
    "Language": {"it": "Lingua"},
    "Select the application language": {"it": "Seleziona la lingua dell'applicazione"},
    "English": {"it": "Inglese"},
    "Italian": {"it": "Italiano"},
    "Restart required": {"it": "Riavvio necessario"},
    "Log settings will take effect the next time you start the application.": {
        "it": "Le impostazioni dei log saranno applicate al prossimo avvio dell'applicazione."
    },
    "The application needs to restart to apply the changes. Restart now?": {
        "it": "L'applicazione deve essere riavviata per applicare le modifiche. Riavviare ora?"
    },
    "Restart queued": {"it": "Riavvio in attesa"},
    "The application will restart when current operations finish.": {
        "it": "L’applicazione verrà riavviata al termine delle operazioni in corso."
    },
    "The application entry point is unavailable.": {
        "it": "Il punto di avvio dell’applicazione non è disponibile."
    },
    "Qt did not start the process.": {"it": "Qt non ha avviato il processo."},
    "The new application process could not be started: {error}": {
        "it": "Impossibile avviare il nuovo processo dell’applicazione: {error}"
    },
    "Backups": {"it": "Backup"},
    "File Name": {"it": "Nome file"},
    "Snapshot ID": {"it": "ID Snapshot"},
    "Backup Type": {"it": "Tipo Backup"},
    "Created At": {"it": "Data creazione"},
    "Total backups: {count}": {"it": "Totale backup: {count}"},
    "Open in Finder": {"it": "Apri nel Finder"},
    "Restore": {"it": "Ripristina"},
    "Confirm Restore": {"it": "Conferma ripristino"},
    "Are you sure you want to restore this backup? This will overwrite current data.": {
        "it": (
            "Sei sicuro di voler ripristinare questo backup? I dati attuali verranno sovrascritti."
        )
    },
    "An error occurred during restore: {error}": {
        "it": "Si è verificato un errore durante il ripristino: {error}"
    },
    "Restore backup": {"it": "Ripristina backup"},
    "Restoring backup": {"it": "Ripristino backup in corso"},
    "Backup restored": {"it": "Backup ripristinato"},
    "The backup has been restored successfully.": {
        "it": "Il backup è stato ripristinato correttamente."
    },
    "Confirm Delete": {"it": "Conferma eliminazione"},
    "Are you sure you want to delete this backup? This action cannot be undone.": {
        "it": "Sei sicuro di voler eliminare questo backup? L'azione non può essere annullata."
    },
    "Delete backup": {"it": "Elimina backup"},
    "Deleting backup": {"it": "Eliminazione backup in corso"},
    "Backup deleted": {"it": "Backup eliminato"},
    "The backup has been deleted successfully.": {
        "it": "Il backup è stato eliminato correttamente."
    },
    "An error occurred during deletion: {error}": {
        "it": "Si è verificato un errore durante l'eliminazione: {error}"
    },
    "Backup path": {"it": "Percorso backup"},
    "Clean backups": {"it": "Pulisci backup"},
    "Cleaning backup folder": {"it": "Pulizia cartella backup in corso"},
    "Backups cleaned": {"it": "Backup eliminati"},
    "All application-managed backups were deleted successfully.": {
        "it": "Tutti i backup gestiti dall’applicazione sono stati eliminati correttamente."
    },
    "Select the backup folder": {"it": "Seleziona la cartella di backup"},
    "Backup Count": {"it": "Numero Backup"},
    "Catalogue Path": {"it": "Percorso Catalogo"},
    "Latest Snapshot": {"it": "Snapshot più Recente"},
    "Oldest Snapshot": {"it": "Snapshot più Vecchio"},
    "Average Snap Size": {"it": "Dimensione Media Snapshot"},
    "Catalogue Error": {"it": "Errore Catalogo"},
    (
        "The catalogue path is not reachable or does not exist:\n{path}\n\nDo you want to use the "
        "default catalogue or close the program?"
    ): {
        "it": (
            "Il percorso del catalogo non è raggiungibile o non esiste:\n{path}\n\nVuoi usare il "
            "catalogo di default o chiudere il programma?"
        )
    },
    "Use default catalogue": {"it": "Usa catalogo di default"},
    "A complete guide to every screen and workflow in Snappy.": {
        "it": "Una guida completa a ogni schermata e funzionalità di Snappy."
    },
    "Overview of your application statistics and quick data.": {
        "it": "Panoramica delle statistiche dell'applicazione e dati rapidi."
    },
    "Manage all your snapshots, import new ones, or install them.": {
        "it": "Gestisci tutti i tuoi snapshot, importane di nuovi o installali."
    },
    "Search through the content and files of your snapshots.": {
        "it": "Cerca tra i contenuti e i file dei tuoi snapshot."
    },
    "View a detailed log of all your actions in the application.": {
        "it": "Visualizza un registro dettagliato di tutte le tue azioni nell'applicazione."
    },
    "Manage and restore automatic backups generated by the application.": {
        "it": "Gestisci e ripristina i backup automatici generati dall'applicazione."
    },
    "Configure the application preferences and default behaviors.": {
        "it": "Configura le preferenze dell'applicazione e i comportamenti di default."
    },
    "Shows the total number of snapshots in the catalogue.": {
        "it": "Mostra il numero totale di snapshot nel catalogo."
    },
    "Shows the combined size of all snapshots.": {
        "it": "Mostra la dimensione totale di tutti gli snapshot."
    },
    "Shows the total number of files across all snapshots.": {
        "it": "Mostra il numero totale di file in tutti gli snapshot."
    },
    "Shows the total number of folders across all snapshots.": {
        "it": "Mostra il numero totale di cartelle in tutti gli snapshot."
    },
    "Displays the largest file found in the catalogue.": {
        "it": "Mostra il file più grande trovato nel catalogo."
    },
    "Shows the number of ZIP archives in the configured backup folder.": {
        "it": "Mostra il numero di archivi ZIP nella cartella dei backup configurata."
    },
    "Displays the date of the most recently created snapshot.": {
        "it": "Mostra la data dello snapshot creato più di recente."
    },
    "Displays the date of the oldest snapshot in the catalogue.": {
        "it": "Mostra la data dello snapshot più vecchio nel catalogo."
    },
    "Shows the average size of a snapshot.": {"it": "Mostra la dimensione media di uno snapshot."},
    "Displays the current location of the catalogue folder.": {
        "it": "Mostra la posizione corrente della cartella del catalogo."
    },
    "Select the main catalogue directory for configurations": {
        "it": "Seleziona la directory principale del catalogo per le configurazioni"
    },
    "Manage the tags available for your configurations": {
        "it": "Gestisci i tag disponibili per le tue configurazioni"
    },
    "Define custom variables to be used within snapshots": {
        "it": "Definisci variabili personalizzate da utilizzare all'interno degli snapshot"
    },
    "Automatically clean up local folders attached to a snapshot before installing it": {
        "it": (
            "Pulisci automaticamente le cartelle locali allegate a uno snapshot prima di "
            "installarlo"
        )
    },
    "Choose the directory where your backups will be saved": {
        "it": "Scegli la directory in cui verranno salvati i tuoi backup"
    },
    "Enable or disable automatic backup before installing a configuration": {
        "it": "Abilita o disabilita il backup automatico prima di installare una configurazione"
    },
    "Enable or disable automatic backup before editing a configuration": {
        "it": "Abilita o disabilita il backup automatico prima di modificare una configurazione"
    },
    "Enable or disable automatic backup before deleting a configuration": {
        "it": "Abilita o disabilita il backup automatico prima di eliminare una configurazione"
    },
    "Move deleted backups to Trash": {"it": "Sposta i backup eliminati nel Cestino"},
    (
        "Send deleted backup archives to the system Trash so they can be recovered. "
        "Turn off to delete them permanently."
    ): {
        "it": (
            "Sposta gli archivi di backup eliminati nel Cestino di sistema per poterli "
            "recuperare. Disattiva per eliminarli definitivamente."
        )
    },
    "Use the system Trash for deleted backup archives; turn off to permanently delete them.": {
        "it": (
            "Usa il Cestino di sistema per i backup eliminati; "
            "disattiva per eliminarli definitivamente."
        )
    },
    "Permanently delete all application backups to free up space": {
        "it": "Elimina definitivamente tutti i backup dell'applicazione per liberare spazio"
    },
    "Manage your favorite folders for quick access": {
        "it": "Gestisci le tue cartelle preferite per un accesso rapido"
    },
    "Manage your favorite files for quick access": {
        "it": "Gestisci i tuoi file preferiti per un accesso rapido"
    },
    "Manage your favorite executables to monitor their status": {
        "it": "Gestisci i tuoi eseguibili preferiti per monitorarne lo stato"
    },
    "Manage the Windows services you want to monitor": {
        "it": "Gestisci i servizi di Windows che desideri monitorare"
    },
    "Open the current working folder of the application": {
        "it": "Apri l'attuale cartella di lavoro dell'applicazione"
    },
    "Change the visual appearance of the application": {
        "it": "Cambia l'aspetto visivo dell'applicazione"
    },
    "Change the display language of the application": {
        "it": "Cambia la lingua di visualizzazione dell'applicazione"
    },
    "View information about the application version": {
        "it": "Visualizza informazioni sulla versione dell'applicazione"
    },
    "backup.opened.in.finder": {"en": "backup opened in finder", "it": "backup aperto nel finder"},
    "backup.restored": {"en": "backup restored", "it": "backup ripristinato"},
    "backup.deleted": {"en": "backup deleted", "it": "backup eliminato"},
    "settings.backup.path.changed": {
        "en": "backup path modified",
        "it": "percorso backup modificato",
    },
    "open": {"en": "open", "it": "apri"},
    "refresh": {"en": "refresh", "it": "aggiorna"},
    "Create configuration": {"it": "Crea configurazione"},
    "Create snapshot": {"it": "Crea snapshot"},
    "Creating configuration": {"it": "Creazione configurazione in corso"},
    "Modify configuration": {"it": "Modifica configurazione"},
    "This snapshot changed in another instance. Reopen it and try again.": {
        "it": "Questo snapshot è cambiato in un’altra istanza. Riaprilo e riprova."
    },
    "Modifying configuration": {"it": "Modifica configurazione in corso"},
    "Installing configuration": {"it": "Installazione configurazione in corso"},
    "Configuration installed": {"it": "Configurazione installata"},
    "The configuration has been installed successfully.": {
        "it": "La configurazione è stata installata con successo."
    },
    (
        "Are you sure you want to delete the selected configuration? This operation cannot be "
        "undone."
    ): {
        "it": (
            "Sei sicuro di voler eliminare la configurazione selezionata? Questa operazione "
            "non può essere annullata."
        )
    },
    "Deleting configuration": {"it": "Eliminazione configurazione in corso"},
    "Configuration deleted": {"it": "Configurazione eliminata"},
    "The configuration has been deleted successfully.": {
        "it": "La configurazione è stata eliminata con successo."
    },
    "Duplicating configuration": {"it": "Duplicazione configurazione in corso"},
    "Configuration duplicated": {"it": "Configurazione duplicata"},
    "The configuration has been duplicated successfully.": {
        "it": "La configurazione è stata duplicata con successo."
    },
    "Exporting snapshot": {"it": "Esportazione snapshot in corso"},
    "Exporting folders": {"it": "Esportazione cartelle in corso"},
    "Deleting folders": {"it": "Eliminazione cartelle in corso"},
    "Updating folders": {"it": "Aggiornamento cartelle in corso"},
    "Updating dashboard data...": {"it": "Aggiornamento dati della dashboard..."},
    "Could not create the default catalogue. {error}": {
        "it": "Impossibile creare il catalogo predefinito. {error}"
    },
    "Reload the new catalogue with F5 before starting operations.": {
        "it": "Ricarica il nuovo catalogo con F5 prima di avviare altre operazioni."
    },
    "Results for: {snapshot}": {"it": "Risultati per: {snapshot}"},
    "Line {number} — {preview}": {"it": "Riga {number} — {preview}"},
    "Text": {"it": "Testo"},
    "Regex": {"it": "Regex"},
    "Associated Directories": {"it": "Cartelle associate"},
    "Snapshot Directory": {"it": "Cartella snapshot"},
    "Track application events": {"it": "Traccia gli eventi dell'applicazione"},
    (
        "The History screen keeps a chronological record of important operations "
        "in Snappy, including snapshot and backup changes, exports, searches, "
        "script runs, and MCP access changes."
    ): {
        "it": (
            "La schermata Cronologia registra in ordine cronologico le operazioni importanti "
            "di Snappy, tra cui modifiche a snapshot e backup, esportazioni, ricerche, "
            "esecuzioni di script e modifiche agli accessi MCP."
        )
    },
    (
        "Snappy is a robust, locally hosted snapshot and configuration manager tailored for "
        "developers, system administrators, and power users.\n\nAt its core, Snappy allows you "
        "to capture the exact state of specific folders and files on your system. These "
        'captures—called "Snapshots"—are securely stored in your Catalogue. Once a snapshot is '
        "saved, you can freely experiment with your local files. If something goes wrong, or "
        'if you simply need to switch context to another project state, you can "Install" the '
        "snapshot to instantly restore your files exactly as they were.\n\nKey benefits "
        "include:\n• Rapid Context Switching: Move between different environments or branches "
        "of work without worrying about losing uncommitted local changes.\n• State "
        "Experimentation: Try out new setups, install unstable packages, or alter "
        "configurations with the peace of mind that a clean state is just a click away.\n• "
        "Centralized Organization: Use Tags and Custom Fields to categorize your setups. Never "
        "lose track of how a specific project was configured.\n• Built-in Safety: Snappy "
        "employs an automated backup system that protects your local data before it gets "
        "overwritten by a snapshot installation.\n\nWelcome to a safer, more organized workflow."
    ): {
        "it": (
            "Snappy è un gestore di snapshot e configurazioni robusto e ospitato localmente, "
            "pensato per sviluppatori, amministratori di sistema e utenti esperti.\n\nAlla base, "
            "Snappy ti consente di acquisire lo stato esatto di cartelle e file specifici sul "
            'tuo sistema. Queste acquisizioni — chiamate "Snapshot" — vengono salvate in modo '
            "sicuro nel tuo Catalogo. Una volta salvato uno snapshot, puoi sperimentare "
            "liberamente con i tuoi file locali. Se qualcosa va storto o se desideri "
            'semplicemente passare a un altro stato di progetto, puoi "Installare" lo snapshot '
            "per ripristinare istantaneamente i tuoi file esattamente come erano.\n\nI "
            "principali vantaggi includono:\n• Cambio di Contesto Rapido: Passa da un ambiente "
            "o ramo di lavoro all'altro senza preoccuparti di perdere modifiche locali non "
            "salvate.\n• Sperimentazione di Stati: Prova nuove configurazioni, installa "
            "pacchetti instabili o modifica impostazioni con la sicurezza che uno stato pulito "
            "è a portata di click.\n• Organizzazione Centralizzata: Usa Tag e Campi "
            "Personalizzati per categorizzare i tuoi setup. Non perdere mai traccia di come "
            "era configurato un progetto.\n• Sicurezza Integrata: Snappy impiega un sistema di "
            "backup automatico che protegge i tuoi dati locali prima che vengano sovrascritti "
            "dall'installazione di uno snapshot.\n\nBenvenuto in un flusso di lavoro più sicuro "
            "e organizzato."
        )
    },
    (
        "The Home screen acts as your high-level command center, providing a unified dashboard "
        "of your entire Snappy environment.\n\nThis screen is designed to give you an immediate "
        "understanding of your system's footprint. The metrics displayed are calculated in "
        "real-time by scanning your active Catalogue:\n\n• Total Snapshots: The absolute number "
        "of saved configurations currently managed by Snappy.\n• Total Storage Space: The "
        "physical disk space consumed by all your snapshots combined. This is crucial for "
        "managing your storage and deciding when to prune old data.\n• File & Folder Counts: A "
        "deep dive into the total number of individual files and directories archived across "
        "your entire catalogue.\n• Heaviest File: Identifies the single largest file stored in "
        "your snapshots, helping you track down large binaries, databases, or media files that "
        "might be bloating your backups.\n\nUse the Home screen to regularly audit your usage "
        "and ensure your snapshot catalogue remains healthy and performant."
    ): {
        "it": (
            "La schermata Home funge da centro di comando principale, fornendo una dashboard "
            "unificata dell'intero ambiente Snappy.\n\nQuesta schermata è progettata per darti "
            "una comprensione immediata dell'ingombro del sistema. Le metriche visualizzate "
            "vengono calcolate in tempo reale analizzando il Catalogo attivo:\n\n• Snapshot "
            "Totali: Il numero complessivo di configurazioni salvate attualmente gestite da "
            "Snappy.\n• Spazio di Archiviazione Totale: Lo spazio su disco fisico occupato da "
            "tutti i tuoi snapshot combinati. È fondamentale per gestire lo spazio e decidere "
            "quando eliminare i dati obsoleti.\n• Conteggio File e Cartelle: Un'analisi "
            "approfondita del numero totale di singoli file e directory archiviati nell'intero "
            "catalogo.\n• File più Pesante: Identifica il singolo file più grande salvato nei "
            "tuoi snapshot, aiutandoti a individuare binari pesanti, database o file "
            "multimediali che potrebbero appesantire i tuoi backup.\n\nUsa la schermata Home per "
            "monitorare regolarmente l'utilizzo e garantire che il catalogo snapshot rimanga "
            "efficiente e performante."
        )
    },
    (
        "The Catalogue is the beating heart of Snappy. It is where you browse, organize, and "
        "interact with all your saved snapshots.\n\nThe interface provides a powerful grid view "
        "of your configurations, sortable by Name, Author, Creation Date, Modification Date, "
        "and Size. You can use the search bar to filter snapshots instantly.\n\nRight-clicking "
        "any snapshot reveals a comprehensive context menu:\n• Install: Restores the snapshot's "
        "files back to their original local directories. You can configure Snappy to clear the "
        "target folders before installing to ensure a pristine state.\n• Update with local: "
        "Quickly updates the saved snapshot by pulling the latest changes from the associated "
        "local directories, without opening the full edit window.\n• Edit: Modify the "
        "snapshot's metadata (Name, Tags, Author, Description) or alter its contents.\n• "
        "Duplicate: Clones the snapshot entirely. Perfect for creating a base configuration "
        "and branching off different variations.\n• Search content: Opens the Search screen "
        "pre-filtered to scan only within this specific snapshot.\n• Open: Quickly open either "
        "the archived Snapshot folder or the original Associated local folders in your OS file "
        "explorer.\n• Export: Package the snapshot or its associated folders into a standalone "
        "`.zip` archive for sharing, archiving, or transferring to another machine.\n• Delete: "
        "Remove the snapshot entirely to free up space, or choose to delete only the installed "
        "local folders."
    ): {
        "it": (
            "Il Catalogo è il cuore pulsante di Snappy. È il luogo in cui puoi esplorare, "
            "organizzare e interagire con tutti i tuoi snapshot salvati.\n\nL'interfaccia offre "
            "una potente vista a tabella delle tue configurazioni, ordinabile per Nome, "
            "Autore, Data di creazione, Data di modifica e Dimensione. Puoi utilizzare la "
            "barra di ricerca per filtrare gli snapshot all'istante.\n\nFacendo clic con il "
            "tasto destro su uno snapshot viene visualizzato un menu contestuale completo:\n• "
            "Installa: Ripristina i file dello snapshot nelle loro cartelle locali originali. "
            "Puoi configurare Snappy per svuotare le cartelle di destinazione prima "
            "dell'installazione per garantire uno stato impeccabile.\n• Aggiorna con locali: "
            "Aggiorna rapidamente lo snapshot salvato recuperando le ultime modifiche dalle "
            "cartelle locali associate, senza dover aprire la finestra di modifica completa.\n• "
            "Modifica: Modifica i metadati dello snapshot (Nome, Tag, Autore, Descrizione) o "
            "varia i suoi contenuti.\n• Duplica: Clona completamente lo snapshot. Perfetto per "
            "creare una configurazione di base e diramare diverse varianti.\n• Cerca contenuto: "
            "Apre la schermata Cerca pre-filtrata per eseguire la scansione solo all'interno "
            "di questo snapshot specifico.\n• Apri: Apri rapidamente la cartella archiviata "
            "dello Snapshot o le Cartelle locali associate originali nel gestore file del tuo "
            "sistema operativo.\n• Esporta: Raggruppa lo snapshot o le sue cartelle associate "
            "in un archivio `.zip` autonomo per condividerlo, archiviarlo o trasferirlo su "
            "un'altra macchina.\n• Cancella: Rimuovi completamente lo snapshot per liberare "
            "spazio, oppure scegli di eliminare solo le cartelle locali installate."
        )
    },
    (
        "The Search screen is a powerful, integrated search engine that lets you peer inside "
        "your snapshots without having to install or extract them first.\n\nWhether you forgot "
        "which snapshot contains a specific code snippet, or you're looking for a lost "
        "configuration file, the Search tool can find it.\n\nSearch Capabilities:\n• Scope: By "
        "default, it searches across your entire Catalogue. You can also right-click a "
        "snapshot in the Catalogue to restrict the search to just that item.\n• Target Content "
        "vs. Target Names: Choose whether the search engine should look inside the actual text "
        "content of the files, or if it should only match against file and folder names.\n• "
        "Plain Text & Regex: Perform standard literal searches, or toggle Regular Expressions "
        "(Regex) for advanced pattern matching.\n• Extension Filters: Drastically speed up your "
        "searches and reduce noise by limiting the scan to specific file types (e.g., `.py`, "
        "`.json`, `.txt`).\n\nThe results pane provides rich context, showing the file path, "
        "matching line numbers and text previews. You can double-click a result to inspect it "
        "further."
    ): {
        "it": (
            "La schermata Cerca è un potente motore di ricerca integrato che ti consente di "
            "esaminare l'interno dei tuoi snapshot senza doverli prima installare o "
            "estrarre.\n\nSia che tu abbia dimenticato quale snapshot contenga uno specifico "
            "frammento di codice, sia che tu stia cercando un file di configurazione smarrito, "
            "lo strumento Cerca può trovarlo.\n\nFunzionalità di ricerca:\n• Ambito: Per "
            "impostazione predefinita, cerca nell'intero Catalogo. Puoi anche fare clic con il "
            "tasto destro su uno snapshot nel Catalogo per limitare la ricerca solo a "
            "quell'elemento.\n• Contenuto file vs Nome file: Scegli se il motore di ricerca "
            "deve cercare all'interno del contenuto testuale effettivo dei file, oppure "
            "trovare corrispondenze solo con i nomi di file e cartelle.\n• Testo semplice e "
            "Regex: Esegui ricerche letterali standard o attiva le Espressioni Regolari "
            "(Regex) per una ricerca avanzata basata su pattern.\n• Filtri estensione: "
            "Velocizza drasticamente le tue ricerche e riduci il rumore limitando la scansione "
            "a specifici tipi di file (ad es. `.py`, `.json`, `.txt`).\n\nIl pannello dei "
            "risultati fornisce un contesto ricco, mostrando il percorso del file, i numeri di "
            "riga e le anteprime del testo corrispondente. Puoi fare doppio clic su un "
            "risultato per esaminarlo ulteriormente."
        )
    },
    (
        "The Settings screen allows you to deeply customize Snappy to fit your specific needs "
        "and technical environment.\n\nKey Configuration Areas:\n• Catalogue Path: The absolute "
        "path on your system where all snapshots are physically stored. You can change this to "
        "a secondary drive or a synced cloud folder.\n• Organization: Define your globally "
        "available 'Tags' and 'Custom Fields' to standardize how you categorize snapshots.\n• "
        "Favorites: Register directories and files you use often for quick access throughout "
        "the app.\n• Safety & Backups: Toggle the automatic backup triggers (Before Install, "
        "Before Edit, Before Delete). You can also define the directory where these temporary "
        "safety backups are kept.\n• Installation Rules: Toggle 'Clear attached folders "
        "before installation'. When enabled, Snappy will completely wipe the target directory "
        "before copying the snapshot files, preventing stale files from lingering.\n• "
        "Appearance & Locale: Choose Auto, Light or Dark, and change the application language. "
        "(Note: Theme and language changes require an application restart)."
    ): {
        "it": (
            "La schermata Impostazioni ti consente di personalizzare a fondo Snappy per "
            "adattarlo alle tue esigenze specifiche e al tuo ambiente tecnico.\n\nAree di "
            "configurazione principali:\n• Percorso Catalogo: Il percorso assoluto sul tuo "
            "sistema in cui vengono salvati fisicamente tutti gli snapshot. Puoi impostare un "
            "disco secondario o una cartella cloud sincronizzata.\n• Organizzazione: Definisci "
            "i tuoi 'Tag' e 'Campi personalizzati' disponibili a livello globale per "
            "standardizzare il modo in cui categorizzi gli snapshot.\n• Preferiti: Registra le "
            "cartelle e i file usati più spesso per accedervi rapidamente dall'applicazione.\n• "
            "Sicurezza e Backup: Attiva i trigger di backup automatici (Prima "
            "dell'installazione, Prima della modifica, Prima dell'eliminazione). Puoi anche "
            "definire la directory in cui conservare questi backup di sicurezza temporanei.\n• "
            "Regole di installazione: Attiva 'Cancella cartelle allegate prima "
            "dell'installazione'. Quando abilitata, Snappy svuoterà completamente la directory "
            "di destinazione prima di copiare i file dello snapshot, evitando residui di file "
            "obsoleti.\n• Aspetto e Lingua: Scegli Automatico, Chiaro o Scuro e cambia la "
            "lingua dell'applicazione. (Nota: le modifiche a tema e lingua richiedono il "
            "riavvio dell'applicazione)."
        )
    },
    (
        "Snappy is designed to manipulate your local files, and with that power comes a strict "
        "commitment to data safety. The Backup system is your automated safety net.\n\nHow it "
        "Works:\nWhen you perform a destructive action, Snappy intercepts the command and "
        "automatically creates a temporary backup of the affected local files before "
        "proceeding.\n\nTrigger Events (Configurable in Settings):\n• Pre-Install: Before a "
        "snapshot overwrites your local files, the current local state is archived.\n• Pre-Edit "
        "/ Pre-Update: Before modifying an existing snapshot, its previous state is backed "
        "up.\n• Pre-Delete: Before permanently erasing a snapshot from the catalogue, a final "
        "backup is made.\n\nManaging Backups:\nThese backups consume disk space. From the Backup "
        "screen, you can review all currently held safety backups. Once you are confident that "
        "your recent operations were successful and you no longer need to revert, you can "
        "safely clear the backup storage to reclaim disk space."
    ): {
        "it": (
            "Snappy è progettato per gestire i tuoi file locali, e con tale facoltà assume un "
            "impegno rigoroso per la sicurezza dei dati. Il sistema di Backup è la tua rete di "
            "salvataggio automatizzata.\n\nCome funziona:\nQuando esegui un'azione distruttiva, "
            "Snappy intercetta il comando e crea automaticamente un backup temporaneo dei file "
            "locali interessati prima di procedere.\n\nEventi di trigger (configurabili nelle "
            "Impostazioni):\n• Pre-installazione: Prima che uno snapshot sovrascriva i file "
            "locali, lo stato locale corrente viene archiviato.\n• Pre-modifica / "
            "Pre-aggiornamento: Prima di modificare uno snapshot esistente, viene eseguito il "
            "backup del suo stato precedente.\n• Pre-eliminazione: Prima di cancellare "
            "definitivamente uno snapshot dal catalogo, viene effettuato un backup "
            "finale.\n\nGestione dei backup:\nQuesti backup occupano spazio su disco. Dalla "
            "schermata Backups puoi verificare tutti i backup di sicurezza attualmente "
            "conservati. Una volta accertato che le operazioni recenti sono andate a buon fine "
            "e non è necessario ripristinare, puoi cancellare i backup in tutta sicurezza per "
            "recuperare spazio su disco."
        )
    },
    (
        "Snappy monitors its internal state, but sometimes changes happen externally. If you "
        "manually edit files inside the Catalogue directory using your OS explorer, or if you "
        "sync the folder via cloud storage, Snappy needs to rescan the data.\n\nThe Global "
        "Refresh (F5):\nAt any point, from any screen, you can press the 'F5' key on your "
        "keyboard.\n\nWhat happens during a refresh:\n1. The entire application interface will "
        "temporarily lock and display 'Updating...' indicators.\n2. Snappy will rescan your "
        "Catalogue path, recalculating file sizes, validating snapshot metadata, and "
        "discovering any new or deleted folders.\n3. Once the scan is complete, all dashboards, "
        "tables, and search indexes are repopulated with the fresh data.\n\nIt is highly "
        "recommended to perform a refresh if you believe external programs have modified your "
        "snapshot files."
    ): {
        "it": (
            "Snappy monitora il proprio stato interno, ma a volte le modifiche avvengono "
            "all'esterno. Se modifichi manualmente i file all'interno della directory del "
            "Catalogo tramite il gestore file del sistema operativo o sincronizzi la cartella "
            "via cloud, Snappy deve scansionare nuovamente i dati.\n\nL'aggiornamento globale "
            "(F5):\nIn qualsiasi momento, da qualunque schermata, puoi premere il tasto 'F5' "
            "sulla tastiera.\n\nCosa accade durante un aggiornamento:\n1. L'intera interfaccia "
            "dell'applicazione si bloccherà temporaneamente mostrando gli indicatori "
            "'Aggiornamento in corso...'.\n2. Snappy riesaminerà il percorso del Catalogo, "
            "ricalcolando le dimensioni dei file, convalidando i metadati degli snapshot e "
            "rilevando nuove cartelle o cartelle eliminate.\n3. Al termine della scansione, "
            "tutte le dashboard, le tabelle e gli indici di ricerca verranno aggiornati con i "
            "dati più recenti.\n\nÈ fortemente consigliato eseguire un aggiornamento se ritieni "
            "che programmi esterni abbiano modificato i file dei tuoi snapshot."
        )
    },
    (
        "To maximize the value of Snappy, we recommend adopting the following structured "
        "workflow:\n\n1. Setup & Environment\nStart in the Settings screen. Define a robust "
        "Catalogue path (preferably on a fast drive). Set up your standard 'Tags' (e.g., "
        "'Production', 'Testing', 'Broken') so you don't have to type them manually every "
        "time.\n\n2. Capture Base States\nOnce your local project is working perfectly, open the "
        "Catalogue and choose 'Create snapshot'. Give it a descriptive name and tag it as "
        "'Base' or 'Stable'. This is your anchor.\n\n3. Branching and Experimentation\nWhen you "
        "need to test a risky change, 'Duplicate' your base snapshot in the Catalogue. Install "
        "the duplicate. You can now break things locally. If it fails, simply re-install the "
        "'Stable' snapshot to instantly revert. If it succeeds, use 'Update with local' to "
        "save the new successful state.\n\n4. Auditing and Maintenance\nPeriodically check the "
        "Home screen to monitor your storage usage. Visit the Backup screen to clear out old "
        "safety backups, and delete obsolete snapshots from the Catalogue to keep your "
        "environment lean and fast."
    ): {
        "it": (
            "Per ottenere il massimo valore da Snappy, ti consigliamo di adottare il seguente "
            "flusso di lavoro strutturato:\n\n1. Setup e Ambiente\nInizia nella schermata "
            "Impostazioni. Definisci un percorso solido per il Catalogo (preferibilmente su "
            "un'unità veloce). Configura i tuoi 'Tag' standard (ad es. 'Produzione', "
            "'Testing', 'Bozza') in modo da non doverli digitare ogni volta.\n\n2. Cattura degli "
            "Stati Base\nUna volta che il tuo progetto locale funziona alla perfezione, apri il "
            "Catalogo e seleziona 'Crea configurazione'. Assegna un nome descrittivo e il tag "
            "'Base' o 'Stabile'. Questo sarà il tuo punto fermo.\n\n3. Diramazioni e "
            "Sperimentazione\nQuando devi testare una modifica rischiosa, 'Duplica' il tuo "
            "snapshot di base nel Catalogo. Installa il duplicato. Ora puoi apportare "
            "modifiche locali liberamente. Se fallisce, reinstalla semplicemente lo snapshot "
            "'Stabile' per tornare indietro istantaneamente. Se ha successo, usa 'Aggiorna con "
            "locali' per salvare il nuovo stato.\n\n4. Revisione e Manutenzione\nControlla "
            "periodicamente la schermata Home per monitorare l'utilizzo dello spazio. Visita "
            "la schermata Backup per ripulire i vecchi backup di sicurezza ed elimina gli "
            "snapshot obsoleti dal Catalogo per mantenere il tuo ambiente leggero e reattivo."
        )
    },
    "Choose a snapshot.": {"it": "Scegli uno snapshot."},
    "Insert": {"it": "Inserisci"},
    "Local folder · {path}": {"it": "Cartella locale · {path}"},
    "MCP": {"it": "MCP"},
    "No local folder is configured for this snapshot folder.": {
        "it": "Nessuna cartella locale è configurata per questa cartella dello snapshot."
    },
    "Open folder": {"it": "Apri cartella"},
    "Remote share · {filesystem} · {source}\n{path}\nUUID {catalogue_id}": {
        "it": "Condivisione remota · {filesystem} · {source}\n{path}\nUUID {catalogue_id}"
    },
    "Replace": {"it": "Sostituisci"},
    "Script running": {"it": "Script in esecuzione"},
    "Shell": {"it": "Shell"},
    (
        "Snappy has no confirmed installation record for this snapshot on this computer. "
        "Install it once before removing installed folders."
    ): {
        "it": (
            "Snappy non ha alcun registro di installazione confermato per questo snapshot su "
            "questo computer. Installalo almeno una volta prima di rimuovere le cartelle "
            "installate."
        )
    },
    (
        "Snappy kept the saved catalogue selection.\n\nExpected share: {filesystem} · "
        "{source}\nCatalogue folder: {path}\nCatalogue UUID: {catalogue_id}\n\n{error}\n\n"
        "Mount or correct the expected share, then retry."
    ): {
        "it": (
            "Snappy ha mantenuto la selezione del catalogo salvata.\n\n"
            "Condivisione attesa: {filesystem} · {source}\n"
            "Cartella del catalogo: {path}\n"
            "UUID del catalogo: {catalogue_id}\n\n"
            "{error}\n\n"
            "Monta o correggi la condivisione attesa, poi riprova."
        )
    },
    "The backup folder changed. Review the backup again.": {
        "it": "La cartella dei backup è cambiata. Rivedi nuovamente il backup."
    },
    (
        "The local catalogue could not be opened:\n{path}\n\n{error}\n\n"
        "Do you want to use the default catalogue or close the program?"
    ): {
        "it": (
            "Impossibile aprire il catalogo locale:\n{path}\n\n{error}\n\n"
            "Vuoi usare il catalogo predefinito o chiudere il programma?"
        )
    },
    (
        "The local folders differ from the backup. Deletion was cancelled and the folders "
        "were left in place. {error}"
    ): {
        "it": (
            "Le cartelle locali differiscono dal backup. L’eliminazione è stata annullata "
            "e le cartelle sono state lasciate al loro posto. {error}"
        )
    },
    "The snapshot changed. Reload it and review the backup again.": {
        "it": "Lo snapshot è cambiato. Ricaricalo e rivedi nuovamente il backup."
    },
    "Timeout": {"it": "Timeout"},
    "OK": {"it": "OK"},
    "Version {version}": {"it": "Versione {version}"},
    "Command Prompt": {"it": "Prompt dei comandi"},
    "File differences — {path}": {"it": "Differenze del file — {path}"},
    "N/A": {"it": "N/D"},
    "Search in {name}": {"it": "Ricerca in {name}"},
    "Searching snapshot contents": {"it": "Ricerca nei contenuti dello snapshot"},
    "Invalid extension filters": {"it": "Filtri estensione non validi"},
    "Invalid case-insensitive search setting": {
        "it": "Impostazione ricerca senza distinzione maiuscole/minuscole non valida"
    },
    "Invalid whole-word search setting": {"it": "Impostazione ricerca parole intere non valida"},
    "Invalid snapshot selection": {"it": "Selezione snapshot non valida"},
    "Cannot clear search history while a search is running.": {
        "it": "Impossibile cancellare la cronologia delle ricerche mentre è in corso una ricerca."
    },
}


def set_language(lang: str):
    """Set the current language ('en' or 'it')."""
    global _current_language
    _current_language = lang


def get_language() -> str:
    """Get the current language code."""
    return _current_language


def tr(key: str, **kwargs) -> str:
    """
    Translate a key to the current language.
    English is the default (the key itself is the English text),
    unless an explicit translation for the language is defined in _translations.
    Supports format placeholders: tr("Hello {name}", name="World")
    """
    entry = _translations.get(key)
    if entry and _current_language in entry:
        text = entry[_current_language]
    else:
        text = key

    if kwargs:
        try:
            text = text.format(**kwargs)
        except (KeyError, IndexError):
            pass
    return text


def init_language():
    """Initialize language from saved settings."""
    lang = app.app_settings.get(app.AppSettings.language)
    set_language(lang)
