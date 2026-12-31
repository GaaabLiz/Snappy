# Snappy — Manuale utente e nuova sezione Aiuto

> Specifica funzionale, editoriale e tecnica per l'agente incaricato dello sviluppo

| Proprietà | Decisione |
|---|---|
| Stato | Piano approvato, sviluppo da eseguire |
| Destinatari dei manuali | Utenti di Snappy, dai principianti agli utenti esperti |
| Stack | Python, PySide6, PyQt-Fluent-Widgets, componenti condivisi di Snappy |
| Distribuzione | PyInstaller, setuptools, Windows, Linux e macOS |
| Sorgente | Markdown UTF-8 versionato in Git |
| Lingue | Italiano e inglese, copertura completa |
| Consultazione | Interamente offline |
| RAM aggiuntiva | **Massimo 2 MB complessivi, pari a 2.000.000 byte** |
| Immagini | Solo se indispensabili, fortemente ottimizzate |

## Indice

- [1. Obiettivo e vincoli](#1-obiettivo-e-vincoli)
- [2. Stato attuale](#2-stato-attuale)
- [3. Scelta della sorgente e distribuzione](#3-scelta-della-sorgente-e-distribuzione)
- [4. Struttura dei manuali](#4-struttura-dei-manuali)
- [5. Formato e stile editoriale](#5-formato-e-stile-editoriale)
- [6. Pagina Aiuto e Fluent Design](#6-pagina-aiuto-e-fluent-design)
- [7. Architettura software](#7-architettura-software)
- [8. Lazy loading e memoria](#8-lazy-loading-e-memoria)
- [9. Immagini e screenshot](#9-immagini-e-screenshot)
- [10. Ricerca](#10-ricerca)
- [11. Navigazione e lingue](#11-navigazione-e-lingue)
- [12. Piano editoriale completo](#12-piano-editoriale-completo)
- [13. Produzione e verifica dei contenuti](#13-produzione-e-verifica-dei-contenuti)
- [14. Build e distribuzione](#14-build-e-distribuzione)
- [15. Validazione automatica e CI](#15-validazione-automatica-e-ci)
- [16. Test e benchmark](#16-test-e-benchmark)
- [17. Sequenza di sviluppo](#17-sequenza-di-sviluppo)
- [18. Manutenzione ed estensioni](#18-manutenzione-ed-estensioni)
- [19. Criteri di completamento](#19-criteri-di-completamento)

## 1. Obiettivo e vincoli

Trasformare integralmente la scheda **Aiuto** di Snappy in un manuale utente navigabile, ricercabile e integrato nell'applicazione. Chi usa Snappy deve poter leggere una procedura, passare a un argomento correlato e tornare al punto di partenza senza aprire finestre modali né lasciare la pagina.

**L'incarico comprende la realizzazione del software e la scrittura da zero di tutti i manuali in entrambe le lingue.** Il vecchio materiale è obsoleto e, secondo il proprietario del progetto, copre circa l'1% dell'applicazione. Questa è una valutazione qualitativa, da sostituire con un inventario verificato. Il lavoro non termina con un lettore funzionante e pochi articoli di esempio.

Requisiti vincolanti, in ordine di applicazione rispetto alle proposte tecniche successive:

1. Analizzare l'applicazione aggiornata e documentare tutte le funzionalità rivolte agli utenti.
2. Mantenere una sola sorgente editoriale Markdown, leggibile anche su GitHub e versionata insieme al codice.
3. Lasciare separata la directory tecnica `docs/`. I manuali utente risiedono in `snappy/manuals/`.
4. Includere automaticamente i contenuti di ciascuna release e consentirne la consultazione senza rete né repository locale.
5. Presentare indice laterale, ricerca e articolo nella stessa schermata, rispettando sempre lo stile Fluent Widgets di Snappy.
6. Mantenere l'architettura MVC, applicare il caricamento su richiesta all'intero sistema e rispettare il limite di memoria.
7. Ridurre al minimo le immagini. Ogni immagine deve risolvere una reale difficoltà di comprensione.
8. Supportare italiano e inglese, i temi dell'applicazione e tutte le piattaforme già supportate.
9. Consegnare contenuti definitivi, codice, verifiche, misurazioni e istruzioni di manutenzione senza regressioni.

## 2. Stato attuale

| Componente | Responsabilità rilevata |
|---|---|
| `snappy/model/help.py` | Testi delle card e dettagli definiti in Python |
| `snappy/controller/help.py` | Inizializzazione della vista e gestione del clic sulle card |
| `snappy/view/help.py` | Griglia adattiva di card e finestre modali tramite componenti condivisi |
| `snappy/application/i18n.py` | Traduzioni dei testi e dell'interfaccia |
| `snappy/controller/dashboard.py` | Creazione di HelpController e inserimento di Aiuto nella navigazione |

I nove identificativi esistenti sono `overview`, `home`, `catalogue`, `search`, `settings`, `history`, `backup`, `refresh` e `workflow`. La loro organizzazione non vincola il nuovo indice.

Tra le aree da riesaminare rientrano confronto e aggiornamento degli snapshot, percorsi associati, integrità, script, editor visuale, comandi, variabili, repository, esecuzioni, server MCP, aggiornamenti e impostazioni avanzate.

Verificare il checkout e le dipendenze prima di sviluppare. Durante l'analisi iniziale l'ambiente locale riportava pylizlib 1.0.1 e il lockfile 2.0.0. Allineare l'ambiente al progetto prima di trarre conclusioni sulle API disponibili. Usare il vecchio Aiuto solo come riferimento storico.

## 3. Scelta della sorgente e distribuzione

**Leggere direttamente i Markdown in sviluppo e includere gli stessi file come dati del pacchetto durante la build.** Nessuna copia editoriale parallela da mantenere.

| Soluzione valutata | Vantaggio | Limite e decisione |
|---|---|---|
| Collegamento diretto al checkout | Modifiche immediatamente disponibili | Adatto allo sviluppo. Una release deve funzionare senza checkout |
| Risorse Qt compilate tramite .qrc | Infrastruttura già disponibile nel progetto | Richiederebbe rigenerazione delle risorse dopo le modifiche |
| Dati del pacchetto inclusi da PyInstaller | Accesso locale, offline e versionato | **Scelta approvata**. Configurare anche le build Python |
| Download da GitHub | Aggiornamenti indipendenti dalla release | Dipendenza dalla rete e rischio di istruzioni per versioni diverse |

~~~mermaid
flowchart TD
    A["Markdown versionati in Git"] --> B["Avvio da sorgente"]
    A --> C["Validazione e generazione degli indici"]
    C --> D["PyInstaller e setuptools"]
    D --> E["Distribuzione della release"]
    B --> F["ManualRepository"]
    E --> F
    F --> G["Lettore Fluent nella pagina Aiuto"]
~~~

Ogni release conserva la documentazione del proprio commit. Per esempio, un'installazione della 0.4.0 continua a mostrare le guide della 0.4.0 anche dopo la pubblicazione della 1.0.0. Git conserva la storia delle modifiche senza duplicare directory per versione.

La corrispondenza richiesta riguarda i contenuti dei file. Il lettore applica la tipografia Fluent e GitHub applica la propria presentazione.

## 4. Struttura dei manuali

~~~text
snappy/                         # root del repository
├── docs/                       # documentazione tecnica esistente
├── snappy/
│   ├── application/
│   ├── controller/
│   ├── model/
│   ├── view/
│   └── manuals/
│       ├── __init__.py
│       ├── README.md           # istruzioni per chi scrive e mantiene le guide
│       ├── index.json
│       ├── it/
│       │   ├── introduction/
│       │   ├── interface/
│       │   ├── catalogue/
│       │   ├── snapshots/
│       │   ├── associations/
│       │   ├── comparison/
│       │   ├── organization/
│       │   ├── search/
│       │   ├── backups/
│       │   ├── history/
│       │   ├── scripts/
│       │   ├── script-editor/
│       │   ├── commands/
│       │   ├── execution/
│       │   ├── repositories/
│       │   ├── mcp/
│       │   ├── settings/
│       │   ├── updates/
│       │   ├── tutorials/
│       │   ├── troubleshooting/
│       │   └── glossary/
│       ├── en/                 # stessa struttura e stessi nomi dei file
│       └── assets/
│           └── images/
├── test/
├── pyproject.toml
├── project.mk
└── Makefile
~~~

### Convenzioni

- Un argomento principale per file, UTF-8, nomi inglesi minuscoli in `kebab-case`.
- Stessi percorsi relativi in entrambe le lingue, ad esempio `it/snapshots/install.md` ed `en/snapshots/install.md`.
- Identificativi univoci e stabili anche se cambiano titolo, traduzione o posizione.
- Collegamenti Markdown relativi e immagini locali, validi anche nella consultazione del repository.
- Nessun corpo di articolo duplicato in Python, nel dizionario delle traduzioni, in HTML mantenuto a mano o nella documentazione tecnica.
- Indici derivati interamente ricostruibili dai file versionati.

### Indice logico

`index.json` definisce gerarchia, ordine, icone Fluent, titoli localizzati delle categorie, identificativi e percorsi degli articoli. Esempio indicativo:

~~~json
{
  "version": 1,
  "sections": [
    {
      "id": "snapshots",
      "icon": "CAMERA",
      "title": {
        "it": "Snapshot",
        "en": "Snapshots"
      },
      "articles": [
        {"id": "snapshots.create", "path": "snapshots/create.md"},
        {"id": "snapshots.install", "path": "snapshots/install.md"},
        {"id": "snapshots.compare", "path": "snapshots/compare.md"}
      ]
    }
  ]
}
~~~

Verificare le icone rispetto alla versione installata di Fluent Widgets. Derivare il titolo localizzato di ogni articolo dal suo unico H1. Generare un indice leggero dei titoli durante la build per evitare l'apertura simultanea degli articoli. In sviluppo aggiornare automaticamente i dati derivati quando cambiano le sorgenti.

## 5. Formato e stile editoriale

Usare Markdown standard compatibile con GitHub e con il lettore scelto. Supportare titoli, paragrafi, grassetto, corsivo, liste numerate e puntate, tabelle, citazioni, codice inline e a blocchi, collegamenti relativi, ancore e immagini locali.

### Esempio di articolo

Questo esempio illustra la struttura editoriale. Verificare nomi e passaggi nell'applicazione prima della pubblicazione.

~~~markdown
# Installare uno snapshot

L'installazione permette di ripristinare il contenuto di uno snapshot
nelle cartelle locali associate.

## Prima di iniziare

Verifica che i percorsi di destinazione siano corretti.

> [!WARNING]
> L'installazione può sovrascrivere i file locali.

## Procedura

1. Apri il **Catalogo**.
2. Seleziona lo snapshot desiderato.
3. Premi **Installa**.
4. Controlla le informazioni visualizzate.
5. Conferma l'operazione.

## Risultato

Le cartelle locali vengono aggiornate con il contenuto dello snapshot selezionato.

## Problemi comuni

### Cartella di destinazione non disponibile

Controlla il percorso associato allo snapshot e verifica che la cartella
sia accessibile.

## Argomenti correlati

- [Creare un backup](../backups/create.md)
- [Confrontare uno snapshot](compare.md)
~~~

### Regole di scrittura

- Aprire con l'obiettivo dell'utente e spiegare quando usare la funzione.
- Indicare prerequisiti, percorso nell'interfaccia, azioni numerate, effetti e risultato verificabile. Adattare le sezioni alla natura dell'articolo.
- Usare le etichette esatte della lingua corrente. Spiegare i termini specialistici alla prima occorrenza.
- Anticipare le avvertenze rispetto alle azioni che possono sovrascrivere, cancellare o compromettere dati. Spiegare come proteggersi e recuperare quando possibile.
- Mostrare esempi concreti e collegare le procedure correlate. Per gli errori indicare sintomo, causa verificabile e rimedio.
- Preferire un tono chiaro, diretto e professionale anche per utenti meno esperti. Evitare riempitivi, formule promozionali, dettagli implementativi irrilevanti e traduzioni letterali innaturali.
- Non promettere automatismi, backup o possibilità di recupero senza averne verificato le condizioni.

## 6. Pagina Aiuto e Fluent Design

Sostituire la griglia di card e le finestre modali con una superficie di lettura unica, mantenendo la voce Aiuto e la possibilità di selezionarla come schermata iniziale.

~~~text
┌────────────────────────────────────────────────────────────────┐
│ Aiuto                                                          │
│ Manuale utente di Snappy                                       │
│                                                                │
│ ┌──────────────────────┐  ┌──────────────────────────────────┐ │
│ │ Cerca nel manuale    │  │ ‹  ›   Snapshot / Installazione │ │
│ └──────────────────────┘  │                                  │ │
│                           │ Installare uno snapshot          │ │
│ ▼ Per iniziare            │ ──────────────────────────────── │ │
│   Introduzione            │                                  │ │
│   Prima configurazione    │ L'installazione permette di      │ │
│   Concetti fondamentali   │ ripristinare il contenuto...     │ │
│                           │                                  │ │
│ ▶ Catalogo                │ Prima di iniziare                │ │
│                           │                                  │ │
│ ▼ Snapshot                │ Verifica che le cartelle di      │ │
│   Creazione               │ destinazione siano corrette.     │ │
│   Modifica                │                                  │ │
│ ▌ Installazione           │ ┌──────────────────────────────┐ │ │
│   Confronto               │ │ ⚠ Attenzione                │ │ │
│   Aggiornamento           │ │ L'operazione può            │ │ │
│                           │ │ sovrascrivere i file.       │ │ │
│ ▶ Ricerca                 │ └──────────────────────────────┘ │ │
│ ▶ Backup                  │                                  │ │
│ ▶ Script                  │ Procedura                        │ │
│ ▶ MCP                     │                                  │ │
│ ▶ Impostazioni            │ 1. Apri il Catalogo.             │ │
│ ▶ Risoluzione problemi    │ 2. Seleziona lo snapshot.        │ │
│                           │                                  │ │
│                           │ ← Precedente       Successivo →  │ │
│                           └──────────────────────────────────┘ │
└────────────────────────────────────────────────────────────────┘
~~~

Il wireframe descrive la disposizione funzionale. **Ogni elemento visibile deve rispettare Fluent Design e lo stile di Snappy**, compresi lettore, scrollbar, divisori, selezioni, focus, messaggi ed eventuali stati vuoti. Qt nativo è ammesso come infrastruttura interna.

### Componenti suggeriti

| Funzione | Componente da verificare nelle dipendenze del progetto |
|---|---|
| Ricerca | SearchLineEdit |
| Indice gerarchico | TreeWidget o TreeView Fluent |
| Titoli, sottotitoli e testi | TitleLabel, SubtitleLabel, BodyLabel |
| Pulsanti | PushButton, TransparentToolButton |
| Icone | FluentIcon |
| Percorso dell'articolo | BreadcrumbBar |
| Messaggi | InfoBar |
| Contenitori dove utili | CardWidget o contenitori condivisi |
| Pannelli ridimensionabili | QSplitter personalizzato |
| Lettura Markdown | QTextBrowser personalizzato con QTextDocument |

Riutilizzare i componenti condivisi già in uso. Rispettare margini, dimensioni, spaziature, tipografia, colore di accento e stati di interazione delle altre schermate. Supportare tema chiaro e scuro, scala dell'interfaccia, HiDPI, finestre ridimensionate e navigazione da tastiera. Evitare controlli visivamente riconoscibili come Qt standard.

### Rendering

Partire dal supporto Markdown nativo di PySide6. Curare gerarchia dei titoli, spazio tra paragrafi, leggibilità delle tabelle, link nel colore di accento, codice monospaziato e immagini proporzionate all'area disponibile. Personalizzare il documento senza aggiungere un motore web.

Per le convenzioni GitHub non rese direttamente da Qt, applicare una trasformazione leggera al solo articolo attivo. Distinguere le avvertenze anche tramite etichette e icone.

| Convenzione | Significato |
|---|---|
| NOTE | Informazione aggiuntiva |
| TIP | Suggerimento |
| IMPORTANT | Informazione importante |
| WARNING | Avvertenza |
| CAUTION | Operazione potenzialmente distruttiva |

## 7. Architettura software

Conservare il modello MVC. Separare accesso ai dati, stato, interazioni e presentazione, riutilizzando le convenzioni del progetto.

### ManualRepository

Accede alle risorse tramite `importlib.resources`, carica gli indici e i singoli articoli, risolve identificativi, lingua, collegamenti, risorse locali e fallback. Interfaccia indicativa:

~~~python
class ManualRepository:
    def get_index(self, language: str): ...

    def get_article(self, topic_id: str, language: str): ...

    def resolve_link(self, current_topic: str, target: str): ...

    def get_asset(self, path: str): ...
~~~

### HelpModel

Gestisce indice corrente, articolo selezionato, navigazione logica e coordinamento della ricerca. Conserva soltanto lo stato necessario. Rimuovere i testi incorporati nel modello.

### HelpController

Coordina caricamento differito, vista e modello, cronologia, navigazione, gestione degli errori e rilascio delle risorse. Esporre fin da questa versione:

~~~python
def open_topic(self, topic_id: str) -> None:
    ...
~~~

L'apertura diretta deve funzionare anche a lettore ancora da inizializzare. Usare la stessa procedura di apertura per indice, ricerca e collegamenti interni.

### HelpView

Gestisce layout Fluent, indice, ricerca, documento corrente, navigazione, tema, messaggi e stati vuoti. Separare lettore, ricerca e accesso alle risorse quando migliora la manutenzione. Evitare dipendenze e astrazioni superflue.

## 8. Lazy loading e memoria

> [!IMPORTANT]
> Il limite finale concordato è **2.000.000 byte aggiuntivi complessivi**. Sostituisce le stime preliminari di 5 MB per la lettura e 10 MB per la ricerca. Queste ultime non sono soglie accettabili. Il limite include i nuovi componenti grafici, i contenuti, le immagini e la ricerca.

Il peso del pacchetto su disco non coincide con la RAM occupata. Come esempio puramente illustrativo, 100 Markdown italiani da 20 KB e altrettanti inglesi pesano circa 4 MB complessivi. Aggiungendo 100 immagini da 300 KB e un indice da 30 KB si arriverebbe a circa 34 MB su disco. Queste quantità non sono obiettivi editoriali. Il testo è comprimibile e la lettura selettiva evita di tenere tutti i file in memoria. Le immagini decodificate e i widget richiedono misurazioni dedicate.

| Momento | Comportamento previsto |
|---|---|
| Avvio senza Aiuto | Nessun manuale, lettore o indice di ricerca caricato. Incremento prossimo a zero |
| Prima apertura | Creare i controlli, caricare l'indice leggero della lingua scelta e l'articolo iniziale |
| Lettura | Un solo articolo renderizzato con le sole risorse necessarie |
| Cambio articolo | Salvare lo stato minimo, rilasciare il documento precedente e caricare il successivo |
| Prima ricerca | Accedere all'indice su disco della sola lingua corrente |
| Navigazione prolungata | Nessuna crescita progressiva |
| Uscita da Aiuto | Rilasciare documenti, immagini e risorse dedicate non necessarie |

### Inizializzazione differita

La dashboard crea il controller Aiuto durante la costruzione dell'applicazione. Mantenere una struttura iniziale leggera compatibile con la registrazione della pagina nella navigazione. Differire la costruzione del lettore, dell'albero e dei servizi fino all'effettiva apertura. Se Aiuto è la pagina iniziale, attivare il caricamento quando viene mostrata.

### Ciclo di vita del documento

1. Salvare identificativo e posizione di scorrimento.
2. Scollegare e rilasciare il documento precedente e le relative risorse grafiche.
3. Leggere il solo Markdown richiesto.
4. Renderizzarlo applicando il tema e le trasformazioni strettamente necessarie.
5. Eliminare stringhe intermedie e dati duplicati appena possibile.

Conservare nella cronologia solo identificativi, eventuali ancore e posizioni. Controllare riferimenti Python, segnali, parentela Qt, cache del documento e cronologia interna del lettore. Verificare il rilascio dopo il ritorno al ciclo eventi.

### Strategie da evitare

- Caricare o convertire preventivamente in HTML tutti gli articoli.
- Creare un widget per ciascuna pagina o conservare i documenti visitati.
- Mantenere cache senza limiti o entrambe le lingue in memoria.
- Rileggere l'intera raccolta a ogni digitazione.
- Aggiungere Chromium, Qt WebEngine, un server HTTP locale o processi permanenti dedicati.

**Verificare la fattibilità con un prototipo iniziale.** Il limite è restrittivo per Qt e non è già dimostrato. Se il prototipo ottimizzato non lo rispetta, documentare i costi per componente, provare le alternative più leggere e chiedere una decisione esplicita sul compromesso residuo. Non aumentare autonomamente il budget.

## 9. Immagini e screenshot

La prima versione deve essere prevalentemente testuale. Sono candidati a un'illustrazione l'editor visuale, i collegamenti tra nodi, le configurazioni complesse e l'interpretazione delle differenze, soltanto se il testo risulta insufficiente.

| Risoluzione | Memoria indicativa di una bitmap a 32 bit |
|---|---:|
| 320 × 180 | 0,22 MiB |
| 480 × 270 | 0,49 MiB |
| 640 × 360 | 0,88 MiB |
| 800 × 600 | 1,83 MiB |
| 1280 × 720 | 3,52 MiB |
| 1920 × 1080 | 7,91 MiB |
| 3840 × 2160 | 31,64 MiB |

La stima è larghezza × altezza × 4 byte per la sola bitmap. Un PNG di 200 KB su disco può richiedere diversi megabyte in memoria. Considerare copie temporanee, ridimensionamento, cache e densità dello schermo.

- Usare screenshot reali di Snappy, con dati dimostrativi e senza informazioni personali.
- Ritagliare la sola zona utile. Evitare schermate intere e immagini decorative.
- Ridimensionare prima della distribuzione. Preferire larghezze tra 320 e 480 pixel se il contenuto rimane leggibile.
- Eliminare metadati inutili e comprimere con PNG ottimizzato o WebP se supportato dai pacchetti distribuiti.
- Condividere le risorse tra lingue dove appropriato. Aggiungere testo alternativo significativo.
- Decodificare solo quando necessario, limitare le bitmap simultanee e rilasciarle al cambio pagina.
- Se il budget complessivo viene superato, sostituire l'immagine con una spiegazione testuale o un semplice schema.

## 10. Ricerca

Offrire ricerca globale nella lingua selezionata su titoli, sezioni e corpo degli articoli. Supportare più parole, differenze di maiuscole e accenti. Privilegiare nell'ordine titolo dell'articolo, intestazioni interne e corpo.

Mostrare titolo, categoria, breve estratto e corrispondenze evidenziate. Aprire direttamente l'articolo alla corrispondenza scelta. Prevedere un messaggio localizzato per nessun risultato e ripristinare l'indice ad azzeramento del campo.

### Indice leggero

- Generare automaticamente in build un indice separato per lingua, interamente derivato dai Markdown.
- Valutare nel prototipo SQLite FTS5, verificando disponibilità sulle piattaforme, dimensione e RAM. Usare sola lettura e cache limitata.
- Se incompatibile con il budget o con la distribuzione, adottare un indice compatto su disco con lettura incrementale. Scegliere sulla base dei benchmark.
- In sviluppo aggiornare gli indici automaticamente quando cambiano le sorgenti. Evitare la rigenerazione all'avvio ordinario della release.
- Applicare un breve debounce, limitare i risultati visualizzati insieme, evitare blocchi del thread grafico e ignorare le richieste superate dalla digitazione successiva.
- Non materializzare tutti i risultati in memoria. Rilasciare le risorse quando non servono.

## 11. Navigazione e lingue

### Navigazione

- Indice gerarchico con categorie espandibili, articolo corrente evidenziato e percorso visibile nel breadcrumb.
- Collegamenti tra articoli e ancore interne. Sincronizzare selezione, percorso e lettore anche quando si arriva dalla ricerca.
- Distinguere **precedente e successivo** nell'ordine editoriale da **indietro e avanti** nella cronologia di consultazione.
- Ripristinare la posizione di scorrimento e l'ultimo articolo. Alla prima apertura o se l'identificativo salvato è scomparso, mostrare l'introduzione.
- Permettere il ridimensionamento dei pannelli e l'uso da tastiera.
- Risolvere i percorsi relativi entro le risorse consentite. Impedire accessi arbitrari al filesystem e caricamenti remoti automatici.
- Se una risorsa manca, mostrare un messaggio localizzato nell'area interessata e lasciare accessibili gli altri articoli.

### Internazionalizzazione

Usare la lingua dell'applicazione tramite il sistema i18n di Snappy, rispettando il comportamento corrente al cambio lingua e al riavvio.

| Contenuto | Sorgente |
|---|---|
| Pulsanti, messaggi, placeholder, stati vuoti | Sistema tr() esistente |
| Titoli e contenuti degli articoli | Markdown localizzato |
| Nomi delle categorie | Indice localizzato |

Se manca l'articolo richiesto, tentare la versione inglese. Se manca anche quella, presentare un errore localizzato. Il fallback serve per robustezza a runtime. La CI deve impedire release con traduzioni mancanti. Rimuovere dal dizionario solo le stringhe della vecchia guida effettivamente inutilizzate altrove.

## 12. Piano editoriale completo

L'agente incaricato deve scrivere personalmente tutte le guide da zero. I seguenti 21 capitoli costituiscono la base approvata. Ampliare l'indice per coprire ogni funzione scoperta durante l'inventario. Verificare tutte le voci e documentare esclusivamente il comportamento realmente disponibile.

### 01 · Per iniziare

- Cos'è Snappy, a cosa serve, concetti fondamentali e terminologia.
- Differenza tra snapshot e backup, quando usare ciascuno.
- Prima configurazione, primo snapshot e primo ripristino.
- Flusso di lavoro quotidiano consigliato.

### 02 · Interfaccia e Home

- Panoramica dell'interfaccia, navigazione e dashboard.
- Indicatori, statistiche e interpretazione di dimensioni e conteggi.
- Aggiornamento dei dati, stati di caricamento e schermata iniziale personalizzata.

### 03 · Catalogo

- Concetto di catalogo, configurazione del percorso e consultazione degli snapshot.
- Ordinamento, filtri disponibili, colonne, menu contestuali e dettagli.
- Importazione ed esportazione del catalogo.
- Caricamenti parziali, errori di accesso e azioni correttive.

### 04 · Snapshot

- Creazione, modifica, duplicazione, installazione ed eliminazione.
- Importazione, esportazione e gestione degli archivi ZIP.
- Dettagli, identificativi, metadati e copie originali conservate.
- Verifica dell'integrità e interpretazione del risultato.
- Differenze tra contenuto acquisito e contenuto locale corrente. Spiegare quali dati si usano nelle diverse operazioni.

### 05 · Cartelle e percorsi associati

- Concetto di associazione, aggiunta, rimozione e modifica dei percorsi.
- Cartelle locali, percorsi non disponibili e conseguenze sulle operazioni.
- Copia standard e verificata, conservazione dei metadati e opzioni di pulizia prima dell'installazione.
- Permessi, condivisioni e limitazioni specifiche del sistema operativo.

### 06 · Confronto e aggiornamento

- Confrontare lo snapshot con le cartelle locali.
- Leggere le differenze, distinguere file aggiunti, modificati e rimossi, consultare differenze testuali.
- Aggiornare lo snapshot e selezionare le modifiche dove supportato.
- Gestire conflitti e anomalie previsti dall'applicazione.

### 07 · Organizzazione dei dati

- Creazione, assegnazione e gestione dei tag.
- Preferiti, campi personalizzati e tipi di dati supportati.
- Esempi di classificazione e organizzazione delle configurazioni.

### 08 · Ricerca negli snapshot

- Ricerca nel catalogo, nei nomi dei file e nel contenuto.
- Ambito, testo semplice, espressioni regolari e filtri per estensione.
- Interpretazione e apertura dei risultati, impostazioni ed esempi pratici.
- Distinguere questa funzione dalla ricerca all'interno dei manuali.

### 09 · Backup e ripristino

- Backup automatici e manuali, condizioni di attivazione e contenuti effettivamente salvati.
- Backup di snapshot e cartelle locali, tipi, destinazioni e inclusione delle versioni precedenti dove prevista.
- Consultazione, filtri, ordinamento, ripristino e recupero in posizione alternativa.
- Eliminazione, conservazione e gestione dello spazio.

### 10 · Cronologia

- Consultazione del registro delle operazioni e interpretazione dei dettagli.
- Eventi registrati, incluse esecuzioni degli script e operazioni MCP dove previste.
- Distinzione tra cronologia generale e registri dedicati, conservazione e anomalie del registro.

### 11 · Introduzione agli script

- Concetti fondamentali, creazione, modifica e gestione delle definizioni.
- Importazione, esportazione, dipendenze e copie di recupero.
- Definizioni non disponibili e creazione guidata della prima automazione.

### 12 · Editor visuale degli script

- Canvas, navigazione, zoom, inserimento e collegamento dei nodi.
- Proprietà, inspector, configurazione dei campi, input e output.
- Flusso di esecuzione, condizioni e diramazioni effettivamente supportate.
- Validazione, gestione degli errori e salvataggio.
- **Riferimento completo dei nodi disponibili.** Per ciascun tipo spiegare funzione, parametri, input, output, comportamento, errori ed esempio pratico.

### 13 · Comandi e variabili

- Creazione, modifica, eliminazione e riutilizzo dei comandi.
- Parametri, variabili, ambiti disponibili, tipi di valore e sostituzione.
- Dipendenze ed esempi completi.

### 14 · Esecuzione degli script

- Avvio manuale, trigger disponibili, stato e avanzamento.
- Terminale integrato, interazioni con l'utente, output e notifiche.
- Interruzione, cronologia delle esecuzioni, diagnosi degli errori e recupero dopo un'esecuzione fallita.

### 15 · Repository degli script

- Concetto di repository, configurazione e gestione delle sorgenti.
- Consultazione dei modelli, importazione, dipendenze e aggiornamenti dove supportati.
- Verifiche prima dell'esecuzione degli script e risoluzione dei problemi.

### 16 · MCP

- Introduzione a Model Context Protocol e funzionamento dell'integrazione con Snappy.
- Configurazione, attivazione e disattivazione del server, endpoint e client supportati.
- Gestione degli accessi e implicazioni delle autorizzazioni concesse.
- **Riferimento di ogni strumento MCP disponibile**, con parametri, risultati ed eventuali effetti sui dati.
- Monitoraggio, cronologia delle richieste, lettura delle risposte e gestione degli errori.

### 17 · Impostazioni

Coprire tutte le schermate e ogni opzione disponibile.

- Applicazione, lingua, tema, scala, avvio automatico e schermata iniziale.
- Directory di lavoro, log, compressione e conservazione.
- Catalogo, snapshot, preferiti, campi personalizzati e backup.
- Ricerca, cronologia, script, MCP e informazioni sull'applicazione.

Per ogni impostazione riportare nome visualizzato, funzione, valori disponibili, valore predefinito verificato, effetti, eventuale riavvio e conseguenze operative.

### 18 · Aggiornamenti

- Versione installata e controllo manuale o automatico.
- Download, installazione e aggiornamento alla chiusura dell'applicazione.
- Errori, differenze tra piattaforme e modalità di distribuzione.

### 19 · Guide pratiche

Realizzare tutorial completi con punto di partenza, azioni, controlli intermedi e risultato verificabile.

- Salvare una configurazione funzionante e ripristinare una configurazione precedente.
- Gestire configurazioni diverse dello stesso progetto.
- Trasferire snapshot tra computer.
- Verificare le modifiche locali.
- Recuperare file da un backup.
- Organizzare un catalogo complesso.
- Creare un'automazione e riutilizzare comandi e variabili.
- Collegare un client MCP.
- Diagnosticare un problema di installazione.

### 20 · Risoluzione dei problemi

Basare le procedure sugli errori realmente gestiti da Snappy.

- Catalogo non disponibile, snapshot non caricabile, file mancanti e percorsi non validi.
- Permessi insufficienti, errori di copia e verifica dell'integrità fallita.
- Backup non disponibile e ripristino non riuscito.
- Ricerca senza risultati.
- Errori negli script, dipendenze mancanti e problemi del terminale.
- Problemi di collegamento MCP e aggiornamenti non riusciti.
- Consultazione dei log e raccolta delle informazioni utili alla diagnosi.

### 21 · Glossario

Definire almeno snapshot, catalogo, backup, installazione, ripristino, cartella associata, confronto, integrità, tag, campo personalizzato, script, nodo, trigger, comando, variabile, repository, MCP, endpoint e client. Collegare le definizioni alle procedure pertinenti.

## 13. Produzione e verifica dei contenuti

### Inventario funzionale

Esaminare viste, controller, modelli, servizi, menu contestuali, dialoghi, impostazioni, operazioni, messaggi d'errore, traduzioni, test unitari ed end-to-end e documentazione tecnica esistente. Confrontare i risultati con l'interfaccia reale.

Creare una matrice di copertura che permetta di risalire da ogni funzione al relativo articolo, inclusi i singoli nodi, strumenti MCP e opzioni.

| Funzione o azione | Percorso UI | Evidenza nel codice o test | ID articolo | IT | EN | Verifica pratica |
|---|---|---|---|---|---|---|
| Installazione snapshot | Da verificare nella UI | Da registrare durante l'inventario | snapshots.install | Da scrivere | Da scrivere | Da eseguire |

La riga è un esempio di compilazione. Completare la matrice con dati verificati e usarla per individuare lacune.

### Verifica delle procedure

Per ogni procedura controllare esistenza, percorso, nomi esatti dei controlli, prerequisiti, comportamento, risultato atteso, errori possibili e differenze tra sistemi operativi. Per le azioni che modificano file o configurazioni usare ambienti isolati e dati di prova.

Scrivere gli articoli italiani, verificarli e preparare versioni inglesi altrettanto complete e naturali, usando le etichette dell'interfaccia inglese. Verificare collegamenti e corrispondenza semantica tra lingue.

La stima iniziale è di **60–90 pagine Markdown per lingua**. È una previsione, senza quota obbligatoria né limite massimo. La copertura delle funzionalità prevale sul numero di file.

Non consegnare pagine vuote, segnaposto, TODO, articoli dimostrativi, descrizioni generiche senza istruzioni, funzioni inventate, traduzioni mancanti o moduli interi rimandati.

## 14. Build e distribuzione

### Sviluppo locale

Leggere gli originali dal pacchetto sorgente. Una modifica Markdown deve apparire alla riapertura dell'articolo senza ricompilare Snappy. Aggiornare automaticamente titoli e ricerca quando cambiano le sorgenti, evitando artefatti da sincronizzare a mano.

### Pacchetti Python

Configurare `pyproject.toml` per includere tramite setuptools Markdown, indice, immagini necessarie e dati derivati richiesti. Verificare wheel e distribuzione sorgente, inclusa la ricostruzione della wheel da quest'ultima.

### PyInstaller

Integrare la raccolta automatica dei dati dei manuali nei target esistenti e nella pipeline di release. Verificare le impostazioni in `project.mk`, la costruzione in `.mk/build.mk` e il percorso effettivamente usato dalle release.

~~~bash
make build-exe
make build-exe-onefile
~~~

Preservare la struttura interna delle risorse in entrambe le modalità. In modalità a cartella i dati sono già disponibili nella distribuzione. In modalità file singolo PyInstaller estrae i dati inclusi in una directory temporanea all'avvio. Misurare spazio temporaneo e tempo di avvio anche quando Aiuto non viene aperto. Il lazy loading del lettore non elimina il costo dell'estrazione.

Verificare Windows, Linux, macOS, bundle .app, installer e formati già distribuiti dal progetto. Provare gli artefatti senza checkout e senza connessione. Non introdurre collegamenti simbolici al repository, sincronizzazioni esterne o aggiornamenti indipendenti del manuale.

## 15. Validazione automatica e CI

Introdurre un comando dedicato, ad esempio:

~~~bash
make validate-manuals
~~~

Integrarlo nei controlli CI e prima della pubblicazione. Verificare:

- Validità del JSON, gerarchia, identificativi univoci e riferimenti alle icone.
- Esistenza dei file, copertura di entrambe le lingue e corrispondenza dei percorsi.
- Un solo titolo H1 per articolo, codifica e convenzioni dei nomi.
- Collegamenti relativi, ancore, immagini e assenza di percorsi esterni non consentiti.
- Articoli orfani o non raggiungibili, pagine vuote e segnaposto.
- Coerenza tra sorgenti e indici derivati.
- Corrispondenza degli hash dei Markdown distribuiti con quelli delle sorgenti del commit di build.

Bloccare la release in presenza di errori strutturali o traduzioni mancanti. Mantenere distinta la verifica automatica della struttura dalla revisione funzionale ed editoriale.

## 16. Test e benchmark

### Test unitari

Coprire caricamento dell'indice, identificativi, lettura UTF-8, lingua e fallback, collegamenti, immagini, ancore, ricerca e ordinamento, gestione errori, cronologia, caricamento differito e rilascio delle risorse.

### Interfaccia ed end-to-end

Aggiornare i test della vecchia pagina, in particolare `test/unit/test_help_controller.py`, `test/unit/test_help_detail_dialog.py` e `test/e2e/test_help_e2e.py`. Sostituire le verifiche di card e dialoghi con asserzioni sui contenuti effettivamente visualizzati.

1. Avviare Snappy senza aprire Aiuto e verificare che nessun articolo venga letto.
2. Aprire la guida e verificare l'introduzione. Ripetere con Aiuto impostato come schermata iniziale.
3. Espandere categorie, aprire articoli, controllare selezione e breadcrumb.
4. Cercare per titolo, corpo, più parole e accenti. Verificare ordine, estratti, evidenziazione e assenza di risultati.
5. Aprire un risultato, seguire link relativi e ancore, verificare indietro, avanti e posizione di scorrimento.
6. Verificare precedente e successivo secondo l'indice.
7. Cambiare lingua secondo il comportamento previsto, riavviare e verificare il ripristino dell'articolo.
8. Simulare articolo, traduzione, immagine e ultimo identificativo mancanti. Verificare fallback e continuità di utilizzo.
9. Verificare entrambi i temi, colore di accento, ridimensionamento, HiDPI, scala, tastiera, focus e scrollbar.
10. Avviare i pacchetti distribuiti senza sorgenti e senza rete. Consultare entrambe le lingue e usare la ricerca.

### Misurazione della memoria

Confrontare la versione di riferimento e la nuova implementazione usando stessa piattaforma, build, dati, lingua, tema, scala e sequenza riproducibile di azioni. Misurare anche prima e dopo l'apertura nella stessa sessione. Distinguere la memoria generale della dashboard da quella aggiunta dal nuovo sistema.

- Misurare memoria residente, memoria privata dove disponibile e picchi durante caricamento, ricerca, cambio pagina e uscita.
- Usare strumenti che includano le allocazioni native di Qt. Il solo tracemalloc non è sufficiente.
- Registrare separatamente il costo di widget, documento, indice e immagini, includendoli tutti nel totale.
- Eseguire più prove, registrare valori assoluti, differenze in byte, picchi, variabilità e condizioni ambientali. Se il rumore impedisce di distinguere 2 MB, affinare la misurazione prima di dichiarare il requisito rispettato.
- Verificare il rilascio delle risorse dopo l'elaborazione degli eventi Qt, distinguendo la memoria trattenuta dall'allocatore dalla crescita dovuta a riferimenti ancora attivi.

| Prova | Sequenza minima |
|---|---|
| Navigazione prolungata | 100 cambi di articolo |
| Ricerca ripetuta | 50 ricerche |
| Ciclo di vita | 20 aperture e uscite dalla sezione |
| Contenuti impegnativi | Articoli più lunghi e ogni pagina con immagini |
| Avvio | Con e senza Aiuto come pagina iniziale |

Verificare il limite anche durante la ricerca e i cambi articolo. Segnalare ogni sforamento e ogni crescita progressiva. Non dichiarare superata una prova non effettuata.

### Verifica della distribuzione

Per ogni piattaforma riportare presenza di entrambe le lingue e delle immagini, ricerca offline, corrispondenza dei file, assenza di dipendenze dal checkout, incremento della dimensione dei pacchetti, spazio temporaneo e impatto sul tempo di avvio.

## 17. Sequenza di sviluppo

### Fase 1 — Analisi completa

- [ ] Verificare checkout, dipendenze e convenzioni grafiche condivise.
- [ ] Inventariare le funzionalità e creare la matrice di copertura.
- [ ] Misurare memoria e tempi di avvio di riferimento.

### Fase 2 — Prototipo di fattibilità

- [ ] Realizzare un lettore minimale con stile Fluent e caricamento differito.
- [ ] Provare testo lungo, immagini, ricerca e rilascio del documento.
- [ ] Confrontare le strategie di ricerca e verificare il limite di 2 MB prima di consolidare l'architettura.

### Fase 3 — Infrastruttura

- [ ] Creare struttura dei manuali, indice e ManualRepository.
- [ ] Implementare lingue, fallback, validazione e generazione degli indici.

### Fase 4 — Interfaccia

- [ ] Sostituire card e dialoghi con indice, ricerca e lettore integrato.
- [ ] Implementare breadcrumb, cronologia, navigazione e ripristino dello stato.
- [ ] Verificare temi, accessibilità da tastiera e ridimensionamento.

### Fase 5 — Ricerca

- [ ] Implementare il motore selezionato, risultati, estratti ed evidenziazione.
- [ ] Verificare reattività, memoria e aggiornamento degli indici.

### Fase 6 — Manuali completi

- [ ] Scrivere tutti gli articoli italiani da zero e verificare le procedure.
- [ ] Scrivere e revisionare le versioni inglesi.
- [ ] Completare glossario, tutorial, riferimenti e collegamenti.
- [ ] Inserire solo immagini indispensabili e ottimizzate.
- [ ] Chiudere le lacune della matrice ed eseguire la revisione editoriale.

### Fase 7 — Distribuzione

- [ ] Configurare setuptools, PyInstaller e controlli CI.
- [ ] Verificare build multipiattaforma, integrità e consultazione offline.

### Fase 8 — Pulizia e consolidamento

- [ ] Eliminare codice e contenuti obsoleti della vecchia guida.
- [ ] Rimuovere solo le traduzioni senza altri utilizzatori.
- [ ] Aggiornare ed eseguire i test e verificare l'assenza di regressioni.
- [ ] Ripetere i benchmark con il corpus definitivo.
- [ ] Documentare la manutenzione e produrre il resoconto finale.

## 18. Manutenzione ed estensioni

### Istruzioni per gli autori

Preparare `snappy/manuals/README.md` per sviluppatori e agenti AI. Spiegare come aggiungere una categoria o un articolo, modificare una guida, preparare una traduzione, inserire link e immagini, rigenerare gli indici, validare il corpus, verificare la distribuzione e rispettare il budget di memoria.

La modifica di un articolo esistente richiede solo i Markdown interessati nelle due lingue. Per un nuovo articolo ordinario bastano i file localizzati e una voce nell'indice. Nessuna modifica Python o sincronizzazione manuale degli artefatti derivati.

### Aiuto contestuale futuro

Predisporre subito l'apertura per identificativo stabile. Esempi di uso futuro:

~~~python
help_controller.open_topic("snapshots.install")
help_controller.open_topic("scripts.editor")
help_controller.open_topic("mcp.configuration")
help_controller.open_topic("backups.restore")
~~~

Rientra nell'incarico corrente l'interfaccia di apertura diretta. Restano estensioni successive il tasto F1 contestuale, i pulsanti di aiuto nelle finestre di dialogo, i link da errori e impostazioni, l'accesso diretto alla guida dei singoli nodi e un eventuale sito pubblico generato dagli stessi Markdown.

## 19. Criteri di completamento

### Documentazione

- [ ] Tutti i manuali sono stati scritti da zero in italiano e inglese.
- [ ] La matrice copre tutte le funzionalità individuate e le procedure sono state verificate.
- [ ] Non rimangono segnaposto, traduzioni mancanti o riferimenti interrotti.
- [ ] I Markdown sono la sola sorgente editoriale e la documentazione tecnica rimane separata.

### Interfaccia

- [ ] Il lettore integrato ha sostituito card e finestre modali.
- [ ] L'intera pagina rispetta Fluent Widgets in entrambi i temi.
- [ ] Ricerca, collegamenti, navigazione, ripristino, ridimensionamento e tastiera funzionano.
- [ ] L'apertura diretta tramite identificativo è disponibile.

### Prestazioni

- [ ] Nessun contenuto viene caricato prima dell'effettiva apertura.
- [ ] Un solo articolo viene mantenuto renderizzato e le immagini sono ridotte al minimo.
- [ ] Il limite aggiuntivo complessivo di 2.000.000 byte è rispettato e documentato.
- [ ] Le prove prolungate non mostrano perdite o crescita progressiva.

### Distribuzione e qualità

- [ ] I pacchetti Python e le due modalità PyInstaller includono automaticamente tutte le risorse.
- [ ] Il funzionamento offline e la corrispondenza con Git sono stati verificati sulle piattaforme supportate.
- [ ] Test e validazione sono integrati nella CI e i controlli del progetto sono superati.
- [ ] Non sono emerse regressioni e la manutenzione è documentata.

### Resoconto richiesto all'agente incaricato

Alla consegna riportare architettura realizzata, categorie e articoli per lingua, copertura funzionale, numero e peso delle immagini, dimensione del corpus, incremento dei pacchetti, benchmark di memoria, tempi di avvio, piattaforme provate, test e validazioni, eventuali limitazioni residue e verifiche non eseguibili.

**La consegna è completa solo quando il manuale è realmente utilizzabile dagli utenti di Snappy**, con procedure aggiornate, contenuti bilingui, interfaccia Fluent, consultazione offline e prestazioni misurate. Il solo sviluppo dell'infrastruttura non conclude l'incarico.
