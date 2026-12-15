# Prova locale della pagina Scripts

Dalla radice del progetto avviare:

```sh
uv run --offline python test/manual/script_workspace_demo.py
```

La finestra usa un profilo e un catalogo temporanei. Alla chiusura i dati della
prova vengono eliminati; non vengono usati gli script o i cataloghi personali.
La fixture richiede una shell POSIX `sh`.

1. Selezionare **Mixed example** e premere **Play**. La lista delle esecuzioni
   mostra il risultato; il dettaglio contiene il comando e il registro.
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
