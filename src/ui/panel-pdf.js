import { state, onStateChange, emit } from './state.js';
import { carica, inviaElimina, inviaOrdine } from './api.js';
import { el, bottoneNome, bottonePuntini, apriTendina, abilitaTrascinamento } from './dom.js';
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
  if (!m.file.length) {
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
}

function vociPdf(materia, f) { return [ { testo : 'Rinomina', azione : () => apriRinomina('pdf', f) }, { testo : 'Elimina', pericolo : true, azione : () => eliminaPdf(materia, f) }, { testo : 'Condividi', azione : () => console.log('Premuto tasto Condividi (' + nomeSenzaEstensione(f) + ')') } ]; }

// ---- Apertura, chiusura ed eliminazione ----

function apri(m, f) {
  state.aperto = { m, f };
  state.rinominando = null;
  state.rinominandoPdf = null;
  mostraPdf('/pdf/' + encodeURIComponent(m) + '/' + encodeURIComponent(f));
  emit('render');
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
    chiudiPdf();
});

onStateChange('render', renderPdfBar);