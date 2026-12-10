import { state, emit } from './state.js';
import { apriEditorTypst, apriGestioneImmagini, apriAggiungiMateriale } from './modifica-pdf.js';

const scroller = document.getElementById('scroller');
const pagine = document.getElementById('pagine');
const contenuto = document.getElementById('contenuto');
const area = document.getElementById('area');
const barra = document.getElementById('barra');
const zoomMeno = document.getElementById('zoomMeno');
const zoomPiu = document.getElementById('zoomPiu');
const zoomLabel = document.getElementById('zoomLabel');
const pagInput = document.getElementById('pagInput');
const pagTot = document.getElementById('pagTot');
const cercaBtn = document.getElementById('cercaBtn');
const ricercaRiga = document.getElementById('ricerca');
const cercaInput = document.getElementById('cercaInput');
const cercaConta = document.getElementById('cercaConta');
const msg = document.getElementById('msg');
const bolla = document.getElementById('bolla');

// ---- Visualizzatore PDF (PDF.js: file pdf.min.mjs e pdf.worker.min.mjs accanto ad app.py) ----
const MAX_W = 960;      // larghezza massima di una pagina a zoom 100% (pixel CSS)
const MAX_PIXEL = 16e6; // area massima di un canvas (limite di Safari)
const MSG_INIZIALE = msg.textContent;
let pdfjs = null, pdfCorrente = null, tokenPdf = 0, osservatore = null;

// ---- Motore PDF.js ----

async function caricaPdfjs() {
  if (!pdfjs) {
    const lib = await import('/pdf.min.mjs');
    lib.GlobalWorkerOptions.workerSrc = '/pdf.worker.min.mjs';
    pdfjs = lib;
  }
  return pdfjs;
}

export function nascondiPdf() {
  tokenPdf++;
  if (osservatore) {
    osservatore.disconnect();
    osservatore = null;
  }
  if (pdfCorrente) {
    pdfCorrente.destroy();
    pdfCorrente = null;
  }
  pagine.innerHTML = '';
  scroller.hidden = true;
  bollaPronta = false;
  impostaBollaCentrata(true); // senza PDF la bolla torna al centro dell'area
  barra.hidden = true;
  chiudiRicerca();
  chiudiMenu();
  msg.textContent = MSG_INIZIALE;
  msg.classList.remove('caricando', 'errore'); // ferma la bolla che si gonfia
  msg.style.display = 'flex';
}

export async function mostraPdf(url) {
  nascondiPdf();
  const token = tokenPdf;
  msg.textContent = 'Caricamento…';
  msg.classList.add('caricando'); // mostra la bolla che si gonfia sopra il testo
  try {
    const lib = await caricaPdfjs();
    const doc = await lib.getDocument({ url }).promise;
    if (token !== tokenPdf) {
      doc.destroy();
      return;
    }
    pdfCorrente = doc;
    osservatore = new IntersectionObserver(osserva, { root : scroller, rootMargin : '100% 0px' });
    scroller.hidden = false;
    scroller.scrollTop = 0;
    scroller.focus({ preventScroll : true });
    msg.classList.remove('caricando');
    msg.style.display = 'none';
    barra.hidden = false;
    pagTot.textContent = '/ ' + doc.numPages;
    pagInput.value = '1';
    aggiornaZoom();
    impostaBollaCentrata(false); // con un PDF la bolla scende in basso
    for (let n = 1; n <= doc.numPages; n++) {
      const page = await doc.getPage(n);
      if (token !== tokenPdf)
        return;
      const vp = page.getViewport({ scale : 1 });
      creaPagina(n, vp.width, vp.height);
    }
    bollaPronta = true; // a pagine create l'altezza e definitiva e la bolla puo sollevarsi a fine PDF
    aggiornaBolla();
  } catch (e) {
    if (token !== tokenPdf)
      return;
    scroller.hidden = true;
    bollaPronta = false;
    console.error('Apertura del PDF non riuscita:', url, e);
    impostaBollaCentrata(true);
    msg.classList.remove('caricando');
    msg.classList.add('errore'); // testo piu piccolo: non e un titolo
    msg.style.display = 'flex';
    msg.textContent = pdfjs ? 'Impossibile aprire questo PDF' : 'Libreria PDF.js non trovata: metti pdf.min.mjs e pdf.worker.min.mjs accanto ad app.py';
  }
}

