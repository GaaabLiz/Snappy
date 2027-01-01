# Importare ed esportare definizioni di script

Le definizioni degli script si possono scambiare separatamente dai file degli snapshot. Il flusso di esportazione prepara gli elementi selezionati, segnala le dipendenze e permette di decidere se includere i valori precedenti delle variabili.

1. Apri il gestore delle definizioni dalla pagina **Script**.
2. Seleziona la definizione di script, comando o variabile da esportare.
3. Controlla nel dialogo le dipendenze e le opzioni dei valori.
4. Salva il file di definizione in una posizione riconoscibile.
5. Nell'altra installazione Snappy usa il comando di importazione e verifica conflitti o dipendenze mancanti prima di applicarlo.

I valori delle variabili possono contenere percorsi locali o informazioni specifiche del progetto. Escludi i valori precedenti se non devono essere condivisi. Le definizioni importate non trasferiscono file locali, shell, eseguibili, cataloghi o repository: configura queste risorse sul computer di destinazione.

Prima di sostituire una definizione in uso, conserva una copia della versione precedente. Se l'importazione segnala un conflitto di revisione o dipendenze, controlla la definizione indicata e risolvi il conflitto nel gestore invece di ripetere l'importazione senza modifiche.
