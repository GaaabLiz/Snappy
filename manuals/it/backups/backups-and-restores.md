# Creare, ripristinare e recuperare backup

La pagina **Backup** elenca gli archivi creati dalla directory di uno snapshot o dalle sue cartelle locali associate. La tabella permette di filtrare per snapshot o tipo e ordinare per data, nome file, ID snapshot, tipo o dimensione.

## Creare un backup manuale

1. Apri **Backup** e scegli **Crea backup**.
2. Seleziona uno snapshot, poi **Cartelle associate** o **Cartella snapshot**.
3. Attendi la creazione dell'archivio e verifica che compaia nella tabella.

Le opzioni di backup automatico si trovano in **Impostazioni → Backup**. Il backup pre-installazione protegge le destinazioni locali esistenti; quello pre-modifica salva lo snapshot prima della modifica; quello pre-aggiornamento può salvare sia lo snapshot sia le cartelle locali esistenti; quello pre-eliminazione salva lo snapshot prima di rimuoverlo. Controlla che la destinazione del backup abbia spazio sufficiente.

## Ripristinare o recuperare

1. Fai clic destro su un backup e scegli **Ripristina**.
2. Leggi l'anteprima dell'archivio e le destinazioni nella conferma. La finestra distingue quelle da creare da quelle da sostituire.
3. Procedi solo se snapshot e destinazione sono corretti.

Per un backup di cartelle associate, **Recupera in un'altra cartella** permette di scegliere una destinazione alternativa. È utile per controllare o recuperare dati senza scrivere nella posizione originale. Il backup della directory snapshot viene ripristinato nel catalogo; non ripristina una cartella locale.

**Apri nel Finder** apre la directory contenente il backup. **Cancella** rimuove l'archivio; l'impostazione Cestino stabilisce se spostarlo nel Cestino di sistema o eliminarlo definitivamente. **Cancella backup** nelle Impostazioni elimina tutti i file di backup dell'applicazione. Vedi la [risoluzione dei problemi di ripristino](../troubleshooting/troubleshoot.md).
