# Installare uno snapshot

L'installazione copia il contenuto acquisito nelle cartelle locali associate. Può sostituire file locali e, se configurato, svuotare le cartelle di destinazione prima della copia.

> [!WARNING]
> Controlla tutte le destinazioni associate prima di avviare l'operazione. Conserva altrove una copia del lavoro locale importante. Il backup prima dell'installazione è configurabile e non sostituisce il controllo della destinazione.

## Procedura

1. In **Catalogo**, seleziona lo snapshot corretto e scegli **Installa**.
2. Controlla identità dello snapshot e cartelle di destinazione nella procedura di conferma.
3. Verifica l'impostazione **Cancella cartelle allegate prima dell'installazione**. Se attiva, il contenuto delle destinazioni viene eliminato prima di copiare i file acquisiti.
4. Conferma l'operazione e controlla l'avanzamento.
5. Al termine, verifica le cartelle locali e lo stato di installazione dello snapshot.

Snappy può usare la strategia di copia **Standard** o **Verificata**. La copia verificata riprova se la sorgente cambia durante il trasferimento. La modalità dei metadati stabilisce se mantenere metadati di base o estesi, quando supportati. Le opzioni si trovano in **Impostazioni → Snapshot**.

Se una destinazione manca o non è accessibile, correggi l'associazione o i permessi e riprova. In caso di errore leggi il messaggio dell'operazione e il log. Un backup pre-installazione configurato può essere consultato in **Backup**.