// Ogni pagina e un segnaposto con le proporzioni giuste; viene disegnata solo quando e vicina alla vista
function creaPagina(n, w, h) {
  const el = document.createElement('div');
  el.className = 'pagina';
  el.style.aspectRatio = w + ' / ' + h;
  const canvas = document.createElement('canvas');
  el.appendChild(canvas);
  pagine.appendChild(el);
  el._p = { num : n, canvas, task : null, stato : 'vuota', gen : 0 };
  osservatore.observe(el);
}

function osserva(entries) {
  for (const en of entries) {
    const p = en.target._p;
    if (en.isIntersecting)
      disegnaPagina(p);
    else
      rilasciaPagina(p);
  }
}

async function disegnaPagina(p) {
  const doc = pdfCorrente;
  if (!doc || p.stato !== 'vuota')
    return;
  const gen = ++p.gen;
  p.stato = 'disegno';
  try {
    const page = await doc.getPage(p.num);
    if (gen !== p.gen)
      return;
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    const base = page.getViewport({ scale : 1 });
    let scala = (MAX_W * zoom * dpr) / base.width;
    const pixel = base.width * scala * base.height * scala;
    if (pixel > MAX_PIXEL)
      scala *= Math.sqrt(MAX_PIXEL / pixel); // limite dei canvas del browser
    const vp = page.getViewport({ scale : scala });
    p.canvas.width = Math.floor(vp.width);
    p.canvas.height = Math.floor(vp.height);
    p.task = page.render({ canvasContext : p.canvas.getContext('2d'), viewport : vp });
    await p.task.promise;
    if (gen === p.gen)
      p.stato = 'pronta';
  } catch (e) {
    if (gen === p.gen)
      p.stato = 'vuota';
  }
}

function rilasciaPagina(p) {
  p.gen++;
  if (p.task) {
    try {
      p.task.cancel();
    } catch (e) {
    }
    p.task = null;
  }
  p.canvas.width = 0; // libera la memoria delle pagine lontane
  p.canvas.height = 0;
  p.stato = 'vuota';
}

// ---- Zoom ----
const ZOOM_STEPS = [ 0.5, 0.75, 1, 1.25, 1.5, 2, 2.5, 3 ];
let zoom = 1;

function aggiornaZoom() {
  zoomLabel.textContent = Math.round(zoom * 100) + '%';
  zoomMeno.disabled = zoom <= ZOOM_STEPS[0];
  zoomPiu.disabled = zoom >= ZOOM_STEPS[ZOOM_STEPS.length - 1];
}

function cambiaZoom(verso) {
  if (!osservatore)
    return;
  const i = ZOOM_STEPS.indexOf(zoom);
  const nuovo = ZOOM_STEPS[Math.min(ZOOM_STEPS.length - 1, Math.max(0, i + verso))];
  if (nuovo === zoom)
    return;
  // si resta sul punto del documento che era al centro della vista
  const h0 = pagine.offsetHeight;
  const rapporto = h0 ? (scroller.scrollTop + scroller.clientHeight / 2 - pagine.offsetTop) / h0 : 0;
  zoom = nuovo;
  pagine.style.setProperty('--zoom', zoom);
  scroller.scrollTop = pagine.offsetTop + rapporto * pagine.offsetHeight - scroller.clientHeight / 2;
  // le pagine vengono ridisegnate alla nuova risoluzione
  for (const el of pagine.children) {
    rilasciaPagina(el._p);
    osservatore.unobserve(el);
    osservatore.observe(el);
  }
  aggiornaZoom();
  aggiornaPaginaCorrente();
}

zoomMeno.onclick = () => cambiaZoom(-1);
zoomPiu.onclick = () => cambiaZoom(1);

// ---- Paginazione ----

function paginaCorrente() {
  const els = pagine.children;
  if (!els.length)
    return 1;
  const y = scroller.scrollTop + scroller.clientHeight / 2;
  let lo = 0, hi = els.length - 1;
  while (lo < hi) {
    const mid = (lo + hi + 1) >> 1;
    if (els[mid].offsetTop <= y)
      lo = mid;
    else
      hi = mid - 1;
  }
  return lo + 1;
}

function aggiornaPaginaCorrente() {
  if (document.activeElement !== pagInput)
    pagInput.value = paginaCorrente();
}

function vaiAPagina() {
  const n = parseInt(pagInput.value, 10);
  const tot = pagine.children.length;
  if (isNaN(n) || !tot) {
    pagInput.value = paginaCorrente();
    return;
  }
  const k = Math.min(Math.max(n, 1), tot);
  scroller.scrollTo({ top : Math.max(0, pagine.children[k - 1].offsetTop - 12) });
  pagInput.value = k;
  pagInput.select();
}

