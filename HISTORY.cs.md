# Historie změn

## 2026.12.002

- Glóbus se otáčí (jednou za tři minuty) a útoky letí po obloucích z jednotlivých zemí domů, tím častěji, čím víc jich
  země za posledních 24 hodin má; na veřejné obrazovce, která domov nezná, se ze země šíří kruhy. Je to obraz počtů, ne
  jednotlivých útoků. Seznam ukazuje šest zemí s nejvíce útoky a zvýrazňuje tu, která je právě vpředu.
  Asi 15 snímků za sekundu, na skryté stránce a v noci se nekreslí nic; `--weak` nechává nehybnou plochou mapu a zařízení
  s omezenými animacemi nehybný glóbus.
- Na dashboardu se nic nevyplňuje: bez Sentinelu ukáže QR kód a kód. Aplikace ho naskenuje, nebo správce kód opíše v
  Sentinelu („Přidat displej“); obrazovka, která ho ukázala, je spárovaná. Další Sentinel se přidá po stisku **+** na
  spárované plné obrazovce. Potřebuje Sentinel Commander 2026.12.203.
- Balíček poskytuje HTTPS v místní síti s vlastním certifikátem (`tls`, `local_port`); stávající konfigurace zůstává.
  Dashboard se po dobu běhu ohlašuje přes mDNS (potřebuje `avahi-utils`).
- Příkazy `sentinels` a `forget`.
- Aplikace pro Android TV: najde dashboard v místní síti, s jeho vlastním certifikátem funguje po jednom potvrzení
  otisku, nabízí své aktualizace z repozitáře autora a má verzi dashboardu. Na televizi zatím nevyzkoušeno.
- Požadavky z několika adres už nezabrání novému displeji získat kód; chybné pokusy se omezují každé síti zvlášť
  (IPv6 /64 se počítá jako jedna).

## 2026.12.001

- Malá aplikace pro Android TV, která ukazuje stránku (APK přiložené u vydání); na televizi zatím nevyzkoušená.
- Novou obrazovku lze schválit ze Sentinelu: ukáže QR kód a kód, člověk potvrdí, která obrazovka žádá.
- První verze: obrazovka jen pro čtení nad jedním nebo více Sentinely pro televizi, tablet nebo prohlížeč.
- Plný a veřejný režim, spárování obrazovky kódem potvrzeným z příkazové řádky, odebrání.
- Na šířku i na výšku, noční hodiny, stojící mapa pro slabá zařízení, pruh u nového kritického nálezu, česky a anglicky.
- Místní ukázka s vymyšlenými daty.
- Sentinel čte jedním dotazem (`GET /api/display`, `ETag`) s klíčem jen pro obrazovku; starší Sentinel čte po částech
  jako dřív. Mezi nálezy stejné závažnosti jdou první ty nejnovější.
