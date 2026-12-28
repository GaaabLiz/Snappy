# Archivio delle definizioni Scripts

Questo documento descrive il servizio di salvataggio delle definizioni, utilizzabile senza aprire l'interfaccia, il catalogo o i dati dell'applicazione. Le classi sono in `snappy.core.scripts.definitions.store` e `snappy.core.scripts.definitions.journal`.

## Perimetro v2 e migrazione

Scripts v2 usa l'archivio locale `scripts/definitions` e lo storico
`scripts/history.db` del nuovo runtime. La specifica esclude la migrazione
automatica delle definizioni e della cronologia di esecuzione Scripts v1: il
nuovo `DefinitionStore` non cerca né converte il vecchio archivio. Questa è una
scelta di perimetro, da comunicare nelle note di rilascio prima
dell'aggiornamento; chi deve consultare dati v1 non deve presumere che compaiano
nel workspace v2.

Il valore `schema_version: 1` accettato dai file di scambio è la versione del
formato di scambio delle risorse e non rappresenta una migrazione del profilo
Scripts v1.

## Perché serve agli script

Uno script può riferirsi a un comando, e il comando può riferirsi a una variabile. Quando l'utente crea o importa tutte e tre le definizioni insieme, Snappy deve conservarle in modo che siano disponibili insieme: uno script salvato senza il comando richiesto sarebbe incompleto. L'archivio è il servizio che legge e salva questi file JSON nel profilo di Snappy.

Il diario delle transazioni è un piccolo registro locale usato durante un salvataggio composto. Registra se Snappy sta ancora preparando i file oppure ha deciso di pubblicarli. Se Snappy viene terminato a metà, alla riapertura il servizio può capire se lasciare le vecchie definizioni o completare la pubblicazione delle nuove. Non è il diario degli snapshot e non contiene le esecuzioni degli script.

Questa è una regola propria del salvataggio delle definizioni Scripts. Le operazioni generiche di scrittura atomica e lock sono invece fornite da PylizLib (`AtomicFile` e `FileLock`). Non ho modificato la logica di snapshot di PylizLib: i riferimenti agli snapshot nelle definizioni indicano soltanto quale snapshot un futuro nodo dovrà usare.

## Concetti

- `DefinitionStore` gestisce un profilo dati scelto dal chiamante. Il percorso deve essere una directory esistente. Per prove e test usare un profilo dedicato e vuoto.
- `DefinitionKey` identifica una variabile tramite chiave, un comando o uno script tramite ID. Il nome del file è un hash dell'identità: nomi visualizzati uguali, differenze di maiuscole e caratteri speciali non determinano il percorso.
- `StoredDefinition` contiene la definizione e la sua `revision`, un'impronta dei byte letti. La revisione permette di rilevare modifiche dopo l'apertura dell'editor o di un'anteprima.
- `LocalEnvironment` contiene una fotografia delle shell configurate e degli ID di cataloghi e snapshot disponibili localmente. Il chiamante la aggiorna quando cambia la configurazione; il servizio non apre shell né cataloghi.
- `DefinitionChange` associa una definizione proposta alla revisione da cui è partita la modifica. Per creare una risorsa, la revisione attesa è `None`, che richiede che la risorsa sia assente.
- `DefinitionSnapshot` presenta un insieme coerente di definizioni utilizzabili, risorse `unavailable` e, se necessario, dettagli sul `recovery`. `UnavailableDefinition` indica un file danneggiato o una definizione la cui dipendenza è indisponibile.
- `RevisionConflict` segnala la chiave e le revisioni attesa e corrente. `DependencyRevisionRequired` indica che manca la revisione di una dipendenza nell'anteprima. Entrambe lasciano la bozza al chiamante.

Il servizio usa `FileLock` e `AtomicFile` di PylizLib. Il lock è associato a un file stabile e coordina le istanze che usano questo servizio; rimane sul disco dopo il rilascio. Il timeout di attesa è configurabile. Le revisioni vengono confrontate sotto lock; messaggi ed eccezioni non includono il contenuto delle variabili.

## Disposizione

```text
<profilo scelto>/
  scripts/
    .definitions.lock
    definitions/variables/    # un JSON per variabile
    definitions/commands/     # un JSON per comando
    definitions/scripts/      # un JSON per script
    transactions/             # diario e copie temporanee per il recupero
    execution/                # riservata alle directory delle esecuzioni
    history.db                # percorso riservato allo storico locale
  repositories/               # separata dalle definizioni locali
```

L'archivio non legge né converte configurazioni aggregate. `execution`, `history.db` e `repositories` hanno responsabilità separate: il servizio qui non esegue script, non gestisce lo storico e non pubblica repository Git. Controlla la radice gestita, rifiuta componenti collegati e usa nomi di file indipendenti dalle identità fornite.

## Lettura, salvataggio e anteprima

`snapshot()` restituisce la vista disponibile; `get(key)` restituisce una risorsa e la sua revisione, `None` se è assente, o `DefinitionUnavailableError` se esiste ma non è utilizzabile. Un JSON corrotto o sconosciuto è conservato. Le definizioni che lo richiedono sono segnalate come indisponibili, mentre le risorse indipendenti restano leggibili.