pagInput.addEventListener('focus', () => pagInput.select());
pagInput.addEventListener('blur', aggiornaPaginaCorrente);
pagInput.addEventListener('keydown', (e) => {
  if (e.key === 'Enter')
    vaiAPagina();
  else if (e.key === 'Escape')
    pagInput.blur();
});

// ---- Ricerca nel testo ----

let tokenRicerca = 0;
let risultati = [], indiceRis = -1, termineRis = '';

// minuscolo e senza accenti, mantenendo la stessa lunghezza del testo originale
function normalizza(s) {
  let out = '';
  for (let i = 0; i < s.length; i++) {
    const c = s[i];
    out += /\s/.test(c) ? ' ' : (c.normalize('NFD')[0] || c).toLowerCase().charAt(0);
  }
  return out;
}

async function testoPagina(doc, n) {
  const cache = doc.__testi || (doc.__testi = {});
  if (cache[n])
    return cache[n];
  const page = await doc.getPage(n);
  const vp = page.getViewport({ scale : 1 });
  const tc = await page.getTextContent();
  let testo = '';
  const items = [];
  for (const it of tc.items) {
    if (typeof it.str !== 'string')
      continue;
    items.push({ start : testo.length, len : it.str.length, t : it.transform, w : it.width, h : it.height });
    testo += it.str;
    if (it.hasEOL)
      testo += ' ';
  }
  return (cache[n] = { norm : normalizza(testo), items, vp });
}

// rettangoli (in % della pagina) che coprono testo[da, a)
function rettangoli(d, da, a) {
  const out = [];
  for (const it of d.items) {
    const iA = it.start, iB = it.start + it.len;
    if (iA >= a)
      break;
    if (iB <= da || !it.len || !(it.w > 0))
      continue;
    const s = (Math.max(da, iA) - iA) / it.len, e = (Math.min(a, iB) - iA) / it.len;
    const [ta, tb, tc, td, tx, ty] = it.t;
    const lu = Math.hypot(ta, tb) || 1, la = Math.hypot(tc, td) || 1;
    const ux = ta / lu, uy = tb / lu, vx = tc / la, vy = td / la;
    const punto = (k, su) => d.vp.convertToViewportPoint(tx + ux * it.w * k + vx * it.h * su, ty + uy * it.w * k + vy * it.h * su);
    const pts = [ punto(s, -0.2), punto(e, -0.2), punto(e, 0.85), punto(s, 0.85) ];
    const xs = pts.map(q => q[0]), ys = pts.map(q => q[1]);
    const x0 = Math.min(...xs), y0 = Math.min(...ys);
    out.push({ x : x0 / d.vp.width * 100, y : y0 / d.vp.height * 100, w : (Math.max(...xs) - x0) / d.vp.width * 100, h : (Math.max(...ys) - y0) / d.vp.height * 100 });
  }
  return out;
}

function pulisciEvidenziazioni() { pagine.querySelectorAll('.hl').forEach(e => e.remove()); }

async function cerca() {
  const doc = pdfCorrente;
  const termine = cercaInput.value.trim();
  const token = ++tokenRicerca;
  pulisciEvidenziazioni();
  risultati = [];
  indiceRis = -1;
  termineRis = termine;
  if (!doc || !termine) {
    cercaConta.textContent = '';
    return;
  }
  cercaConta.textContent = 'Cerco…';
  const q = normalizza(termine);
  const trovati = [];
  try {
    for (let n = 1; n <= doc.numPages; n++) {
      const d = await testoPagina(doc, n);
      if (token !== tokenRicerca)
        return;
      let i = d.norm.indexOf(q);
      while (i !== -1) {
        trovati.push({ pagina : n, rects : rettangoli(d, i, i + q.length), els : [] });
        i = d.norm.indexOf(q, i + q.length);
      }
    }
  } catch (e) {
    if (token === tokenRicerca)
      cercaConta.textContent = 'Ricerca non riuscita';
    return;
  }
  if (token !== tokenRicerca)
    return;
  risultati = trovati;
  if (!risultati.length) {
    cercaConta.textContent = 'Nessun risultato';
    return;
  }
  for (const r of risultati) {
    const el = pagine.children[r.pagina - 1];
    r.els = r.rects.map(rc => {
      const h = document.createElement('div');
      h.className = 'hl';
      h.style.left = rc.x + '%';
      h.style.top = rc.y + '%';
      h.style.width = rc.w + '%';
      h.style.height = rc.h + '%';
      el.appendChild(h);
      return h;
    });
  }
  // si parte dal primo risultato dalla pagina che si sta guardando in poi
  const corrente = paginaCorrente();
  const primo = risultati.findIndex(r => r.pagina >= corrente);
  mostraRisultato(primo === -1 ? 0 : primo);
}

