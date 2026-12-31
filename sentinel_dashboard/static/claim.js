'use strict';
// Where the QR code of a new display leads when a plain camera reads it: what to do next. Nothing is sent from here.
const T = {
  cs: { title: 'Připojit tento displej', app: 'V telefonu otevřete aplikaci Sentinel, zvolte „Více → Přidat displej“ a naskenujte QR kód na displeji.', web: 'Nebo se přihlaste do Sentinelu na webu jako správce, zvolte „Přidat displej“ a zadejte kód:', nocode: 'Nebo se přihlaste do Sentinelu na webu jako správce, zvolte „Přidat displej“ a zadejte kód z displeje.' },
  en: { title: 'Connect this display', app: 'Open the Sentinel application on your phone, choose "More → Add a display" and scan the QR code on the display.', web: 'Or sign in to Sentinel on the web as an administrator, choose "Add a display" and type the code:', nocode: 'Or sign in to Sentinel on the web as an administrator, choose "Add a display" and type the code of the display.' },
};
const t = T[navigator.language.startsWith('cs') ? 'cs' : 'en'];
const code = new URLSearchParams(location.hash.slice(1)).get('c') || '';
history.replaceState(null, '', location.pathname);

function el(tag, text, cls) {
  const e = document.createElement(tag);
  e.textContent = text;
  if (cls) e.className = cls;
  return e;
}
const known = /^[A-Z0-9]{8}$/.test(code);
document.getElementById('box').replaceChildren(el('h1', t.title), el('p', t.app), el('p', known ? t.web : t.nocode),
  ...(known ? [el('p', `${code.slice(0, 4)}-${code.slice(4)}`, 'code')] : []));
