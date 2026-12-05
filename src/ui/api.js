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