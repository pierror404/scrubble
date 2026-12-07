import { state, emit } from './state.js';
import { carica } from './api.js';
import { el } from './dom.js';

const materieNav = document.getElementById('materieNav');
const pdfNav = document.getElementById('pdfNav');

// Nome di un PDF senza estensione (rinominando un PDF si cambia il nome del file e il server mantiene ".pdf")
export function nomeSenzaEstensione(f) { return f.replace(/\.pdf$/i, ''); }

// ---- Rinomina di materie e PDF ----
// tipo 'materia': dati = { nome }          tipo 'pdf': dati = { materia, f }

function chiudiRinomina(isPdf) {
  if (isPdf)
    state.rinominandoPdf = null;
  else
    state.rinominando = null;
  emit('render');
}

export function rigaRinomina(tipo, dati) {
  const isPdf = tipo === 'pdf';
  const box = el('div', 'riga-edit');
  const input = el('input', 'rinomina-input');
  input.type = 'text';
  input.value = isPdf ? nomeSenzaEstensione(dati.f) : dati.nome;
  input.maxLength = 100;
  input.autocomplete = 'off';
  const err = el('div', 'riga-err');

  input.addEventListener('keydown', (e) => {
    if (e.key === 'Enter')
      confermaRinomina(tipo, dati, input, err);
    else if (e.key === 'Escape')
      chiudiRinomina(isPdf);
  });
  box.appendChild(input);
  box.appendChild(err);
  return box;
}

export function apriRinomina(tipo, valore) {
  const isPdf = tipo === 'pdf';

  state.rinominandoPdf = isPdf ? valore : null;
  state.rinominando = isPdf ? null : valore;

  emit('render');

  const contenitore = isPdf ? pdfNav : materieNav;
  const input = contenitore.querySelector('.rinomina-input');
  if (input) {
    input.focus();
    input.select();
  }
}

async function confermaRinomina(tipo, dati, input, err) {
  const isPdf = tipo === 'pdf';
  const nuovo = input.value.trim();
  const nomeAttuale = isPdf ? nomeSenzaEstensione(dati.f) : dati.nome;

  if (nuovo === nomeAttuale) { // il nome non e cambiato: si chiude la modifica
    chiudiRinomina(isPdf);
    return;
  }
  if (!nuovo) {
    err.textContent = 'Inserisci un nome';
    return;
  }

  const url = isPdf ? '/api/pdf/rinomina' : '/api/materie/rinomina';
  const payload = isPdf ? { materia : dati.materia, vecchio : dati.f, nome : nuovo } : { vecchio : dati.nome, nome : nuovo };

  try {
    const r = await fetch(url, { method : 'POST', headers : { 'Content-Type' : 'application/json' }, body : JSON.stringify(payload) });
    const d = await r.json();
    if (!r.ok) {
      err.textContent = d.errore || 'Errore';
      return;
    }

    // lo stato segue il nuovo nome: il PDF aperto o la materia selezionata non si perdono
    if (isPdf) {
      if (state.aperto.m === dati.materia && state.aperto.f === dati.f)
        state.aperto.f = d.nome;
      state.rinominandoPdf = null;
    } else {
      if (state.selezionata === dati.nome)
        state.selezionata = nuovo;
      if (state.aperto.m === dati.nome)
        state.aperto.m = nuovo;
      if (state.bozza) { // anche la scheda della bozza segue il nuovo nome
        if (state.bozza.materia === dati.nome)
          state.bozza.materia = nuovo;
        if (state.bozza.materiaSalvata === dati.nome)
          state.bozza.materiaSalvata = nuovo;
      }
      state.rinominando = null;
    }
    await carica();
  } catch (e) {
    err.textContent = 'Server non raggiungibile';
  }
}
