# Configurare ricerca, script e preferiti

## Impostazioni → Cerca

- **Estensioni dei file di ricerca** definisce i filtri proposti nella pagina Cerca. Predefinite: `.txt`, `.log`, `.ini`, `.json` e `.xml`.
- **Nascondi snapshot senza risultati** è disattivato; se attivo, le ricerche salvate omettono gli snapshot senza corrispondenze.
- **Includi elementi nascosti** è disattivato; se attivo, la ricerca include file e cartelle nascosti.
- **Numero massimo di risultati per snapshot** predefinito: 1.000; opzioni: 100, 500, 1.000, 2.500, 5.000 e 10.000.
- **Timeout regex** predefinito: 0,1 secondi per operazione di corrispondenza; opzioni: 0,05, 0,1, 0,25, 0,5, 1 e 2 secondi.
- **Durata massima ricerca** predefinita: 300 secondi; opzioni: 30, 60, 120, 300, 600 e 900 secondi. Snappy conserva i risultati trovati prima del limite.
- **Cancella cronologia ricerca** elimina definitivamente ricerche salvate e relativi file locali.

Premi **Aggiungi estensione**, inserisci un valore distinto come `.py` e conferma. Seleziona un'estensione esistente e rimuovila per non proporre più quel filtro. L'elenco modifica le estensioni disponibili; non cambia la ricerca nei nomi o nei contenuti.

Per esempio, attiva **Includi elementi nascosti** per cercare anche i file punto e imposta **Nascondi snapshot senza risultati** quando vuoi riaprire una ricerca salvata mostrando solo gli snapshot corrispondenti. Riduci **Numero massimo di risultati per snapshot** per contenere le liste; aumenta **Durata massima ricerca** solo se un catalogo grande richiede più tempo. Il timeout regex vale per ogni confronto con l'espressione, mentre la durata massima limita l'intera ricerca.

## Impostazioni → Script

- **Impostazioni shell** gestisce i profili disponibili, che determinano shell ed eseguibile dei comandi.
- **Eseguibile Git** è vuoto per impostazione predefinita: Snappy cerca Git in `PATH`. Usa **Scegli eseguibile** per selezionarne un altro o **Usa PATH** per tornare alla ricerca automatica.
- **Directory di lavoro predefinita per i nuovi script** è automatica per ogni esecuzione. Riguarda gli script nuovi; quelli esistenti mantengono la propria directory.
- **Processi di esecuzione script** predefinito: 4; opzioni: 1, 2, 3, 4, 6 e 8. Meno processi riducono la memoria di picco, ma possono ritardare la coda.
- **Processi automatici degli eventi** predefinito: Automatico (valore 0); opzioni: Automatico, 1, 2, 3, 4, 6 e 8.
- **Avvisa quando gli script automatici riescono** è attivo. Errori e avvisi vengono sempre mostrati.
- **Chiusura di un terminale attivo** predefinita: Chiedi e interrompi l'esecuzione; è disponibile anche Mantieni l'esecuzione.
- **Conserva i log degli script** predefinito: Per sempre (0); opzioni: Per sempre, 30 giorni, 90 giorni e 1 anno.
- **Conserva le directory di esecuzione** predefinito: 30 giorni; opzioni: 7, 30, 90 o 365 giorni.
- **Dimensione testo degli script** predefinita: 15 pt; opzioni: 10, 11, 12, 13, 14, 15, 16, 18, 20, 22 e 24 pt.

La scheda **Impostazioni shell** elenca i profili rilevati o aggiunti. Premi **Aggiungi shell**, inserisci un nome, seleziona un eseguibile e scegli la famiglia: shell POSIX (`sh`, Bash, Zsh o Fish), PowerShell o Prompt dei comandi. Il percorso deve essere assoluto e puntare a un file eseguibile. Rimuovere un profilo non disinstalla la shell; Snappy non aggiunge nuovamente in automatico un eseguibile rimosso.

Per esempio, imposta **Directory di lavoro predefinita per i nuovi script** sulla cartella di un progetto per usarla nelle nuove definizioni, oppure lascia la modalità automatica per creare una directory per ogni esecuzione. Mantieni 4 processi di esecuzione per il valore predefinito; riducili se i comandi concorrenti usano troppe risorse. **Automatico** per i processi evento lascia a Snappy la scelta della concorrenza.

## Impostazioni → Preferiti

Cartelle, file, eseguibili e identificativi dei servizi preferiti partono vuoti. Usa **Aggiungi cartella**, **Aggiungi file**, **Scegli un eseguibile** o **Aggiungi servizio** per salvare un elemento; seleziona una riga e rimuovila per non proporla più. Un servizio usa il nome Windows, l'etichetta launchd macOS o l'unità systemd Linux. I preferiti facilitano la selezione di percorsi o servizi; aggiungerne uno non esegue né salva l'elemento.
