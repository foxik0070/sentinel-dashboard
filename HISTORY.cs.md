# Historie změn

## 2027.01.002

- Po restartu služby displej znovu ukáže a ozvučí první nový kritický nález.
- Kritický nález, který se vrátí, se ohlásí i po změně jazyka displeje.
- Chybná předání a schválení poslaná najednou už neobejdou limit pokusů a nezdrží předání od někoho jiného.
- Změněný připnutý certifikát se hlásí jako chybný certifikát, ne jako Sentinel, který neodpovídá.
- Dva Sentinely už na veřejném displeji nedostanou stejný popisek.
- Při přidávání Sentinelu se displej ptá dál: neukáže falešně „Obrazovka nemá spojení“ a nový kritický nález obrazovku
  přidávání oznámí červený pruh se zvukem, obrazovka zůstane.
- Stránka se sama obnoví jen tehdy, když služba odpovídá, takže nezůstane na chybové stránce proxy.
- Poškozené požadavky dostanou odmítnutí místo vnitřní chyby.
- Jazyk textů nálezů je správný i tehdy, když první Sentinel displeje už není v nastavení.
- Jeden Sentinel zapsaný dvěma způsoby (velikost písmen, `:443`) se nepřipojí dvakrát.

## 2027.01.001

- Dvojmístný a vyšší počet už nevytlačí text vedle čísla z panelu.
- `sentinel-dashboard edit ID` změní název, jazyk, rozložení, noční hodiny, zvuk a Sentinely spárovaného displeje bez
  nového párování.
- `claim_from_console = yes`: první Sentinel lze připojit jen jednorázovým kódem z `sentinel-dashboard claim-code`, takže
  ho nikdo jiný v síti nepřipojí dřív svým.
- Předaný Sentinel, jehož odpověď přijde po částech, už není odmítnut.
- `forget` odebere Sentinel i z displejů a jeho id se už nikdy nepřidělí: displej, i veřejný, mohl začít ukazovat data
  dalšího Sentinelu.
- V CI běží testy a ruff.

## 2026.12.006

- S více Sentinely už to, co vypne ten řídící (zvuk, panely nálezů a strojů), neumlčí ani neschová poplachy ostatních.
- Párování: kód, který vyprší během ověřování předaného Sentinelu, nic neuloží (dřív Sentinel zůstal se zrušeným
  klíčem a nový kód ho už předat nedovolil); kód použitý v poslední chvíli displej ještě spáruje.

## 2026.12.005

- Nastavení displeje se dělá v Sentinelu („Displeje“, chce Sentinel Commander 2026.12.204): jazyk, velikost textu,
  otáčení glóbu a pulsy útoků, úsporný režim, které panely se zobrazují, veřejný režim, noční hodiny a zvuk. Změna se
  ukáže s dalším dotazem; displej dál jen čte. Při více Sentinelech platí ten, který displej přidal první. Veřejný režim
  odtud displej jen zpřísní a vydrží restart. Starší Sentinel nic nemění.
- Párování: jeden ztracený dotaz už nevymění kód na obrazovce (spolu s ním se ztratilo i jeho schválení).

## 2026.12.004

- Aplikace pro Android TV: postava Sentinel Dashboard na banneru, ikoně a úvodních obrazovkách, barvy stránky a
  vyplněné zvýraznění tlačítka vybraného ovladačem.

## 2026.12.003

- Opraveno: na Android TV se párovací obrazovka i dashboard kreslily dvojnásobně velké, mimo obrazovku.
- Dashboard používá rozlišení a tvar obrazovky: bez černých pruhů, glóbus a QR kód se kreslí v bodech zařízení
  (ve 4K se glóbus překresluje po 0,4 s, aby zátěž zůstala nízká).
- Aplikace pro Android TV: spolehlivější hledání dashboardu v síti (přednost má IPv4 před link-local adresou,
  opakované zjišťování adresy, Wi-Fi multicast lock).
- Dashboard se ohlašuje i tehdy, když se `avahi-utils` doinstaluje za jeho běhu.
- INSTALL: první instalace balíčku službu spustí.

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