function mostraRisultato(i) {
  if (risultati[indiceRis])
    risultati[indiceRis].els.forEach(e => e.classList.remove('corrente'));
  indiceRis = i;
  const r = risultati[i];
  r.els.forEach(e => e.classList.add('corrente'));
  cercaConta.textContent = (i + 1) + ' di ' + risultati.length;
  const rc = r.rects[0];
  if (!rc)
    return;
  const el = pagine.children[r.pagina - 1];
  const y = el.offsetTop + rc.y / 100 * el.offsetHeight;
  const x = el.offsetLeft + rc.x / 100 * el.offsetWidth;
  const fuori = x < scroller.scrollLeft + 20 || x > scroller.scrollLeft + scroller.clientWidth - 20;
  scroller.scrollTo({ top : Math.max(0, y - scroller.clientHeight / 3), left : fuori ? Math.max(0, x - scroller.clientWidth / 2) : scroller.scrollLeft });
}

function vaiRisultato(verso) {
  if (!risultati.length) {
    cerca();
    return;
  }
  mostraRisultato((indiceRis + verso + risultati.length) % risultati.length);
}

function apriRicerca() {
  ricercaRiga.hidden = false;
  cercaBtn.classList.add('attivo');
  cercaInput.focus();
  cercaInput.select();
}

function chiudiRicerca() {
  tokenRicerca++;
  ricercaRiga.hidden = true;
  cercaBtn.classList.remove('attivo');
  pulisciEvidenziazioni();
  risultati = [];
  indiceRis = -1;
  termineRis = '';
  cercaConta.textContent = '';
}

cercaBtn.onclick = () => {
  if (ricercaRiga.hidden)
    apriRicerca();
  else
    chiudiRicerca();
};
document.getElementById('cercaPrec').onclick = () => vaiRisultato(-1);
document.getElementById('cercaSucc').onclick = () => vaiRisultato(1);
document.getElementById('cercaChiudi').onclick = chiudiRicerca;
cercaInput.addEventListener('keydown', (e) => {
  if (e.key === 'Enter') {
    if (risultati.length && cercaInput.value.trim() === termineRis)
      vaiRisultato(e.shiftKey ? -1 : 1);
    else
      cerca();
  } else if (e.key === 'Escape')
    chiudiRicerca();
});

// ---- Bolla e menu radiale ----

const icona = (corpo) => '<svg viewBox="0 0 24 24" width="24" height="24" fill="none" stroke="currentColor" ' +
                         'stroke-width="2" stroke-linecap="round" stroke-linejoin="round">' + corpo + '</svg>';
const OPZIONI = [
  {
    nome : 'Modifica testo',
    icona : icona('<polyline points="4 7 4 4 20 4 20 7"/><line x1="9" y1="20" x2="15" y2="20"/><line x1="12" y1="4" x2="12" y2="20"/>')
  },
  {
    nome : 'Aggiungi/Rimuovi foto',
    icona : icona('<rect x="3" y="3" width="18" height="18" rx="2" ry="2"/><circle cx="8.5" cy="8.5" r="1.5"/>' +
                  '<polyline points="21 15 16 10 5 21"/>')
  },
  {
    nome : 'Aggiungi materiale',
    icona : icona('<path d="M22 19a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h5l2 3h9a2 2 0 0 1 2 2z"/>' +
                  '<line x1="12" y1="11" x2="12" y2="17"/><line x1="9" y1="14" x2="15" y2="14"/>')
  },
  {
    nome : 'Altro',
    icona : icona('<circle cx="5" cy="12" r="1.6" fill="currentColor"/>' +
                  '<circle cx="12" cy="12" r="1.6" fill="currentColor"/><circle cx="19" cy="12" r="1.6" fill="currentColor"/>')
  }
];
const ANGOLI = [ 160, 120, 60, 20 ]; // gradi, da sinistra a destra lungo l'arco sopra la bolla
const RAGGIO = 175;                  // distanza dal centro della bolla grande
const radiale = document.getElementById('radiale');
let menuAperto = false;

