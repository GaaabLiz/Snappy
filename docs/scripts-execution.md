# Esecuzione degli script

Il motore della fase 4 è un servizio isolato: la pagina Scripts attuale continua
ad usare il proprio controller fino alla sostituzione prevista nella fase 7.
Le azioni sui file sono disponibili nel motore; l'integrazione con il catalogo
reale arriverà nella fase 6.

## Componenti

- `execution_snapshot.py` prepara un'esecuzione acquisendo una copia della
  definizione pubblicata, delle dipendenze, del trigger e del contesto. Le
  modifiche successive alla definizione non cambiano l'esecuzione già avviata.
- `execution_operation.py` traduce le azioni ordinate in un'Operation PylizLib,
  con un Task per azione. Ogni esecuzione e ogni nodo usano un identificativo
  proprio, anche quando due nodi hanno lo stesso nome.
- `execution_service.py` prepara cartella e storico in un worker, avvia le
  operazioni su un pool condiviso e pubblica il risultato fuori dal thread
  grafico. `stop(id)` riguarda soltanto l'esecuzione indicata; il segnale
  `stopping` permette all'interfaccia di mostrare «Arresto in corso» fino a
  `finished`. Gli errori di avvio e di storico hanno segnali distinti.
- `execution_shell.py` riusa ShellRunner PylizLib per profilo, timeout,
  encoding, processi e terminali interattivi. `terminal_manager.py` associa
  ogni finestra alla coppia esecuzione/nodo e permette di riaprire una sessione
  nascosta quando è scelta la modalità che la mantiene attiva.
- `execution_file_rules.py` applica le quattro trasformazioni: testo con una
  sola corrispondenza, regex con prima/tutte, chiave INI esistente e proprietà
  JSON esistente preservando tipo e formattazione circostante.
- `execution_file_target.py` risolve file locali e relativi alla cartella di
  lavoro, rifiutando collegamenti e percorsi fuori dalla cartella. Per uno
  snapshot richiede un servizio che mantenga l'accesso coordinato fino al termine
  della sostituzione; in assenza del servizio l'azione viene rifiutata.
- `execution_file_action.py` riusa la sostituzione di PylizLib, che controlla
  dimensione, codifica, identità, destinazioni protette e scritture concorrenti.
  Conserva una copia originale accanto al file e riporta il percorso nel risultato.
- `execution_publication.py` registra nello storico le identità prima dello
  scambio atomico. Dopo un'interruzione permette di distinguere una sostituzione
  pubblicata, non pubblicata o non accertabile, senza rieseguirla. Le copie di
  recupero non vengono eliminate automaticamente finché non sono state esaminate.
- `execution_history.py` conserva su SQLite la definizione acquisita, trigger,
  contesto, risultati, directory e riferimento ai log. Ogni esecuzione attiva
  mantiene un lock; al recupero solo i record senza lock diventano interrotti.
  Non vengono riavviate azioni: un nodo rimasto in corso ha esito esterno
  sconosciuto, perché Snappy non può verificare gli effetti di un comando CLI.
- `execution_maintenance.py` esegue recupero e pulizia in background.
  `execution_cleanup.py` rimuove solo directory gestite, scadute e riconosciute;
  occorre fornire una verifica che escluda i dati ancora necessari al recupero.
  `execution_log_retention.py` usa RunLogStore PylizLib per eliminare i log
  scaduti lasciando nello storico il riepilogo e l'anteprima dell'output.

## Integrazione e conservazione

Il chiamante deve passare al servizio e alla manutenzione i percorsi protetti
(cataloghi, checkout e altri dati applicativi), e avviare la manutenzione con
una verifica di sicurezza conservativa: lo stato di recupero sconosciuto non è
considerato sicuro. La directory predefinita è unica per esecuzione e viene
conservata inizialmente per 30 giorni dopo la conclusione; le directory scelte
dall'utente non vengono pulite. Dove Python non offre una rimozione resistente
agli attacchi tramite collegamenti, la pulizia segnala il motivo e conserva i
file. La conservazione dei log è indipendente; zero significa conservarli.

Le preferenze `script_execution_retention_days`, `script_log_retention_days` e
`script_terminal_close_behavior` sono disponibili nel modello delle
impostazioni. La nuova pagina e i relativi controlli saranno collegati nella
fase 7; non modificano il comportamento della pagina precedente.

## Porte dei comandi

La porta `output` trasferisce tutto lo stdout decodificato ai nodi collegati.
Per un comando interattivo trasferisce il flusso combinato del terminale.
L'anteprima dello storico ha un limite separato, mentre i log conservano gli
stream originali. Se un comando termina con un codice noto, `exit_code` lo
rende disponibile anche quando il nodo fallisce e lo script prosegue.
Timeout e annullamenti non producono un codice d'uscita sintetico.

## Esempi di storico

- Comando riuscito: esecuzione `succeeded`, nodo `completed`, dettaglio
  `Exit code: 0`, anteprima dell'output e identificativo dei log completi.
- Stop durante un comando: esecuzione `cancelled`; il nodo registra l'esito
  effettivamente noto e i successivi non avviati sono saltati.
- Processo terminato forzatamente: esecuzione `interrupted`; un nodo registrato
  come `running` resta tale per indicare che il suo effetto non è accertabile.

## Verifica

I test `test/unit/test_execution_*.py` coprono servizi, storico, pulizia,
concorrenza, Stop, timeout, sostituzioni di file e terminazione forzata; `test_terminal_manager.py`
verifica la riapertura del terminale. Le prove CLI e interattive automatizzate
sono state eseguite su macOS con shell POSIX e Qt offscreen. Non equivalgono a
una verifica manuale della finestra nativa né a prove su Windows o Linux.

## Catalogo condiviso

`catalogue_event_producers.py` acquisisce gli otto eventi: i dati necessari per
eliminazioni e duplicazioni vengono raccolti sotto lock, e la consegna avviene
solo dopo il successo e il rilascio. `event_dispatch.py` seleziona i trigger da
una sola versione delle definizioni; `event_delivery.py` prepara le esecuzioni
in un worker e le avvia sul thread Qt. Il passaggio della pagina attuale a
questi produttori è previsto nella fase 7: fino ad allora è attivo il ponte
precedente, senza una seconda consegna degli stessi eventi.

`catalogue_backup.py` esegue backup sotto lo stesso lock del catalogo, con
attesa annullabile. PylizLib assegna un'identità persistente allo snapshot
quando viene catturato un evento. Prima di un backup o una modifica associata,
il servizio la confronta sotto lock: una modifica dello stesso snapshot rimane
valida, un'identità mancante o diversa viene rifiutata. Tutti i client del
catalogo condiviso devono usare una versione della libreria che rispetti questo
protocollo; versioni precedenti non assicurano la stessa distinzione.

`catalogue_associations.py` risolve le cartelle sotto lock usando il mapping del
client o i percorsi effettivi dell'installazione. La pubblicazione del file
mantiene quel lock; `execution_deferred_publication.py` salva prima un registro
di recupero separato e lo trasferisce nello storico dopo il rilascio. In caso
di terminazione forzata la manutenzione riconosce le pubblicazioni accertabili
senza ripetere l'azione e conserva le copie di recupero.

Le prove di contesa tra processi e gli archivi sono state eseguite su filesystem
locale macOS. Una condivisione SMB o NFS reale con due client non era disponibile:
lock, interruzione della rete e durabilità su quella configurazione rimangono da
verificare separatamente sul server e con le opzioni di mount effettive.
