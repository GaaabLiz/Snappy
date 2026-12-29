# Core Catalogo

`snappy.core.catalogue` contiene il dominio `SnapshotInput` e i servizi `commands`, `backups`, `transfers`, `associations`, `configuration`, `statistics` e `custom_fields`. I servizi svolgono operazioni applicative sul catalogo, mentre `snappy.core.snap` fornisce le primitive di snapshot.

Il model converte i form in `SnapshotInput` tramite `model.catalogue.forms`. Controller e model compongono i servizi con dipendenze esplicite. Nei comandi, le dipendenze Scripts sono iniettate soltanto per escludere dalle copie le directory di recupero degli script. L’importazione di un intero catalogo restituisce un report con gli elementi importati, ignorati e falliti. Le impostazioni vengono lette dal model `catalogue`. Le risorse remote vengono create solo su richiesta esplicita.