Per salvare un comando, uno script con comandi o uno script che seleziona un catalogo o snapshot, il chiamante fornisce a `DefinitionStore` un `LocalEnvironment` aggiornato. Senza questa fotografia il servizio solleva `LocalEnvironmentRequired`; se la shell o lo snapshot non risultano disponibili restituisce problemi di validazione. I percorsi effettivi e l'identità delle cartelle associate sono verificati dai servizi che le useranno.

`save()` salva una risorsa; `save_many()` accetta più `DefinitionChange` e le pubblica insieme. Il parametro `removals` accetta `DefinitionRemoval` con la revisione osservata: la rimozione e le altre modifiche sono pubblicate nella stessa transazione. Prima di rimuovere, l'archivio richiede la revisione dell'intera anteprima e verifica che le definizioni rimanenti non abbiano riferimenti mancanti. La struttura e la configurazione risultante vengono validate prima di pubblicare. Per ogni risorsa modificata il chiamante fornisce la revisione osservata. Per comandi e variabili **riutilizzati**, che non sono compresi tra le modifiche, `expected_dependencies` deve contenere le revisioni viste nell'anteprima. La verifica comprende le variabili usate dai comandi dello script. Se una revisione è cambiata, `RevisionConflict` permette di aggiornare l'anteprima mantenendo la bozza.

Per esempio, una volta creati in un profilo di prova una variabile e un comando, il salvataggio di uno script che li usa richiede le due revisioni:

```python
store.save(
    script,
    expected_revision=None,  # nuovo script
    expected_dependencies={
        command_record.key: command_record.revision,
        variable_record.key: variable_record.revision,
    },
)
```

Un'operazione che crea insieme script, comando e variabile usa invece una singola chiamata `save_many()` con i tre `DefinitionChange`: le nuove risorse sono validate come insieme. Lo stesso meccanismo aggiorna un comando insieme alla disattivazione scelta degli automatismi. L'editor Scripts integrato nel Dashboard raccoglie la scelta prima di pubblicare la bozza.

## Decisione di pubblicare e recupero

Ogni salvataggio registra un diario con l'identità delle risorse e le impronte delle versioni; i nuovi contenuti sono preparati in file separati. Anche le dipendenze riutilizzate sono protette fino alla conclusione. I lettori usano lo stesso lock del salvataggio e non osservano un insieme parzialmente pubblicato.

1. **Preparazione.** Prima della decisione i file pubblicati non sono modificati. Se il processo si interrompe, alla successiva apertura il servizio verifica le revisioni precedenti e rimuove il materiale temporaneo della transazione.
2. **Decisione di pubblicare.** Il diario registra la decisione dopo aver preparato i dati. Se il processo si interrompe durante la pubblicazione, il recupero verifica tutte le destinazioni e le copie preparate e completa l'insieme quando i risultati sono certi.
3. **Completamento.** Dopo la pubblicazione il diario viene rimosso. Ripetere il recupero è sicuro.

Un errore dopo l'inizio della transazione produce `PendingTransactionError`: il chiamante mantiene la bozza e rilegge l'archivio per conoscere l'esito. Se un file non corrisponde a nessuna delle versioni attese o una copia necessaria è danneggiata, il servizio conserva i materiali ed espone un `JournalProblem`, con identità delle risorse coinvolte e percorsi in `material`. Non ripubblica né cancella le copie ambigue. Le risorse coinvolte e quelle che ne dipendono rimangono indisponibili; le altre possono essere usate.

Se il diario stesso è illeggibile ma la sua copia precedente identifica le risorse, vengono isolate quelle risorse. Se nessuna copia permette di individuare la transazione, `UnidentifiedJournalError` interrompe la lettura dell'archivio: senza un elenco affidabile non è possibile stabilire quali risorse siano indipendenti. I materiali restano sul disco per una correzione manuale.

Le scritture usano le primitive atomiche e le richieste di flush disponibili in PylizLib. Un flush della directory può non essere supportato su tutte le piattaforme; su un filesystem remoto il successo della richiesta non dimostra che il server abbia scritto su memoria stabile. I test su filesystem locale non certificano la durabilità o i lock di una condivisione di rete.

## Prove riproducibili

Dalla radice di Snappy, con la dipendenza PylizLib disponibile:

```sh
QT_QPA_PLATFORM=offscreen uv run pytest \
  test/unit/test_script_definitions.py \
  test/unit/test_definition_store.py \
  test/unit/test_definition_transactions.py -q
```

I test usano directory temporanee: verificano, tra l'altro, conflitti tra due processi, lettura durante un salvataggio, arresto forzato prima e dopo la decisione e durante la pubblicazione, recupero ripetuto e conservazione delle copie in caso ambiguo. Non usano né modificano i cataloghi reali. Snappy dichiara PylizLib `>=1.0.52`; la risoluzione da un pacchetto pubblicato e le altre piattaforme richiedono una verifica separata.
