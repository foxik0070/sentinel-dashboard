'use strict';
// Sentinel sends the person here with the signed approval after the #, so it reaches no log. Nothing is paired until the
// person has seen which screen asks and pressed the button.
const T = {
  cs: { title: 'Potvrzení obrazovky', warn: 'Potvrďte, jen když tento kód svítí na obrazovce, kterou máte před sebou.', code: 'Kód', name: 'Název', mode: 'Režim', public: 'veřejná (bez jmen a adres)', full: 'plná (jména strojů a nálezy)', from: 'Data ze Sentinelu', by: 'Schvaluje', asking: 'Žádá obrazovka', ago: 'před', ok: 'Potvrdit obrazovku', done: 'Hotovo, obrazovka se během chvíle přihlásí.', bad: 'Schválení neplatí: kód je neznámý, použitý nebo prošlý. Začněte znovu v Sentinelu.', slow: 'Příliš mnoho pokusů, počkejte minutu.' },
  en: { title: 'Confirm the display', warn: 'Confirm only when this code is on a screen in front of you.', code: 'Code', name: 'Name', mode: 'Mode', public: 'public (no names, no addresses)', full: 'full (machine names and findings)', from: 'Data of the Sentinel', by: 'Approved by', asking: 'The screen that asks', ago: 'ago:', ok: 'Confirm the display', done: 'Done, the display signs in within a moment.', bad: 'The approval is not valid: unknown, used or expired code. Start again in Sentinel.', slow: 'Too many attempts, wait a minute.' },
};
const t = T[navigator.language.startsWith('cs') ? 'cs' : 'en'];
const box = document.getElementById('box');
const assertion = location.hash.slice(1);
history.replaceState(null, '', location.pathname);

function el(tag, text, cls) {
  const e = document.createElement(tag);
  e.textContent = text;
  if (cls) e.className = cls;
  return e;
}
const show = (...children) => box.replaceChildren(el('h1', t.title), ...children);
const send = url => fetch(url, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ assertion }) });
const failed = r => show(el('p', r.status === 429 ? t.slow : t.bad, 'warn'));

async function start() {
  const r = await send('/v1/approve');
  if (!r.ok) return failed(r);
  const a = await r.json(), list = document.createElement('dl');
  for (const [label, value] of [[t.code, a.code], [t.asking, `${a.display.address} · ${t.ago} ${a.display.age_s} s · ${a.display.browser}`],
    [t.name, a.name], [t.mode, t[a.mode]], [t.from, a.sentinel], [t.by, a.by]]) list.append(el('dt', label), el('dd', value));
  const button = el('button', t.ok);
  button.onclick = async () => {
    button.disabled = true;
    const done = await send('/v1/approve/confirm');
    if (done.ok) show(el('p', t.done)); else failed(done);
  };
  show(el('p', t.warn, 'warn'), list, button);
}
if (assertion) start(); else show(el('p', t.bad, 'warn'));
