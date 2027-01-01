'use strict';
// Texts of the page. plural() picks by the Czech rule (1, 2-4, other); English uses the first and the last.
const TEXTS = {
  cs: {
    critical: ['kritický nález', 'kritické nálezy', 'kritických nálezů'], high: ['vysoký nález', 'vysoké nálezy', 'vysokých nálezů'],
    highWord: ['vysoký', 'vysoké', 'vysokých'], others: ['a {n} další', 'a {n} další', 'a {n} dalších'],
    offline: ['stroj neodpovídá', 'stroje neodpovídají', 'strojů neodpovídá'], service: ['služba nejede', 'služby nejedou', 'služeb nejede'],
    ok: 'Vše\nv pořádku', waiting: 'Čekám\nna data', silent: '{name}\nneodpovídá', silentMany: '{n} Sentinely\nneodpovídají',
    key: '{name}\nklíč odmítnut', cert: '{name}\nchybný certifikát', rest: '{medium} a {low}, nespěchá', medium: ['{n} střední', '{n} střední', '{n} středních'], low: ['{n} nízký', '{n} nízké', '{n} nízkých'],
    elsewhere: ['kritický jinde', 'kritické jinde', 'kritických jinde'], lastState: '{name}: poslední stav ze {time}',
    connected: 'spojeno · před {age}', age: 'před {age}', notAnswering: 'neodpovídá od {time}', keyShort: 'klíč odmítnut',
    certShort: 'chybný certifikát', connecting: 'připojuji',
    serious: 'Vážné nálezy', moreSerious: 'Další vážné nálezy', none: 'Žádný otevřený.', stateFrom: 'stav ze {time}', isNew: 'nový',
    noData: 'bez dat od {time}', newCritical: 'Nový kritický nález', newCriticals: ['{n} nový kritický nález', '{n} nové kritické nálezy', '{n} nových kritických nálezů'],
    machines: 'Stroje · {on} z {total} online', allFine: 'všechny v pořádku', silentCount: ['{n} neodpovídá', '{n} neodpovídají', '{n} neodpovídá'],
    duty: 'Služba dnes', tomorrow: 'zítra {name}', taken: 'obsazena', nobody: 'nikdo', unread: 'plán se nepodařilo přečíst',
    services: 'Služby', disks: 'Disky', temps: 'Teploty', online: 'Online', disk: 'disk {n}', machine: 'stroj {n}', serviceDown: 'nejede',
    serviceDownFor: 'nejede {age}', running: '{up} z {total} běží',
    attacks: 'útoků dnes', attacksDetail: 'za hodinu {hour}, včera touto dobou {yesterday}', ago24: 'před 24 h', now: 'teď',
    from7: 'Odkud, za 7 dní', from24: 'Odkud, za 24 hodin',
    kinds: { disk: 'Plný disk', offline: 'Stroj neodpovídá', backup: 'Stará záloha', service: 'Služba', vulnerability: 'Zranitelnost', login: 'Přihlášení', files: 'Změněné soubory', attack: 'Útok', other: 'Nález' },
    claimTitle: 'Připojte Sentinel', claimConsole: 'První Sentinel se připojuje jen kódem z konzole serveru dashboardu. Spusťte na něm tento příkaz a kód zadejte v Sentinelu na webu po volbě „Přidat displej“:', claimText: 'Naskenujte QR kód aplikací Sentinel, nebo v Sentinelu na webu zvolte „Přidat displej“ a zadejte tento kód. Kód platí 10 minut a obnovuje se sám.', claimNoQr: 'QR kód se ukáže, když tuto stránku otevřete na síťové adrese dashboardu.', addSentinel: 'Přidat Sentinel', addFull: 'Víc Sentinelů už přidat nejde.', back: 'Zpět', pairTitle: 'Nová obrazovka', pairSentinel: 'Kód platí 10 minut. Správce ho opíše v Sentinelu na stránce /dashboard/approve, nebo potvrdí na serveru dashboardu:', pairCode: 'Kód platí 10 minut. Správce ho potvrdí na serveru dashboardu:', pairWait: 'Získávám kód…', pairFull: 'Teď je otevřeno moc kódů, zkusím to znovu za minutu.',
    offlineStrip: 'Obrazovka nemá spojení od {time}',
  },
  en: {
    critical: ['critical finding', 'critical findings', 'critical findings'], high: ['high finding', 'high findings', 'high findings'],
    highWord: ['high', 'high', 'high'], others: ['and {n} other', 'and {n} others', 'and {n} others'],
    offline: ['machine is offline', 'machines are offline', 'machines are offline'], service: ['service is down', 'services are down', 'services are down'],
    ok: 'All\nis well', waiting: 'Waiting\nfor data', silent: '{name}\ndoes not answer', silentMany: '{n} Sentinels\ndo not answer',
    key: '{name}\nkey refused', cert: '{name}\nwrong certificate', rest: '{medium} and {low}, no hurry', medium: ['{n} medium', '{n} medium', '{n} medium'], low: ['{n} low', '{n} low', '{n} low'],
    elsewhere: ['critical elsewhere', 'critical elsewhere', 'critical elsewhere'], lastState: '{name}: last state of {time}',
    connected: 'connected · {age} ago', age: '{age} ago', notAnswering: 'no answer since {time}', keyShort: 'key refused',
    certShort: 'wrong certificate', connecting: 'connecting',
    serious: 'Serious findings', moreSerious: 'More serious findings', none: 'None open.', stateFrom: 'as of {time}', isNew: 'new',
    noData: 'no data since {time}', newCritical: 'New critical finding', newCriticals: ['{n} new critical finding', '{n} new critical findings', '{n} new critical findings'],
    machines: 'Machines · {on} of {total} online', allFine: 'all of them fine', silentCount: ['{n} offline', '{n} offline', '{n} offline'],
    duty: 'On duty today', tomorrow: 'tomorrow {name}', taken: 'covered', nobody: 'nobody', unread: 'the plan could not be read',
    services: 'Services', disks: 'Disks', temps: 'Temps', online: 'Online', disk: 'disk {n}', machine: 'machine {n}', serviceDown: 'down',
    serviceDownFor: 'down {age}', running: '{up} of {total} running',
    attacks: 'attacks today', attacksDetail: '{hour} in the last hour, {yesterday} by this time yesterday', ago24: '24 h ago', now: 'now',
    from7: 'From where, 7 days', from24: 'From where, 24 hours',
    kinds: { disk: 'Full disk', offline: 'Machine offline', backup: 'Old backup', service: 'Service', vulnerability: 'Vulnerability', login: 'Login', files: 'Changed files', attack: 'Attack', other: 'Finding' },
    claimTitle: 'Connect a Sentinel', claimConsole: 'The first Sentinel is connected only with a code from the console of the dashboard server. Run this command there and type the code in Sentinel on the web under "Add a display":', claimText: 'Scan the QR code with the Sentinel application, or choose "Add a display" in Sentinel on the web and type this code. The code is valid for 10 minutes and renews itself.', claimNoQr: 'The QR code appears when this page is opened by the network address of the dashboard.', addSentinel: 'Add a Sentinel', addFull: 'No more Sentinels can be added.', back: 'Back', pairTitle: 'New display', pairSentinel: 'The code is valid for 10 minutes. An administrator types it in Sentinel at /dashboard/approve, or approves it on the dashboard server:', pairCode: 'The code is valid for 10 minutes. An administrator approves it on the dashboard server:', pairWait: 'Getting a code…', pairFull: 'Too many codes are open, trying again in a minute.',
    offlineStrip: 'The display has had no connection since {time}',
  },
};
let LANG = (navigator.language || '').startsWith('cs') ? 'cs' : 'en';
const fill = (s, v = {}) => s.replace(/\{(\w+)\}/g, (_, k) => v[k]);
const tr = (key, v) => fill(TEXTS[LANG][key], v);
const plural = (key, n, v = {}) => fill(TEXTS[LANG][key][n === 1 ? 0 : n >= 2 && n <= 4 ? 1 : 2], { n, ...v });
