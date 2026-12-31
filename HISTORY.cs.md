# Historie změn

## 2026.12.001

- Malá aplikace pro Android TV, která ukazuje stránku (APK přiložené u vydání); na televizi zatím nevyzkoušená.
- Novou obrazovku lze schválit ze Sentinelu: ukáže QR kód a kód, člověk potvrdí, která obrazovka žádá.
- První verze: obrazovka jen pro čtení nad jedním nebo více Sentinely pro televizi, tablet nebo prohlížeč.
- Plný a veřejný režim, spárování obrazovky kódem potvrzeným z příkazové řádky, odebrání.
- Na šířku i na výšku, noční hodiny, stojící mapa pro slabá zařízení, pruh u nového kritického nálezu, česky a anglicky.
- Místní ukázka s vymyšlenými daty.
- Sentinel čte jedním dotazem (`GET /api/display`, `ETag`) s klíčem jen pro obrazovku; starší Sentinel čte po částech
  jako dřív. Mezi nálezy stejné závažnosti jdou první ty nejnovější.
