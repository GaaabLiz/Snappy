# Modifica delle definizioni Scripts

Questi componenti lavorano su definizioni non ancora salvate. Sono verificabili in isolamento: la pagina Scripts dell'applicazione sarà collegata nella fase 7.

- `VariableDefinitionEditor` prepara una variabile con tipo, valore, descrizione e suggerimenti tratti dallo storico. Un percorso può indicare un file futuro. Il risultato è una bozza; il dialog non scrive nell'archivio.
- `CommandDefinitionEditor` riusa l'editor della shell, controlla il profilo locale e l'encoding e restituisce una definizione. Una variabile creata dal comando viene aggiunta alla bozza che lo contiene.
- `DependencyReviewDialog` mostra i riferimenti riutilizzati, mancanti o in conflitto. I valori condivisi richiedono conferma. In caso di conflitto fra comandi si può scegliere il comando locale o creare una copia con un nuovo ID, aggiornando i riferimenti della bozza.
- `DefinitionDraft` raccoglie le definizioni e le salva insieme. Se un comando modificato è usato da automatismi attivi, richiede la scelta di mantenerli o disattivarli. Prima del salvataggio controlla che la lista delle definizioni non sia cambiata dopo l'anteprima.

Annullare una bozza non salva nulla. In caso di conflitto, la bozza rimane disponibile. Il servizio `DefinitionStore` attualmente pubblica modifiche e nuove definizioni, ma non offre ancora la rimozione transazionale: la gestione completa delle liste e l'eliminazione non sono quindi pronte.

Per eseguire le prove in profili temporanei, dalla radice di Snappy:

```sh
QT_QPA_PLATFORM=offscreen uv run pytest \
  test/unit/test_script_dependencies.py \
  test/unit/test_definition_draft.py \
  test/unit/test_variable_editing.py \
  test/unit/test_variable_definition_editor.py \
  test/unit/test_command_definition_editor.py \
  test/unit/test_dependency_review.py -q
```
