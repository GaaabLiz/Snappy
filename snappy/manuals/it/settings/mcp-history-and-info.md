# Configurare MCP, cronologia e informazioni

## Impostazioni → MCP

- **Abilita server MCP** è disattivato per impostazione predefinita. Se attivo, i client autenticati possono leggere il catalogo attivo.
- **Porta MCP** predefinita: 8765. Intervallo ammesso: 1024–65535. L'endpoint mostrato è `http://127.0.0.1:<porta>/mcp`.
- **Ricerche MCP simultanee** predefinito: 1; opzioni: 1, 2, 3 e 4. Le richieste aggiuntive vengono rifiutate se tutti gli slot sono occupati.
- **Accesso client MCP** crea o revoca token bearer. Riutilizzare un nome sostituisce il token. Snappy mostra il nuovo token una sola volta.
- **Cronologia richieste MCP → Cancella cronologia** elimina tutte le richieste MCP registrate.

Proteggi i token come credenziali. Un client autorizzato può chiamare gli strumenti del server; `install_snapshot` può scrivere nelle cartelle locali associate.

Per collegare un client, attiva il server, mantieni la porta predefinita salvo conflitti, crea un token con un nome e inseriscilo nella configurazione protetta del client. Revoca il nome quando il client non deve più accedere; creando di nuovo un token con lo stesso nome sostituisci quello precedente. Aumenta **Ricerche MCP simultanee** da 1 solo se i client inviano ricerche sovrapposte e il computer ha risorse disponibili. Cancellare la cronologia non revoca i token.

## Impostazioni → Cronologia

**Cancella cronologia azioni** elimina definitivamente, dopo conferma, tutte le operazioni registrate nell'applicazione. Non cancella la cronologia degli script né quella delle richieste MCP.

## Impostazioni → Informazioni

- **Informazioni su Snappy** apre i dati dell'applicazione e mostra la versione installata.
- **Controlla aggiornamenti automaticamente** è attivo per impostazione predefinita; controlla ogni giorno GitHub Releases e scarica gli aggiornamenti disponibili.
- **Controlla ora** avvia una verifica manuale. Se un aggiornamento viene scaricato, l'installazione parte alla chiusura di Snappy.

La verifica richiede la rete. Vedi la [procedura di aggiornamento](../updates/update-app.md).
