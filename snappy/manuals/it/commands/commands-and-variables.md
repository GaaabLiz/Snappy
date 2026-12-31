# Riutilizzare comandi e variabili

I comandi contengono testo shell riutilizzabile e relative impostazioni di esecuzione. Le variabili contengono valori nominati che i comandi possono ricevere. Uno stesso comando può essere usato da più nodi **Esegui comando**: una sua modifica può quindi influire su più script.

## Configurare un comando

1. Apri il gestore dei comandi dalla pagina **Script** e scegli **Nuovo comando** oppure modifica una scheda.
2. Inserisci **Nome** e **Comando**, entrambi obbligatori, scegli un profilo **Shell** configurato (che fornisce l'eseguibile) e aggiungi facoltativamente una **Descrizione**.
3. Aggiungi le chiavi in **Variabili da passare**. Scegli una variabile esistente o creane una; solo le chiavi elencate vengono passate a questo comando.
4. Scegli **Modalità di esecuzione**: **In background** è il valore predefinito e raccoglie l'output; **Terminale interattivo** esegue il comando in un terminale.
5. Lascia disattivato **Avvio della shell** (**Carica il profilo della shell**) per impostazione predefinita. Attivalo solo se la shell selezionata supporta il caricamento dei file di avvio; altrimenti il controllo è disabilitato.
6. Lascia **Codifica dell'output** vuoto per il rilevamento automatico oppure inserisci un nome di codifica supportato. **Timeout (secondi)** è 60 per impostazione predefinita e accetta valori da 1 a 86.400.
7. Salva il comando e controlla ogni script che lo usa. Una modifica al comando influisce su tutti questi script.

Il nodo Esegui comando conserva un ID, non una copia privata del testo. Se quell'ID manca, la validazione segnala la dipendenza.

## Usare le variabili nei comandi

Le chiavi delle variabili sono univoche, iniziano con una lettera o un trattino basso e possono contenere lettere, numeri e trattini bassi. I tipi sono **Stringa**, **Numero** e **Percorso**. Una variabile locale deve avere un valore corrente. Una definizione condivisa può ometterlo disattivando **Includi il valore attuale nel repository**. Quando modifichi una variabile locale o il tipo, puoi scegliere valori precedenti compatibili dalla cronologia. Il file o la cartella di una variabile percorso non deve esistere al momento della definizione; l'azione che la usa verifica la destinazione.

L'elenco **Variabili da passare** determina quali definizioni arrivano al comando. Nell'editor del comando fai clic destro sul campo **Comando** e scegli **Inserisci variabile** per sfogliare le variabili Snappy e quelle dell'ambiente di sistema. Il selettore inserisce la sintassi della shell scelta. Snappy espone le variabili come `SNAPPY_VAR_<chiave>`; usa il selettore se cambi famiglia shell, perché POSIX, Fish, PowerShell e Prompt dei comandi richiedono sintassi diverse.

Per esempio, crea una variabile di tipo Percorso `PROJECT_DIR`, aggiungila a **Variabili da passare** e inseriscila nel campo **Comando** con **Inserisci variabile**. In una shell POSIX il riferimento inserito è `${SNAPPY_VAR_PROJECT_DIR}`; puoi stamparlo con `printf '%s\n' "${SNAPPY_VAR_PROJECT_DIR}"`. Considera la directory di lavoro dello script e il timeout quando il comando legge o scrive file.

## Configurare una variabile

Controlla i valori prima di esportare le definizioni. Un percorso o valore simile a un token può essere specifico del computer o dell'account. Non inserire segreti nel testo di un comando o in file condivisi senza aver verificato che repository e destinatario siano affidabili.
