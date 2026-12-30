# Esecuzione degli script

La pagina Scripts è integrata nel Dashboard. `DashboardController` crea
`ScriptController`, aggiunge il workspace alla navigazione e collega un solo
`CatalogueEventBridge` ai controller Catalogo e Backup. Il controller compone
archivio locale, storico, servizio di esecuzione, consegna degli eventi e
manutenzione. Gli eventi del catalogo vengono raccolti sotto lock e passano al
nuovo workspace, senza avviare il dispatcher precedente.

## Concorrenza e memoria

In **Impostazioni → Scripts** puoi modificare i limiti senza riavviare Snappy.

- **Thread di esecuzione degli script** regola i thread condivisi fra comandi e attività
  di preparazione e chiusura (4 di default). Le esecuzioni in attesa di input possono
  restare aperte senza occupare un thread.
- **Eventi automatici in parallelo** limita gli eventi in preparazione fino alla
  registrazione delle esecuzioni. Automatico usa il limite predefinito di Qt. Gli eventi
  in eccesso attendono in memoria in ordine di arrivo. Un evento può avviare più script.

Ridurre i limiti non interrompe le operazioni in corso. Per contenere i picchi di memoria
prova 2 thread di esecuzione e 1 evento alla volta.

La cronologia salva il primo frammento di output, poi aggiorna l'anteprima dopo almeno
500 ms al successivo frammento, al raggiungimento del limite e alla fine del comando.
I log completi restano indipendenti dall'anteprima.

## Componenti

- `snappy.controller.scripts.controller.ScriptController` assembla workspace e servizi nel Dashboard. All'avvio mantiene la pagina Scripts e la consegna automatica
  disabilitate finché il recupero iniziale non è terminato; poi ripete la
  manutenzione ogni ora e dopo i cambi alle preferenze di conservazione.
- `snappy.core.scripts.execution.preparation` prepara un'esecuzione acquisendo una copia della
  definizione pubblicata, delle dipendenze, del trigger e del contesto. Le
  modifiche successive alla definizione non cambiano l'esecuzione già avviata.
- `snappy.core.scripts.execution.dispatch` traduce le azioni ordinate in un'Operation PylizLib,
  con un Task per azione. Ogni esecuzione e ogni nodo usano un identificativo
  proprio, anche quando due nodi hanno lo stesso nome.
- `snappy.model.scripts.execution` prepara cartella e storico in un worker, avvia le
  operazioni su un pool condiviso e pubblica il risultato fuori dal thread
  grafico. `stop(id)` riguarda soltanto l'esecuzione indicata; il segnale
  `stopping` permette all'interfaccia di mostrare «Arresto in corso» fino a
  `finished`. Gli errori di avvio e di storico hanno segnali distinti.
- `snappy.core.scripts.actions.shell` riusa ShellRunner PylizLib per profilo, timeout,
  encoding, processi e terminali interattivi. `terminal_manager.py` associa
  ogni finestra alla coppia esecuzione/nodo e permette di riaprire una sessione
  nascosta quando è scelta la modalità che la mantiene attiva.
- `snappy.core.scripts.actions.file_rules` applica le quattro trasformazioni: testo con una
  sola corrispondenza, regex con prima/tutte, chiave INI esistente e proprietà
  JSON esistente preservando tipo e formattazione circostante.
- `snappy.core.scripts.actions.file_target` risolve file locali e relativi alla cartella di
  lavoro, rifiutando collegamenti e percorsi fuori dalla cartella. Per uno
  snapshot richiede un servizio che mantenga l'accesso coordinato fino al termine
  della sostituzione; in assenza del servizio l'azione viene rifiutata.
- `snappy.core.scripts.actions.files` riusa la sostituzione di PylizLib, che controlla
  dimensione, codifica, identità, destinazioni protette e scritture concorrenti.
  Conserva una copia originale accanto al file e riporta il percorso nel risultato.
