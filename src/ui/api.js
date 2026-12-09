import { state, emit } from './state.js';

export async function inviaElimina(url, corpo) {
  try {
    const r = await fetch(url, { method : 'POST', headers : { 'Content-Type' : 'application/json' }, body : JSON.stringify(corpo) });
    const d = await r.json().catch(() => ({}));
    if (!r.ok) {
      alert(d.errore || 'Eliminazione non riuscita');
      await carica();
      return false;
    }
    return true;
  } catch (e) {
    alert('Server non raggiungibile');
    return false;
  }
}

export async function inviaOrdine(url, corpo) {
  try {
    const r = await fetch(url, { method : 'POST', headers : { 'Content-Type' : 'application/json' }, body : JSON.stringify(corpo) });
    if (!r.ok)
      throw new Error();
  } catch (e) {
    await carica(); // se il salvataggio fallisce si torna all'ordine presente sul disco
  }
}

export async function carica() {
  try {
    state.materie = await (await fetch('/api/materie')).json();
  } catch (e) {
    state.materie = [];
  }
  if (!state.materie.some(x => x.nome === state.selezionata))
    state.selezionata = null;
  emit('render');
}

// ---- Bozze dei riassunti ----

async function postJson(url, corpo) {
  let r;
  try {
    r = await fetch(url, { method : 'POST', headers : { 'Content-Type' : 'application/json' }, body : JSON.stringify(corpo) });
  } catch (e) {
    throw new Error('Server non raggiungibile');
  }
  const d = await r.json().catch(() => ({}));
  if (!r.ok)
    throw new Error(d.errore || 'Operazione non riuscita');
  return d;
}

export async function avviaGenerazione(materia, id) {
  return postJson('/api/bozze/genera', { materia, id });
}

export async function statoGenerazione(id) {
  let r;
  try {
    r = await fetch('/api/generazioni/' + encodeURIComponent(id));
  } catch (e) {
    throw new Error('Server non raggiungibile');
  }
  const d = await r.json().catch(() => ({}));
  if (!r.ok) {
    const errore = new Error(d.errore || 'Impossibile leggere lo stato dell’elaborazione');
    errore.status = r.status;
    throw errore;
  }
  return d;
}

// Salva la bozza sul server: prima i dati, poi i file non ancora presenti. Se qualcosa non va lancia un errore.
export async function salvaBozza(b) {
  // un file che non e piu sul disco del server ne in memoria non si puo recuperare: si toglie dalla bozza
  b.files = b.files.filter(f => f.presente || f.file);
  const d = await postJson('/api/bozze/salva', {
    id : b.id,
    materiaPrecedente : b.materiaSalvata,
    materia : b.materia,
    nome : b.nome,
    opzioni : b.opzioni,
    files : b.files.map(f => ({ nome : f.nome, chiave : f.chiave, dimensione : f.dimensione, tipo : f.tipo }))
  });
  b.id = d.id;
  b.materiaSalvata = b.materia;
  d.files.forEach((s, i) => {
    b.files[i].chiave = s.chiave;
    b.files[i].presente = s.presente;
  });
  for (const f of b.files) {
    if (f.presente)
      continue;
    const q = new URLSearchParams({ materia : b.materia, id : b.id, chiave : f.chiave });
    let r;
    try {
      r = await fetch('/api/bozze/file?' + q, { method : 'POST', body : f.file });
    } catch (e) {
      throw new Error('Server non raggiungibile');
    }
    if (!r.ok) {
      const e = await r.json().catch(() => ({}));
      throw new Error(e.errore || 'Caricamento del file "' + f.nome + '" non riuscito');
    }
    f.presente = true;
  }
}

export async function eliminaBozzaSulServer(materia, id) {
  await postJson('/api/bozze/elimina', { materia, id });
}
