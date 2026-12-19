# Prova locale della pagina Scripts

Dalla radice del progetto avviare:

```sh
uv run --offline python test/manual/script_workspace_demo.py
```

La finestra usa un profilo e un catalogo temporanei. Alla chiusura i dati della
prova vengono eliminati; non vengono usati gli script o i cataloghi personali.
La fixture richiede una shell POSIX `sh`.

1. Selezionare **Mixed example** e premere **Play**. La lista delle esecuzioni
   mostra il risultato; il dettaglio contiene il comando e il registro. Dopo il
   primo comando si apre un terminale interattivo: digitare `phase10-input` e
   premere Invio, poi verificare che la console riporti `answer:phase10-input`.
2. Premere **Simulate snapshot creation**: la creazione nel catalogo temporaneo
   genera un avvio automatico dello stesso script. Confrontare le due esecuzioni.
3. Modificare lo script, aggiungere o riordinare nodi e premere **Save**: la
   finestra rimane aperta. Modificare nuovamente e provare le scelte **Save**,
   **Discard** e **Cancel** nella richiesta di chiusura.
4. Per provare Stop mirato, modificare il comando della fixture con un'attesa,
   avviare due esecuzioni, selezionarne una e premere **Stop**. L'altra deve
   continuare. Finché sono attive, la finestra non permette la chiusura.

Questa fixture esercita la pagina in isolamento; non sostituisce una prova della
navigazione nella dashboard, della selezione di un catalogo reale o del recupero
dopo terminazione forzata. I test automatici utilizzano anch'essi dati temporanei.

## Prova del gestore repository

Per provare anche Git senza accedere a repository personali, creare un remoto
locale vuoto e avviare la stessa fixture con un'identità Git temporanea:

```sh
SNAPPY_TEST_REMOTE="$(mktemp -d)/remote.git"
git init --bare "$SNAPPY_TEST_REMOTE"
printf 'Remoto della prova: %s\n' "$SNAPPY_TEST_REMOTE"
GIT_AUTHOR_NAME='Snappy Test' GIT_AUTHOR_EMAIL='test@example.invalid' \
GIT_COMMITTER_NAME='Snappy Test' GIT_COMMITTER_EMAIL='test@example.invalid' \
uv run --offline python test/manual/script_workspace_demo.py
```

1. Aprire **Repositories**, scegliere **Create** e inserire nome, descrizione e
   percorso del remoto stampato dal comando. Selezionare il repository creato.
2. Aprire **Details**, aggiungere una variabile e un comando, quindi uno script
   template con avvio manuale e nodo comando. Salvare e riaprire i dettagli per
   controllare che le definizioni siano presenti separatamente.
3. Selezionare **Commit**, scegliere i file, inserire un messaggio e confermare.
   Eseguire **Push**, poi **Fetch** e **Pull**; verificare che terminino senza
   errori. Il primo push associa automaticamente il branch al remoto `origin`.
4. Modificare una definizione senza creare un altro commit. Con **Remove local
   copy**, controllare che l'anteprima elenchi le modifiche locali prima di
   confermare. Ripetere creando un altro checkout e scegliere **Disconnect**:
   i file restano sul disco fino alla chiusura della fixture.

La fixture elimina il profilo temporaneo alla chiusura. Il remoto creato con
`mktemp` rimane indipendente e può essere eliminato manualmente dopo la prova.
