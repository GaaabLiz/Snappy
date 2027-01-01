# Gestire gli script nell'area di lavoro

La pagina **Script** gestisce definizioni locali, comandi, trigger ed esecuzioni. Le definizioni sono conservate separatamente dai dati degli snapshot. Uno script descrive azioni che, a seconda dei nodi e delle impostazioni, possono modificare file, creare backup, installare snapshot o eseguire comandi shell.

## Creare o modificare uno script

1. Apri **Script** e crea uno script locale oppure selezionane uno esistente.
2. Assegna un nome riconoscibile e scegli icona e colore se disponibili.
3. Aggiungi un trigger e le azioni nell'editor visuale. Salva dopo aver controllato la configurazione dei nodi e i messaggi di validazione.
4. Usa **Play** per avviare un trigger manuale dopo aver controllato input e destinazioni.

I trigger automatici possono reagire agli eventi supportati di snapshot e backup. Possono essere limitati a tutti i cataloghi o a uno selezionato e filtrati per ID o tag. Un trigger automatico può partire senza una persona presente: controlla ogni effetto prima di abilitarlo.

## Opzioni dello script

Nel pannello dei dettagli dello script, **Nome script** è obbligatorio; **Descrizione** e **Note** sono facoltative. Usa la descrizione per indicare brevemente lo scopo dello script e le note per informazioni che devono restare nella definizione. In **Aspetto**, **Automatico** sceglie l'icona in base alla prima azione e il colore in base al trigger automatico. Puoi scegliere un'icona tra quelle nominate (Script, Avvio, Backup, Terminal, File, Folder, Impostazioni, Orologio e le altre icone Fluent nell'elenco) e un colore tra Automatico, Verde petrolio, Blu, Viola, Ambra, Verde, Rosa, Rosso, Indaco, Ciano, Ardesia, Arancione, Verde lime, Prugna e Marrone. L'anteprima mostra l'identità selezionata.

In **Esecuzione**, **Avvii automatici** è disattivato per impostazione predefinita. Attivalo solo dopo aver verificato trigger, filtri ed effetti; la disattivazione non impedisce l'avvio manuale con **Play**. **Cartella di lavoro** offre **Cartella automatica**, gestita separatamente per ogni esecuzione, oppure **Cartella manuale**, da scegliere con **Scegli cartella**. Il valore predefinito generale per gli script nuovi si trova in **Impostazioni → Script**. **Gestione degli errori** offre **Continua dopo un errore** e **Interrompi al primo errore**; quest'ultima è l'impostazione predefinita. Con un flusso che modifica dati, mantieni l'interruzione finché non hai verificato le azioni successive.

Per esempio, prova uno script che modifica file con **Avvii automatici** disattivato, **Cartella automatica** e **Interrompi al primo errore**. Avvia il trigger manuale con **Play**, controlla il risultato in **Cronologia** e abilita gli avvii automatici solo dopo aver verificato output e destinazioni.

Usa lo stato di esecuzione e **Cronologia** per esaminare l'esito. Se una definizione non è disponibile o non è valida, risolvi le dipendenze o gli errori indicati prima di eseguirla. Consulta la [guida all'editor e ai nodi](../script-editor/canvas-and-validation.md) e quella sull'[esecuzione](../execution/run-and-diagnose.md).
