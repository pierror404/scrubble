import { state, onStateChange, emit } from './state.js';
import { carica, inviaElimina, inviaOrdine } from './api.js';
import { el, bottoneNome, bottonePuntini, apriTendina, abilitaTrascinamento } from './dom.js';
import { apriBozza, conUscitaBozza, eliminaBozza } from './bozza.js';
import { apriRinomina, rigaRinomina, nomeSenzaEstensione } from './rename.js';
import { mostraPdf, nascondiPdf } from './viewer.js';

const pdfbar = document.getElementById('pdfbar');
const pdfTitle = document.getElementById('pdfTitle');
const pdfNav = document.getElementById('pdfNav');

// ---- Utility e rendering ----

export function renderPdfBar() {
  const m = state.materie.find(x => x.nome === state.selezionata);
  pdfbar.hidden = !m;
  if (!m)
    return;
  pdfTitle.textContent = m.nome;
  pdfNav.innerHTML = '';
  const bozze = m.bozze || [];
  if (!m.file.length && !bozze.length) {
    pdfNav.appendChild(el('div', 'vuoto-lista', 'Nessun PDF in questa materia'));
    return;
  }
  for (const f of m.file) {
    if (state.rinominandoPdf === f) {
      pdfNav.appendChild(rigaRinomina('pdf', { materia : m.nome, f }));
      continue;
    }
    const attivo = state.aperto.m === m.nome && state.aperto.f === f;
    const riga = el('div', 'riga');
    riga.dataset.nome = f;
    riga.appendChild(bottoneNome('item pdf' + (attivo ? ' active' : ''), nomeSenzaEstensione(f), () => apri(m.nome, f)));
    riga.appendChild(bottonePuntini('Opzioni del PDF', (btn) => apriTendina(btn, vociPdf(m.nome, f))));
    pdfNav.appendChild(riga);
  }
  // le bozze stanno in fondo alla lista, con il testo piu grigio; non si trascinano
  for (const b of bozze) {
    const attiva = state.bozza && state.bozza.id === b.id;
    const riga = el('div', 'riga bozza');
    riga.dataset.nome = b.id;
    riga.appendChild(bottoneNome('item pdf bozza' + (attiva ? ' active' : ''), b.nome || 'Bozza senza nome', () => apriBozza(m.nome, b)));
    riga.appendChild(bottonePuntini('Opzioni della bozza', (btn) => apriTendina(btn, vociBozza(m.nome, b))));
    pdfNav.appendChild(riga);
  }
}

function vociBozza(materia, b) { return [ { testo : 'Elimina bozza', pericolo : true, azione : () => eliminaBozza(materia, b) } ]; }

function vociPdf(materia, f) { return [ { testo : 'Rinomina', azione : () => apriRinomina('pdf', f) }, { testo : 'Elimina', pericolo : true, azione : () => eliminaPdf(materia, f) }, { testo : 'Condividi', azione : () => console.log('Premuto tasto Condividi (' + nomeSenzaEstensione(f) + ')') } ]; }

// ---- Apertura, chiusura ed eliminazione ----

function apri(m, f) {
  conUscitaBozza(() => { // se e aperta la scheda di una bozza, prima viene salvata (o eliminata)
    state.aperto = { m, f };
    state.rinominando = null;
    state.rinominandoPdf = null;
    mostraPdf('/pdf/' + encodeURIComponent(m) + '/' + encodeURIComponent(f));
    emit('render');
  });
}

// Chiude il PDF aperto: sparisce dalla vista principale (insieme al pulsante a ellisse)
function chiudiPdf() {
  state.rinominando = null;
  state.rinominandoPdf = null;
  state.aperto = { m : null, f : null };
  nascondiPdf();
  emit('render');
}

async function eliminaPdf(materia, f) {
  if (!confirm('Eliminare il PDF "' + nomeSenzaEstensione(f) + '"?\n\nIl file verra cancellato dal disco e l\'operazione non si puo annullare.'))
    return;
  if (!await inviaElimina('/api/pdf/elimina', { materia, nome : f }))
    return;
  if (state.aperto.m === materia && state.aperto.f === f)
    chiudiPdf();
  state.rinominandoPdf = null;
  await carica();
}

abilitaTrascinamento(pdfNav, (nomi) => {
  const m = state.materie.find(x => x.nome === state.selezionata);
  if (!m)
    return;
  m.file.sort((a, b) => nomi.indexOf(a) - nomi.indexOf(b));
  emit('render');
  inviaOrdine('/api/pdf/ordine', { materia : m.nome, ordine : nomi });
});

// Click su uno spazio vuoto della barra dei PDF: chiude il PDF aperto
pdfbar.addEventListener('click', (e) => {
  if (!e.target.closest('button, input'))
    conUscitaBozza(chiudiPdf); // con una bozza aperta: la salva e torna la bolla +
});

// Pulsante "Chiudi PDF" nella barra sopra il PDF: stessa azione del clic su uno spazio vuoto della barra dei PDF
document.getElementById('chiudiPdfBtn').onclick = chiudiPdf;

onStateChange('render', renderPdfBar);