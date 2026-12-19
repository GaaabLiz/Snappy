# Collaudo Scripts: fase 10 su macOS

Data: 19 dicembre 2026  
Piattaforma: macOS 27.0.1, arm64.  
Worktree: `feature/scripts-v2` in Snappy e PylizLib.

## Esito dei controlli eseguibili

- `bash run_all_tests.sh` in Snappy, ripetuto sullo stato corrente: **579 test unitari e 17 test E2E superati**. I test E2E sono stati eseguiti uno alla volta. Restano avvisi di deprecazione Qt; nessun test è fallito.
- Test mirati su terminali, input interattivo, isolamento fra due sessioni, arresto forzato durante la pubblicazione e pulizia/recupero: **14 superati**. Il test di arresto forza l’uscita del processo durante lo scambio atomico e verifica journal, cronologia e copia di recupero.
- `make lint`, `make format-check` e `make type-check` in Snappy: **superati**. La formattazione ha controllato 298 file.
- PylizLib `make lint` e `make format-check`: **superati**, 444 file formattati.
- Test PylizLib per runner Qt, lock, operazioni attive, feedback e recupero dei journal condivisi: **56 superati**. Due avvisi di deprecazione di `fork()` su macOS non hanno causato errori.
- Ty sui sei moduli PylizLib modificati dal ramo (`text_replacement`, Git, catalogo snapshot, sync, publication e snapshot identity): **superato**.
- La dipendenza PylizLib è stata costruita come wheel locale e installata in un virtualenv isolato senza checkout editabile. `PylizLib 1.0.51` è stato importato dal `site-packages` del virtualenv e soddisfa il minimo `>=1.0.51` dichiarato da Snappy. Questo verifica la wheel costruita dal worktree, non un pacchetto pubblicato su un indice remoto.

## Controllo dell’interfaccia

Con un profilo temporaneo pulito è stata avviata la fixture grafica di Snappy. Sono state aperte la pagina Scripts, l’editor, il dialog dei nodi, la gestione comandi e il dialog delle dipendenze. È stato composto un draft con trigger manuale e comando di prova; il nodo incompleto è stato annullato, l’editor chiuso con **Scarta** e la lista è rimasta vuota. Nessuna definizione di prova è stata pubblicata.

È stato collaudato anche il terminale interattivo: con due finestre terminale aperte contemporaneamente, è stato digitato `first-session` nella prima e `second-session` nella seconda. Le rispettive risposte visibili sono state `answer:first-session` e `answer:second-session`. La fixture si è chiusa al termine; il processo e le directory temporanee della fixture non erano più presenti.

Template, import/export, Git, eventi, script misti e rimozione/recupero sono coperti dalla suite automatizzata eseguita, inclusi i gruppi `test_script_*`, `test_repository_*` e `test_execution_*`. Il collaudo manuale non ha ripetuto ogni variante di questi flussi.

## Diagnostica globale PylizLib

Il target globale `make type-check` di PylizLib **non passa**: Ty segnala 160 diagnostici in più aree del pacchetto, fra cui import AI opzionali non installati (`torch`, `easyocr`, `nudenet`), API Qt dinamiche e altri moduli. I moduli PylizLib modificati dal ramo passano il controllo Ty mirato; il gate di tipizzazione Snappy passa includendo il checkout locale. Il problema del target globale resta visibile e non è stato mascherato.

## Verifiche che richiedono ambienti esterni

- `mount` non mostra filesystem SMB/NFS disponibili. Restano da provare due client reali sul mount condiviso, le opzioni effettive del mount, la contesa manuale/script in entrambe le direzioni e una disconnessione durante la pubblicazione. I test su filesystem locale verificano la logica fra processi, ma non certificano la semantica del server o del mount.
- Windows e Linux non sono stati collaudati. Servono host o macchine virtuali con ambiente desktop, Snappy e PylizLib installati, Git e le shell usate dagli script. Su ciascun sistema andranno eseguiti `bash run_all_tests.sh`, `make lint`, `make format-check`, `make type-check` e le verifiche di shell, focus/input terminale, Git, percorsi protetti e alias specifiche della piattaforma.
- L’installazione isolata da wheel locale è riuscita; per verificare la dipendenza distribuita serve un indice o un artifact repository raggiungibile che contenga PylizLib `>=1.0.51`, poi un ambiente pulito in cui Snappy installi la dipendenza dichiarata senza puntare al checkout.
- La scadenza delle cartelle è verificata dai test avanzando un orologio controllato oltre la soglia di conservazione; non è stato atteso il trascorrere di 30 giorni reali.

Il collaudo locale macOS per Snappy e per i moduli PylizLib interessati è verde. La fase 10 non è ancora completa come matrice di rilascio: rimangono le prove SMB/NFS, Windows/Linux, la risoluzione della dipendenza pubblicata e i 160 diagnostici del controllo Ty globale PylizLib.
