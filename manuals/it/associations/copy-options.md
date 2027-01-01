# Scegliere le opzioni di copia e dei metadati

Il comportamento di copia degli snapshot si configura in **Impostazioni → Snapshot → Avanzate**.

- **Strategia di copia · Standard** usa la normale procedura di copia sequenziale.
- **Strategia di copia · Verificata** riprova se la sorgente cambia durante la copia. Usala quando i file sorgente possono cambiare mentre Snappy li acquisisce.
- **Metadati da preservare · Di base** conserva i metadati di base supportati dalla copia.
- **Metadati da preservare · Estesi** conserva anche altri metadati del filesystem, se sistema e destinazione li supportano.
- **Cancella cartelle allegate prima dell'installazione** elimina il contenuto delle destinazioni prima di copiare lo snapshot. Verifica l'opzione prima di ogni installazione.
- **Concedi controllo completo a Everyone** è un'opzione di autorizzazione per Windows. Attivala solo quando vuoi applicare quel permesso sul computer.

Metadati e permessi disponibili dipendono dal filesystem e dal sistema operativo. Se una copia o installazione fallisce, controlla autorizzazioni e spazio libero sia nella sorgente sia nella destinazione, quindi leggi l'errore. Una copia completata non può preservare metadati che il filesystem di destinazione non supporta.
