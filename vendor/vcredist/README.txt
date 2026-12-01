# Visual C++ Runtime 2015-2022 (x64)

DLL del runtime ridistribuibile Microsoft Visual C++ 2015-2022, versione
14.44.35211.0, usate da CTranslate2 in modalità portabile.

`setup.ps1` li copia in `runtime\python\` solo se il PC non ha già il runtime
VC++ di sistema: prima controlla `C:\Windows\System32`, quindi usa questa
cartella come fallback (nessuna installazione di sistema, nessun admin).

La ridistribuzione di questi file è consentita insieme all'applicazione
("Microsoft Visual C++ Redistributable – Distributable Code").
