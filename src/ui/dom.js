const ICONA_PUNTINI = '<svg viewBox="0 0 24 24" width="18" height="18" fill="currentColor">' +
                      '<circle cx="12" cy="5" r="1.9"/><circle cx="12" cy="12" r="1.9"/><circle cx="12" cy="19" r="1.9"/></svg>';
const tendina = document.createElement('div'); // un solo menu, riposizionato sul pulsante cliccato
tendina.id = 'tendina';
tendina.setAttribute('role', 'menu');
tendina.hidden = true;
document.body.appendChild(tendina);
let tendinaBtn = null;

// ---- Funzioni di creazione elementi ----

export function el(tag, cls, text, onclick) {
  const e = document.createElement(tag);
  if (cls)
    e.className = cls;
  if (text)
    e.textContent = text;
  if (onclick)
    e.onclick = onclick;
  return e;
}

export function bottoneNome(cls, testo, onclick) {
  const b = el('button', cls, null, onclick);
  b.appendChild(el('span', 'nome', testo));
  b.title = testo;
  return b;
}

export function bottonePuntini(titolo, onclick) {
  const b = el('button', 'dots');
  b.title = titolo;
  b.setAttribute('aria-label', titolo);
  b.setAttribute('aria-haspopup', 'menu');
  b.innerHTML = ICONA_PUNTINI;
  b.onclick = () => onclick(b);
  return b;
}

// ---- Menu a tendina (tre puntini) ----

export function apriTendina(btn, voci) {
  const stessa = tendinaBtn === btn;
  chiudiTendina();
  if (stessa)
    return; // secondo clic sullo stesso pulsante: chiude
  tendina.innerHTML = '';
  for (const v of voci) {
    const b = el('button', 'voce' + (v.pericolo ? ' pericolo' : ''), v.testo, () => {
      chiudiTendina();
      v.azione();
    });
    b.setAttribute('role', 'menuitem');
    tendina.appendChild(b);
  }
  tendina.hidden = false;
  // sotto il pulsante, allineato al suo bordo destro; se sotto non c'e spazio si apre verso l'alto
  const r = btn.getBoundingClientRect();
  const w = tendina.offsetWidth, h = tendina.offsetHeight;
  const left = Math.max(8, Math.min(r.right - w, window.innerWidth - w - 8));
  let top = r.bottom + 4;
  if (top + h > window.innerHeight - 8)
    top = Math.max(8, r.top - h - 4);
  tendina.style.left = left + 'px';
  tendina.style.top = top + 'px';
  btn.classList.add('aperto');
  tendinaBtn = btn;
}

export function chiudiTendina() {
  tendina.hidden = true;
  if (tendinaBtn) {
    tendinaBtn.classList.remove('aperto');
    tendinaBtn = null;
  }
}

document.addEventListener('pointerdown', (e) => {
  if (!tendina.hidden && !tendina.contains(e.target) && !e.target.closest('.dots'))
    chiudiTendina();
}, true);

document.addEventListener('keydown', (e) => {
  if (e.key === 'Escape' && !tendina.hidden)
    chiudiTendina();
});

document.addEventListener('scroll', chiudiTendina, true);
window.addEventListener('resize', chiudiTendina);

// ---- Riordino con trascinamento ----

export function abilitaTrascinamento(nav, onOrdine) {
  let occupato = false; // true durante l'animazione finale del rilascio
  nav.addEventListener('pointerdown', (down) => {
    if (occupato || down.button !== 0 || down.pointerType === 'touch')
      return;
    const riga = down.target.closest('.riga');
    if (!riga || riga.classList.contains('bozza') || down.target.closest('.dots'))
      return;
    const y0 = down.clientY;
    let trascina = false, tutte = [], rects = [], da = 0, indice = 0;
    let passo = 0, centroOrig = 0, minDy = 0, maxDy = 0;

    function muovi(e) {
      if (!trascina) {
        if (Math.abs(e.clientY - y0) < 5)
          return; // sotto i 5px e ancora un clic
        // inizio: si memorizzano le posizioni originali di tutte le righe
        tutte = [...nav.querySelectorAll(':scope > .riga:not(.bozza)') ];
        rects = tutte.map(r => r.getBoundingClientRect());
        da = tutte.indexOf(riga);
        indice = da;
        const gap = parseFloat(getComputedStyle(nav).rowGap) || 0;
        passo = rects[da].height + gap; // spazio occupato dalla riga trascinata
        centroOrig = rects[da].top + rects[da].height / 2;
        minDy = rects[0].top - rects[da].top; // la riga resta dentro l'elenco
        maxDy = rects[tutte.length - 1].bottom - rects[da].bottom;
        trascina = true;
        riga.classList.add('trascinata');
        document.body.classList.add('trascinando');
      }
      const grezzo = e.clientY - y0;
      const dy = Math.min(maxDy, Math.max(minDy, grezzo)); // la riga visibile resta dentro l'elenco...
      riga.style.transform = 'translateY(' + dy + 'px)';
      // ...ma la posizione si calcola sul movimento reale, cosi si arriva anche in cima e in fondo
      const centro = centroOrig + grezzo;
      let a = 0;
      tutte.forEach((r, i) => {
        if (i !== da && rects[i].top + rects[i].height / 2 < centro)
          a++;
      });
      indice = a;
      // le righe comprese tra la vecchia e la nuova posizione scorrono di un posto
      tutte.forEach((r, i) => {
        if (i === da)
          return;
        const s = (a > da && i > da && i <= a) ? -passo : (a < da && i >= a && i < da) ? passo : 0;
        r.style.transform = s ? 'translateY(' + s + 'px)' : '';
      });
    }

    function scollega() {
      document.removeEventListener('pointermove', muovi);
      document.removeEventListener('pointerup', rilascia);
      document.removeEventListener('pointercancel', annulla);
    }
    function pulisci() {
      scollega();
      nav.querySelectorAll(':scope > .riga').forEach(r => {
        r.style.transform = '';
        r.style.transition = '';
        r.classList.remove('trascinata');
      });
      document.body.classList.remove('trascinando');
    }
    function annulla() {
      const era = trascina;
      pulisci();
      if (era)
        bloccaClick();
    }
    function rilascia() {
      if (!trascina) {
        pulisci();
        return;
      }
      scollega();
      bloccaClick();
      occupato = true;
      const nomi = tutte.filter(r => r !== riga).map(r => r.dataset.nome);
      nomi.splice(indice, 0, riga.dataset.nome);
      // la riga trascinata scivola nel posto che le altre hanno lasciato libero
      const finale = indice > da ? rects[indice].bottom - rects[da].bottom : indice < da ? rects[indice].top - rects[da].top : 0;
      riga.style.transition = 'transform .16s ease';
      riga.style.transform = 'translateY(' + finale + 'px)';
      setTimeout(() => {
        const cambiato = indice !== da;
        pulisci();
        occupato = false;
        if (cambiato)
          onOrdine(nomi);
      }, 170);
    }

    document.addEventListener('pointermove', muovi);
    document.addEventListener('pointerup', rilascia);
    document.addEventListener('pointercancel', annulla);
  });
}

function bloccaClick() { // dopo un trascinamento il browser genera un clic: va ignorato
  const stop = (e) => {
    e.stopPropagation();
    e.preventDefault();
  };
  document.addEventListener('click', stop, { capture : true, once : true });
  setTimeout(() => document.removeEventListener('click', stop, true), 80);
}