OPZIONI.forEach((o, i) => {
  const rad = ANGOLI[i] * Math.PI / 180;
  const b = document.createElement('button');
  b.className = 'opz';
  b.title = o.nome;
  b.setAttribute('aria-label', o.nome);
  b.innerHTML = o.icona + '<i class="gocce" aria-hidden="true"></i>'; // gocce dell'animazione di chiusura
  b.style.setProperty('--x', (RAGGIO * Math.cos(rad)).toFixed(1) + 'px');
  b.style.setProperty('--y', (-RAGGIO * Math.sin(rad)).toFixed(1) + 'px');
  b.style.setProperty('--ritardo', (i * 60) + 'ms');
  b.onclick = () => {
    chiudiMenu();
    if (o.nome === 'Modifica testo')
      apriEditorTypst();
    else if (o.nome === 'Aggiungi/Rimuovi foto')
      apriGestioneImmagini();
    else if (o.nome === 'Aggiungi materiale')
      apriAggiungiMateriale();
    else
      console.log('Premuto pulsante ' + o.nome);
  };
  radiale.appendChild(b);
});

// Il pulsante sta fisso in basso (meta visibile). Solo negli ultimi ALZA_MAX px di scorrimento si solleva
// alla stessa velocita dello scorrimento, fino a mostrarsi per intero sopra lo spazio vuoto dopo il PDF.
const ALZA_MAX = 71; // 55px (meta nascosta) + 16px di margine dal bordo inferiore

let bollaPronta = false; // true solo quando le pagine del PDF sono state create

// Senza PDF la bolla sta al centro dell'area; con un PDF scende in basso (meta visibile) e si comporta come descritto sotto
function impostaBollaCentrata(centrata) {
  if (bolla.classList.contains('centrata') === centrata)
    return;
  bolla.classList.add('muove'); // il "+" si sposta con una transizione solo durante il cambio di posizione
  setTimeout(() => bolla.classList.remove('muove'), 500);
  bolla.classList.toggle('centrata', centrata);
  radiale.classList.toggle('centrata', centrata);
  bolla.setAttribute('aria-label', centrata ? 'Aggiungi' : 'Modifica'); // "bolla +" senza PDF, "bolla modifica" con un PDF
}

function aggiornaBolla() {
  const resto = scroller.scrollHeight - scroller.clientHeight - scroller.scrollTop;
  const alza = bollaPronta ? Math.max(0, Math.min(ALZA_MAX, ALZA_MAX - resto)) : 0;
  area.style.setProperty('--alza', alza + 'px'); // lo ereditano la bolla e il menu radiale
}

scroller.addEventListener('scroll', () => {
  aggiornaBolla();
  aggiornaPaginaCorrente();
}, { passive : true });

const ro = new ResizeObserver(() => {
  aggiornaBolla();
  aggiornaPaginaCorrente();
}); // cambia l'altezza se si ridimensiona la finestra o le barre

ro.observe(scroller);
ro.observe(contenuto);

let timerScoppio = null;

function impostaMenu(aperto) {
  // chiusura: le bolline scoppiano (classe "scoppio") prima di sparire
  clearTimeout(timerScoppio);
  radiale.classList.remove('scoppio');
  if (!aperto && menuAperto) {
    radiale.classList.add('scoppio');
    timerScoppio = setTimeout(() => radiale.classList.remove('scoppio'), 220);
  }
  menuAperto = aperto;
  radiale.classList.toggle('aperto', aperto);
  bolla.classList.toggle('aperta', aperto);
  bolla.setAttribute('aria-expanded', aperto ? 'true' : 'false');
}
function apriMenu() { impostaMenu(true); }
function chiudiMenu() { impostaMenu(false); }

document.addEventListener('keydown', (e) => {
  if (e.key === 'Escape' && menuAperto)
    chiudiMenu();
});

// un clic nell'area (sul PDF o sullo sfondo) chiude il menu, tranne i clic sulla bolla e sui suoi pulsanti
area.addEventListener('click', (e) => {
  if (menuAperto && !e.target.closest('#bolla, #radiale'))
    chiudiMenu();
});

bolla.onclick = () => {
  if (bolla.classList.contains('centrata')) {
    console.log('Premuto pulsante bolla +'); // senza PDF aperto: nessuna opzione, si scelgono dei file
    emit('bolla-piu'); // bozza.js apre la scelta dei file e poi la scheda del riassunto
    return;
  }
  console.log('Premuto pulsante bolla modifica');
  if (menuAperto)
    chiudiMenu();
  else
    apriMenu();
};

// Ricarica il PDF attualmente aperto nella pagina principale (serve dopo una modifica salvata)
export function ricaricaPdfAttuale() {
  if (state.aperto.m && state.aperto.f) {
    mostraPdf('/pdf/' + encodeURIComponent(state.aperto.m) + '/' + encodeURIComponent(state.aperto.f));
  }
}
window.ricaricaPdfAttuale = ricaricaPdfAttuale;