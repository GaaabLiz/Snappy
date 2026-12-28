# Snappy Scripts core

Il core Scripts raccoglie il modello di dominio e i servizi indipendenti dall’interfaccia. `domain` definisce le risorse; `serialization` e `validation` ne gestiscono formato e controlli. `definitions.store`, `definitions.journal` e `definitions.draft` curano archivio, transazioni e bozze. `dependencies` descrive le relazioni tra risorse; `graph` contiene porte e collegamenti del grafo. `storage.paths` centralizza i percorsi gestiti.

Questi moduli non dipendono da Qt. Controller e viste li usano tramite i rispettivi servizi.