- `snappy.core.scripts.recovery.publication` registra nello storico le identità prima dello
  scambio atomico. Dopo un'interruzione permette di distinguere una sostituzione
  pubblicata, non pubblicata o non accertabile, senza rieseguirla. L'esame
  dall'interfaccia marca una copia come esaminata ma non la elimina.
- `snappy.core.scripts.history.store` conserva su SQLite la definizione acquisita, trigger,
  contesto, risultati, directory e riferimento ai log. Ogni esecuzione attiva
  mantiene un lock; al recupero solo i record senza lock diventano interrotti.
  Il recupero non riavvia le azioni: un nodo registrato come in corso conserva
  un esito esterno sconosciuto, perché Snappy non può verificare gli effetti di
  un comando CLI.
- `snappy.core.scripts.recovery.maintenance` esegue recupero e pulizia in background.
  `snappy.core.scripts.recovery.cleanup` rimuove solo directory gestite, scadute e riconosciute;
  occorre fornire una verifica che escluda i dati ancora necessari al recupero.
  `snappy.core.scripts.history.retention` usa RunLogStore PylizLib per eliminare i log
  scaduti lasciando nello storico il riepilogo e l'anteprima dell'output.

## Integrazione e conservazione

`DashboardController` crea il runtime con il profilo locale dell'applicazione,
il catalogo selezionato, le shell e gli snapshot caricati. La pagina Scripts usa
il nuovo `ScriptWorkspaceController`; i controller Catalogo e Backup condividono
il bridge del runtime. La manutenzione iniziale recupera le esecuzioni e le
pubblicazioni interrotte prima di abilitare la pagina e gli avvii automatici.

Una directory di lavoro vuota nella definizione seleziona una cartella privata
unica per esecuzione sotto `scripts/execution/<id>`. L'impostazione globale
`script_default_working_directory` viene copiata come valore iniziale quando si
crea un nuovo script; in seguito lo script conserva la propria directory.
Una directory personalizzata deve essere assoluta, esistente e separata dal
deposito gestito, dai cataloghi, dai checkout e dagli altri percorsi protetti.
Le directory personalizzate non vengono pulite da Snappy.

Le azioni «Sostituisci file o cartella» e «Estrai ZIP» conservano le versioni
precedenti quando pubblicano una destinazione già esistente. Se una pubblicazione
viene annullata dopo essere diventata visibile, Snappy conserva anche la copia
ritirata: un'applicazione potrebbe ancora avere aperto quel file e salvarvi in
seguito. «Copie di recupero» elenca entrambe le categorie, ne mostra la
dimensione attuale e permette di aprirle o eliminarle dopo una conferma; le
versioni precedenti delle destinazioni si possono anche ripristinare. Snappy non
elimina automaticamente queste copie. Una copia locale ZIP esclude per
impostazione iniziale le versioni registrate; la casella
«Includi le versioni precedenti di Snappy» del singolo nodo di backup permette
di includerle. Cartelle non registrate non vengono riconosciute o escluse in
base al solo nome.

La pulizia riguarda solo directory gestite, scadute e con marker verificato.
La conservazione predefinita è di 30 giorni dopo la conclusione; eventuali
materiali di recupero, attività ancora attive, percorsi protetti o condizioni
che impediscono una rimozione sicura fanno conservare la directory. La
conservazione dei record nello storico è distinta da quella delle directory.
La conservazione dei log è indipendente; zero significa conservarli.

Le preferenze `script_default_working_directory`,
`script_execution_retention_days`, `script_log_retention_days` e
`script_terminal_close_behavior` sono disponibili nelle impostazioni Scripts.
Il comportamento di chiusura del terminale può chiedere conferma o lasciare il
processo attivo.

## Porte dei comandi

La porta `output` trasferisce tutto lo stdout decodificato ai nodi collegati.
Per un comando interattivo trasferisce il flusso combinato del terminale.
L'anteprima dello storico ha un limite separato, mentre i log conservano gli
stream originali. Se un comando termina con un codice noto, `exit_code` lo
rende disponibile anche quando il nodo fallisce e lo script prosegue.
Timeout e annullamenti non producono un codice d'uscita sintetico.

