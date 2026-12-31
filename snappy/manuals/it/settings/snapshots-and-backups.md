# Configurare snapshot e backup

## Impostazioni → Snapshot

- **Percorso del catalogo** sceglie la directory degli snapshot. Predefinito: directory dati di Snappy più `catalogue`. Il selettore offre **Cartella locale** e **Condivisione di rete**. Per una condivisione, montala prima, seleziona la directory montata, premi **Usa catalogo** e conferma **Configura**. Snappy controlla i permessi di creazione, modifica, rinomina ed eliminazione, quindi verifica i lock del catalogo. Salva l'identità della condivisione insieme al percorso. Su un altro computer monta la stessa condivisione in un percorso disponibile e configurala come condivisione di rete; non selezionare un'altra condivisione con metadati copiati. Prima di riprovare, risolvi eventuali mount assenti, permessi, lock attivi o identità diverse.
- **Tag degli snapshot** definisce tag riutilizzabili. L'elenco iniziale è vuoto; i nomi devono essere non vuoti e unici.
- **Dati personalizzati** definisce campi aggiuntivi. L'elenco iniziale è vuoto. Scegli **Testo libero** per una stringa oppure **Valori predefiniti** per un elenco obbligatorio di scelte univoche. Ogni chiave è obbligatoria e unica. Aggiungi o seleziona una riga, modifica tipo o valori consentiti e premi **Applica**; usa **Rimuovi** per eliminare una definizione.
- **Concedi controllo completo a Everyone** assegna quel permesso Windows alle cartelle installate e al loro contenuto. Predefinito: attivo su Windows e disattivo sugli altri sistemi.
- **Cancella cartelle allegate prima dell'installazione** svuota le cartelle locali associate prima di copiare lo snapshot. Predefinito: attivo. Può eliminare file locali assenti nello snapshot: verifica destinazione e dati da conservare.
- **Strategia di copia** è Standard per impostazione predefinita; Verificata è disponibile e riprova se la sorgente cambia durante il trasferimento.
- **Metadati da preservare** è Di base per impostazione predefinita. Estesi conserva altri metadati se supportati.

Per esempio, usa tag come `lavoro` e `personale` per raggruppare gli snapshot, poi aggiungi un campo **Valori predefiniti** come `ambiente` con `test`, `collaudo` e `produzione`. Lascia attivo **Cancella cartelle allegate prima dell'installazione** solo se vuoi sostituire tutti i file locali in quelle cartelle. Scegli la copia **Verificata** quando i file locali possono cambiare durante l'acquisizione; seleziona metadati **Estesi** se il sistema di destinazione supporta gli attributi necessari.

## Impostazioni → Backup

- **Percorso backup** è la directory degli archivi. Predefinito: directory dati di Snappy più `backups`.
- **Directory temporanea degli archivi** usa una posizione automatica; impostane una diversa solo se ha spazio e permessi adeguati.
- **Sposta i backup eliminati nel Cestino** è disattivato per impostazione predefinita. Se attivo, sposta gli archivi nel Cestino di sistema; altrimenti li elimina definitivamente.
- **Abilita backup prima dell'installazione** è attivo per impostazione predefinita e salva le cartelle locali di destinazione esistenti.
- **Abilita backup prima della modifica** è disattivato per impostazione predefinita e salva lo snapshot archiviato prima della modifica.
- **Abilita backup prima dell'aggiornamento** è attivo per impostazione predefinita e salva snapshot e cartelle locali esistenti prima di **Aggiorna con locali**.
- **Abilita backup prima dell'eliminazione** è attivo per impostazione predefinita e salva lo snapshot prima di rimuoverlo.
- **Dimensione massima dell'archivio decompresso** predefinita: 100 GiB; opzioni: 25, 50, 100, 250 e 500 GiB.
- **Numero massimo di voci nell'archivio** predefinito: 1.000.000; opzioni: 100.000, 500.000, 1.000.000 e 2.000.000.
- **Compressione ZIP dei backup** usa il livello 6 per impostazione predefinita; il livello 1 è più rapido e il 9 punta a un archivio più piccolo.
- **Cancella backup** elimina definitivamente tutti gli archivi di backup dell'applicazione dopo la conferma.

Sono opzioni indipendenti: i limiti degli archivi proteggono importazione ed estrazione, mentre il percorso backup determina dove vengono scritti gli archivi di sicurezza. Verifica lo spazio in entrambe le posizioni.

Prima di un'eliminazione o installazione pianificata, controlla il relativo interruttore di backup automatico e lo spazio libero nella directory dei backup. Un limite più alto di dimensione o di voci consente archivi più grandi ma non crea spazio su disco. Scegli il livello 1 per creare un archivio più rapidamente; il livello 9 punta a un ZIP più piccolo quando i file si comprimono bene.
