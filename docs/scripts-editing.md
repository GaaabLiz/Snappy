# Modifica delle definizioni Scripts

Questi componenti lavorano su definizioni non ancora salvate e sono usati
dall'editor nella pagina Scripts del Dashboard. `snappy.controller.dashboard.DashboardController` crea il
runtime che collega il workspace all'archivio locale, all'esecuzione e al bridge
degli eventi del catalogo.

- `VariableDefinitionEditor` prepara una variabile con tipo, valore, descrizione e suggerimenti tratti dallo storico. Un percorso può indicare un file futuro. Il risultato è una bozza; il dialog non scrive nell'archivio.
- `CommandDefinitionEditor` riusa l'editor della shell, controlla il profilo locale e l'encoding e restituisce una definizione. Una variabile creata dal comando viene aggiunta alla bozza che lo contiene.
- `DependencyReviewDialog` mostra i riferimenti riutilizzati, mancanti o in conflitto. I valori condivisi richiedono conferma. In caso di conflitto fra comandi si può scegliere il comando locale o creare una copia con un nuovo ID, aggiornando i riferimenti della bozza.
- `DefinitionDraft` raccoglie le definizioni e le salva insieme. Se un comando modificato è usato da automatismi attivi, richiede la scelta di mantenerli o disattivarli. Prima del salvataggio controlla che la lista delle definizioni non sia cambiata dopo l'anteprima.

Annullare una bozza non salva nulla. In caso di conflitto, la bozza rimane disponibile. `DefinitionManagerDialog` permette di aggiungere, modificare e rimuovere variabili e comandi: una definizione in uso indica i riferimenti e non viene rimossa. Le eliminazioni vengono pubblicate insieme alle altre modifiche della bozza. Quando il dialog è aperto dentro un altro editor, può conservare le modifiche nella bozza senza pubblicarle.

Per una prova grafica, dalla radice del progetto eseguire `uv run python test/manual/definition_editor_demo.py` su una sessione grafica. La fixture usa una HOME temporanea e crea `DEMO_PATH`, `demo-command` e `demo-script`: dal pulsante Variables provare modifica e rimozione di `DEMO_PATH` (in uso); da Commands modificare il testo di `Example command` e scegliere se disattivare l'automatismo. Chiudendo la finestra si elimina il solo profilo temporaneo della fixture.

Per eseguire le prove in profili temporanei, dalla radice di Snappy:

```sh
QT_QPA_PLATFORM=offscreen uv run pytest \
  test/unit/test_script_dependencies.py \
  test/unit/test_definition_draft.py \
  test/unit/test_variable_editing.py \
  test/unit/test_variable_definition_editor.py \
  test/unit/test_command_definition_editor.py \
  test/unit/test_dependency_review.py \
  test/unit/test_definition_manager.py \
  test/unit/test_definition_removal.py \
  test/unit/test_definition_draft_removal.py \
  test/unit/test_definition_journal_deletion.py -q
```