Ogni azione può materializzare al massimo 8 MiB di testo collegato. Il limite
comprende i diversi output usati dall'azione e le ripetizioni nella stringa
risultante; l'output ripetuto viene letto dal log una sola volta. Se il limite
viene superato, l'azione mostra una diagnosi e i log completi restano
disponibili. Per risultati grandi, il comando può scriverli in un file e
trasferire ai nodi il percorso del file.

Nei campi collegabili, `{{nome.output}}` indica un riferimento. Prima di `{{`,
una coppia di backslash rappresenta un backslash letterale e mantiene attivo il
riferimento; un backslash dispari finale rende letterale l'apertura. Per
esempio, `C:\build\\{{comando.output}}` rappresenta un percorso con un
separatore prima del riferimento. Il renderer dell'editor usa questa regola
per conservare i collegamenti quando salva il nodo.

## Stop e recupero

Stop è una richiesta asincrona per una sola esecuzione. La scheda resta in
«Arresto in corso» fino alla conclusione del task attivo e alla pubblicazione
dello storico. Se la richiesta viene accettata, l'esecuzione termina con stato
`cancelled`. Le azioni già concluse restano `completed`; il task attivo può
risultare `cancelled`, `completed` o `failed` in base al risultato osservato
quando arriva la richiesta. Le azioni non avviate vengono registrate come
saltate o annullate in base al punto in cui arriva la richiesta. Lo stato
`cancelled` non annulla gli effetti che un'azione ha già pubblicato.

Se il processo di Snappy termina forzatamente, il record rimane `running`.
All'avvio successivo il recupero marca il run `interrupted` solo quando il
lock è libero; non ripete l'azione. Le pubblicazioni con journal vengono
completate o ripristinate solo quando il loro esito è verificabile. In caso
ambiguo, journal, directory e copie di recupero restano disponibili e
l'interfaccia segnala che occorre esaminarli. Dalla schermata «Copie di
recupero» si può riprovare la pubblicazione selezionata o tutte le
pubblicazioni; il riepilogo del retry totale mostra l'esito di ciascun journal.

## Verifica

I test `test/unit/test_execution_*.py` coprono servizi, storico, pulizia,
concorrenza, Stop, timeout, sostituzioni di file e terminazione forzata; `test_terminal_manager.py`
verifica la riapertura del terminale. Le prove CLI e interattive automatizzate
sono state eseguite su macOS con shell POSIX e Qt offscreen. Non equivalgono a
una verifica manuale della finestra nativa né a prove su Windows o Linux.

## Catalogo condiviso

`snappy.core.scripts.events.producers` cattura gli otto eventi supportati sotto il lock
del catalogo e pubblica solo dopo il completamento riuscito dell'operazione.
`snappy.core.scripts.events.dispatch` seleziona i trigger da una singola fotografia delle
definizioni; `snappy.model.scripts.delivery` prepara le esecuzioni in background.
`DashboardController` collega un solo bridge ai controller Catalogo e Backup,
quindi gli eventi non vengono consegnati due volte dal vecchio dispatcher.

`snappy.core.scripts.catalogue.backup` esegue i backup sotto lo stesso lock. Per gli eventi con
snapshot, PylizLib registra un'identità persistente dell'incarnazione e Snappy
la ricontrolla sotto lock prima di una modifica o di un backup associato. Tutti
i client che usano lo stesso catalogo devono adottare il protocollo: Snappy
richiede PylizLib `>=1.0.52`; versioni precedenti non garantiscono la stessa
verifica tra uno snapshot eliminato e uno ricreato con lo stesso ID.

Le cartelle associate sono risolte sotto lock usando il mapping del client o i
percorsi effettivi dell'installazione. La pubblicazione del file mantiene quel
lock; un journal separato permette al recupero di riconciliare pubblicazioni
interrotte senza ripetere l'azione. Su SMB o NFS anche il server e ogni mount
client devono rispettare i lock a byte-range. Le prove locali non dimostrano
questa semantica sulla condivisione reale: va verificata con tutti i client e
le opzioni di mount usate in produzione.
