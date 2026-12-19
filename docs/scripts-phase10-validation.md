# Collaudo Scripts: fase 10 su macOS

Data: 19 dicembre 2026  
Piattaforma: macOS 27.0.1, arm64.  
Worktree: `feature/scripts-v2` in Snappy e PylizLib.

## Esito dei controlli eseguibili

- `bash run_all_tests.sh` in Snappy: **579 test unitari superati** e **17 test E2E superati**. Il runner ha eseguito i file E2E separatamente. È rimasto un avviso di deprecazione Qt nei test unitari e alcuni avvisi Qt nei test E2E; nessun test è fallito.
- Riproduzione isolata di `test_two_shells_stop_only_one`: **1 superato**. Un’esecuzione viene annullata e l’altra termina correttamente.
- `make lint`, `make format-check` e `make type-check` in Snappy: **superati**. La formattazione ha controllato 297 file. Il type-check include il sorgente del checkout PylizLib tramite il percorso di ricerca configurato.
- PylizLib `make lint` e `make format-check`: **superati**, 444 file formattati.
- Test PylizLib per runner Qt, lock, operazioni attive, feedback e recupero dei journal condivisi: **56 superati**. Due avvisi di deprecazione di `fork()` su macOS non hanno causato errori.
- Ty sui sei moduli PylizLib modificati dal ramo (`text_replacement`, Git, catalogo snapshot, sync, publication e snapshot identity): **superato**.
- Versione installata: **PylizLib 1.0.51**, che soddisfa il minimo `>=1.0.51` dichiarato da Snappy. L’ambiente corrente usa il checkout locale editabile.

## Controllo dell’interfaccia

Con un profilo temporaneo pulito è stata avviata l’app dalla sorgente. Sono state aperte la pagina Scripts, l’editor, il dialog dei nodi, la gestione comandi e il dialog delle dipendenze. È stato composto un draft con trigger manuale e comando di prova; il nodo incompleto è stato annullato, l’editor chiuso con **Scarta** e la lista è rimasta vuota. Nessuna definizione di prova è stata pubblicata.

I flussi di template, import/export, Git, eventi, script misti, terminali e rimozione/recupero sono coperti dalla suite automatizzata eseguita, inclusi i gruppi `test_script_*`, `test_repository_*`, `test_execution_*` e i test PylizLib sopra elencati. Il test visivo manuale non ha ripetuto ogni variante di questi flussi.

## Diagnostica globale PylizLib

Il target globale `make type-check` di PylizLib **non passa**: Ty segnala 160 diagnostici in più aree del pacchetto, fra cui import AI opzionali non installati (`torch`, `easyocr`, `nudenet`), API Qt dinamiche e altri moduli. I moduli PylizLib modificati dal ramo passano il controllo Ty mirato; il gate di tipizzazione Snappy passa includendo il checkout locale. Il problema del target globale resta visibile e non è stato mascherato.

## Verifiche da completare in ambienti disponibili

- `mount` non mostra filesystem SMB/NFS disponibili. Non è stato quindi possibile provare due client reali sul mount condiviso, le sue opzioni, la contesa manuale/script in entrambe le direzioni o una disconnessione durante la pubblicazione. I test su filesystem locale verificano la logica fra processi ma non certificano la semantica del server o del mount.
- Non sono stati collaudati Windows e Linux. Quando gli ambienti saranno disponibili, eseguire `bash run_all_tests.sh`, `make lint`, `make format-check`, `make type-check`, più le verifiche di shell, terminale (focus e input), Git e percorsi protetti specifiche della piattaforma.
- Non è stato verificato un ambiente d’installazione senza checkout PylizLib locale: il runtime attuale risolve il sorgente editabile. Per completare questa prova, creare un ambiente pulito senza quella sorgente, installare la dipendenza dichiarata da Snappy e verificare che la versione risolta sia almeno 1.0.51.
- La sessione grafica manuale ha coperto il flusso di creazione e annullamento sopra descritto; focus/input del terminale reale, arresto forzato dell’app con pubblicazione attiva e scadenza reale delle cartelle restano da ripetere manualmente o in un ambiente dedicato. Le relative aree hanno test automatizzati, ma questi passaggi non sono sostituiti da una prova manuale su infrastruttura reale.

Il collaudo automatizzato e i gate statici pertinenti a Snappy e ai moduli PylizLib coinvolti sono verdi su macOS locale. La matrice completa resta aperta per le verifiche di piattaforma e infrastruttura indicate sopra e per il target Ty globale PylizLib.
