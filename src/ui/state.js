export const state = {
  materie : [],
  selezionata : null,
  aperto : {m : null, f : null},
  rinominando : null,
  rinominandoPdf : null,
  bozza : null // scheda "nuovo riassunto" aperta (null = nessuna): vedi bozza.js
};

export function seleziona(nome) {
  state.rinominando = null;
  state.rinominandoPdf = null;
  state.selezionata = nome;
  emit('render');
}

export function deseleziona() {
  state.rinominando = null;
  state.rinominandoPdf = null;
  state.selezionata = null;
  emit('render');
}

const bus = new EventTarget();
export const onStateChange = (evento, fn) => bus.addEventListener(evento, fn);
export const emit = (evento) => bus.dispatchEvent(new Event(evento));