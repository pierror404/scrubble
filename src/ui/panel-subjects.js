import {carica, inviaElimina, inviaOrdine} from './api.js';
import {conUscitaBozza} from './bozza.js';
import {abilitaTrascinamento, apriTendina, bottoneNome, bottonePuntini, el} from './dom.js';
import {apriRinomina, rigaRinomina} from './rename.js';
import {deseleziona, emit, onStateChange, seleziona, state} from './state.js';
import {nascondiPdf} from './viewer.js';

const materieAside = document.getElementById('materie');
const materieNav = document.getElementById('materieNav');
const nuova = document.getElementById('nuova');
const nuovaNome = document.getElementById('nuovaNome');
const nuovaErr = document.getElementById('nuovaErr');

// ---- Rendering e menu ----

export function renderMaterie() {
  materieNav.innerHTML = '';
  if (!state.materie.length) {
    materieNav.appendChild(el('div', 'vuoto-lista', 'Nessuna materia: crea delle cartelle dentro "pdf".'));
    return;
  }
  for (const m of state.materie) {
    if (state.rinominando === m.nome) {
      materieNav.appendChild(rigaRinomina('materia', { nome : m.nome }));
      continue;
    }
    const riga = el('div', 'riga');
    riga.dataset.nome = m.nome;
    riga.appendChild(bottoneNome('item materia' + (state.selezionata === m.nome ? ' active' : ''), m.nome, () => seleziona(m.nome)));
    riga.appendChild(bottonePuntini('Opzioni della materia', (btn) => apriTendina(btn, vociMateria(m))));
    materieNav.appendChild(riga);
  }
}

function vociMateria(m) { return [ { testo : 'Rinomina', azione : () => apriRinomina('materia', m.nome) }, { testo : 'Elimina', pericolo : true, azione : () => eliminaMateria(m) }, { testo : 'Cambia colore', azione : () => console.log('Premuto tasto Cambia colore (' + m.nome + ')') }, { testo : 'Condividi', azione : () => console.log('Premuto tasto Condividi (' + m.nome + ')') } ]; }

// ---- Apertura, chiusura, creazione ed eliminazione ----

function apriNuova() {
  nuova.hidden = false;
  nuovaErr.textContent = '';
  nuovaNome.focus();
  nuova.scrollIntoView({ block : 'nearest' });
}

function chiudiNuova() {
  nuova.hidden = true;
  nuovaNome.value = '';
  nuovaErr.textContent = '';
}

async function creaMateria() {
  const nome = nuovaNome.value.trim();
  if (!nome) {
    nuovaErr.textContent = 'Inserisci un nome';
    return;
  }
  try {
    const r = await fetch('/api/materie', { method : 'POST', headers : { 'Content-Type' : 'application/json' }, body : JSON.stringify({ nome }) });
    const d = await r.json();
    if (!r.ok) {
      nuovaErr.textContent = d.errore || 'Errore';
      return;
    }
    chiudiNuova();
    await carica();
  } catch (e) {
    nuovaErr.textContent = 'Server non raggiungibile';
  }
}

async function eliminaMateria(m) {
  const n = m.file.length;
  const nb = (m.bozze || []).length;
  const bozze = nb === 0 ? '' : nb === 1 ? ' Verrà eliminata anche 1 bozza.' : ' Verranno eliminate anche ' + nb + ' bozze.';
  const pdf = n === 0 ? 'La cartella non contiene PDF.' : n === 1 ? 'Verra eliminato anche 1 PDF.' : 'Verranno eliminati anche ' + n + ' PDF.';
  if (!confirm('Eliminare la materia "' + m.nome + '"?\n\nLa cartella e tutto il suo contenuto verranno cancellati dal disco. ' + pdf + bozze + '\nL\'operazione non si puo annullare.'))
    return;
  if (!await inviaElimina('/api/materie/elimina', { nome : m.nome }))
    return;
  if (state.aperto.m === m.nome) {
    state.aperto = { m : null, f : null };
    nascondiPdf();
  }
  if (state.selezionata === m.nome)
    state.selezionata = null;
  state.rinominando = null;
  state.rinominandoPdf = null;
  await carica();
}

abilitaTrascinamento(materieNav, (nomi) => {
  state.materie.sort((a, b) => nomi.indexOf(a.nome) - nomi.indexOf(b.nome));
  emit('render');
  inviaOrdine('/api/materie/ordine', { ordine : nomi });
});

document.getElementById('aggiungi').onclick = apriNuova;
nuovaNome.addEventListener('keydown', (e) => {
  if (e.key === 'Enter')
    creaMateria();
  else if (e.key === 'Escape')
    chiudiNuova();
});

// Click su uno spazio vuoto della barra delle materie: deseleziona la materia
materieAside.addEventListener('click', (e) => {
  if (!e.target.closest('button, input'))
    conUscitaBozza(deseleziona); // con una bozza aperta: la salva e torna la bolla +
});

onStateChange('render', renderMaterie);