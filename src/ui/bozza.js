import { state, emit, onStateChange } from './state.js';
import { avviaGenerazione, carica, eliminaBozzaSulServer, salvaBozza, statoGenerazione } from './api.js';
import { el } from './dom.js';
import { chiedi } from './dialogo.js';
import { mostraPdf, nascondiPdf } from './viewer.js';

// Scheda "nuovo riassunto" (bozza): si apre nell'area dei PDF quando si scelgono dei file con la "bolla +"
// o quando si preme una bozza nella lista dei PDF. state.bozza e null finche la scheda e chiusa:
// { id, materiaSalvata, materia, nome, opzioni, files: [{ nome, dimensione, tipo, chiave, file, presente }] }
//   id / materiaSalvata: dove la bozza e salvata sul server (null se non e ancora stata salvata)
//   materia: materia scelta nella scheda   file: oggetto File del browser (null se la bozza arriva dal server)

const area = document.getElementById('area');
const pannello = document.getElementById('bozza');
const nomeInput = document.getElementById('bozzaNome');
const materiaSelect = document.getElementById('bozzaMateria');
const carteBox = document.getElementById('bozzaCarte');
const fileScelta = document.getElementById('fileScelta');
const generaBtn = document.getElementById('bozzaGenera');
const eliminaBtn = document.getElementById('bozzaElimina');
const aggiungiFileBtn = document.getElementById('bozzaAggiungiFile');
const generazione = document.getElementById('generazione');
const generazioneProgresso = document.getElementById('generazioneProgresso');
const generazioneTesto = document.getElementById('generazioneTesto');
const erroreBox = document.getElementById('bozzaErrore');
let anteprime = [];   // indirizzi temporanei delle anteprime delle immagini, da liberare
let inUscita = false; // evita richieste di uscita sovrapposte

// ---- Utility ----

function dimensioneLeggibile(byte) {
  if (byte < 1024)
    return byte + ' B';
  const unita = ['KB', 'MB', 'GB'];
  let v = byte / 1024, i = 0;
  while (v >= 1024 && i < unita.length - 1) {
    v /= 1024;
    i++;
  }
  return (v >= 10 ? Math.round(v) : v.toFixed(1)) + ' ' + unita[i];
}

function estensione(nome) {
  const i = nome.lastIndexOf('.');
  return i > 0 && i < nome.length - 1 ? nome.slice(i + 1, i + 5).toUpperCase() : 'FILE';
}

function nuovaVoce(file) {
  return { nome : file.name, dimensione : file.size, tipo : file.type || '', chiave : null, file, presente : false };
}

// ---- Rendering della scheda ----

function creaCarta(f) {
  const mancante = !f.presente && !f.file;
  const carta = el('div', 'carta' + (mancante ? ' mancante' : ''));
  const anteprima = el('div', 'carta-anteprima');
  if (f.file && f.tipo.startsWith('image/')) {
    const url = URL.createObjectURL(f.file);
    anteprime.push(url);
    const img = el('img');
    img.src = url;
    img.alt = '';
    anteprima.appendChild(img);
  } else {
    anteprima.appendChild(el('span', 'carta-estensione', estensione(f.nome)));
  }
  const nome = el('div', 'carta-nome', f.nome);
  nome.title = f.nome;
  carta.append(anteprima, nome, el('div', 'carta-info', dimensioneLeggibile(f.dimensione) + (mancante ? ' · non disponibile' : '')));
  return carta;
}

function disegnaCarte() {
  anteprime.forEach(u => URL.revokeObjectURL(u));
  anteprime = [];
  carteBox.innerHTML = '';
  for (const f of state.bozza.files)
    carteBox.appendChild(creaCarta(f));
}

function aggiornaSelect() {
  const b = state.bozza;
  if (!b)
    return;
  if (b.materia && !state.materie.some(m => m.nome === b.materia))
    b.materia = ''; // la materia scelta non esiste piu
  const elenco = state.materie.map(m => m.nome).join('\u0000');
  if (materiaSelect.dataset.elenco !== elenco) { // si ricostruisce solo se l'elenco delle materie e cambiato
    materiaSelect.dataset.elenco = elenco;
    materiaSelect.innerHTML = '';
    const segnaposto = el('option', null, state.materie.length ? 'Scegli la materia…' : 'Nessuna materia: creane una');
    segnaposto.value = '';
    segnaposto.disabled = true;
    materiaSelect.appendChild(segnaposto);
    for (const m of state.materie) {
      const o = el('option', null, m.nome);
      o.value = m.nome;
      materiaSelect.appendChild(o);
    }
  }
  materiaSelect.value = b.materia;
}

function mostraScheda() {
  const b = state.bozza;
  mostraErrore('');
  impostaElaborazione(false);
  nomeInput.value = b.nome;
  materiaSelect.dataset.elenco = '\u0001'; // forza la ricostruzione del menu
  aggiornaSelect();
  disegnaCarte();
  pannello.hidden = false;
  pannello.scrollTop = 0;
  area.classList.add('con-scheda'); // al posto della bolla compare la scheda
  emit('render');
}

function chiudiScheda() {
  anteprime.forEach(u => URL.revokeObjectURL(u));
  anteprime = [];
  carteBox.innerHTML = '';
  state.bozza = null;
  pannello.hidden = true;
  pannello.classList.remove('salvando');
  area.classList.remove('con-scheda');
  emit('render');
}

// Dopo un ricaricamento dell'elenco: se la materia in cui era salvata la bozza non c'e piu, la bozza e persa
function riconcilia() {
  const b = state.bozza;
  if (!b)
    return;
  if (b.materiaSalvata && !state.materie.some(m => m.nome === b.materiaSalvata)) {
    b.id = null;
    b.materiaSalvata = null;
    b.files.forEach(f => {
      f.chiave = null;
      f.presente = false;
    });
    disegnaCarte();
  }
  aggiornaSelect();
}

// ---- Apertura ----

function apriNuova(scelti) {
  state.bozza = { id : null, materiaSalvata : null, materia : '', nome : '', opzioni : {}, files : scelti.map(nuovaVoce) };
  mostraScheda();
}

// Riapre una bozza salvata (d = dati arrivati dal server). Il PDF eventualmente aperto viene chiuso.
export function apriBozzaSalvata(materia, d) {
  nascondiPdf();
  state.aperto = { m : null, f : null };
  state.rinominando = null;
  state.rinominandoPdf = null;
  state.bozza = {
    id : d.id,
    materiaSalvata : materia,
    materia,
    nome : d.nome,
    opzioni : JSON.parse(JSON.stringify(d.opzioni || {})),
    files : d.files.map(f => ({ nome : f.nome, dimensione : f.dimensione, tipo : f.tipo, chiave : f.chiave, file : null, presente : f.presente }))
  };
  mostraScheda();
}

// Clic su una bozza nella lista dei PDF
export function apriBozza(materia, d) {
  if (state.bozza && state.bozza.id === d.id)
    return; // e gia aperta
  conUscitaBozza(() => apriBozzaSalvata(materia, d));
}

// ---- Uscita dalla scheda: salvataggio o scarto della bozza ----

async function scarta() { // chiude la scheda eliminando la bozza (anche dal server se era gia salvata)
  const b = state.bozza;
  if (b && b.id && b.materiaSalvata) {
    try {
      await eliminaBozzaSulServer(b.materiaSalvata, b.id);
    } catch (e) {
      alert('Non è stato possibile eliminare la bozza: ' + e.message);
      return false;
    }
  }
  chiudiScheda();
  await carica();
  return true;
}

// Va chiamata prima di lasciare la scheda. Restituisce true se si puo proseguire (bozza salvata o eliminata)
// e false se si resta nella scheda.
export async function richiediUscita() {
  const b = state.bozza;
  if (!b)
    return true;
  if (b.jobId) {
    generazioneTesto.textContent = 'Attendi il completamento: la lezione è in elaborazione.';
    generazione.hidden = false;
    return false;
  }
  if (inUscita)
    return false;
  inUscita = true;
  try {
    if (!b.materia) {
      const scelta = await chiedi({
        titolo : 'Scegli la materia',
        messaggio : 'Non hai scelto la materia in cui inserire la bozza. Se esci senza sceglierla perderai tutte le modifiche.',
        azioni : [ { testo : 'Torna alla scheda', valore : 'resta' }, { testo : 'Elimina bozza', valore : 'elimina', tipo : 'pericolo' } ],
        annulla : 'resta'
      });
      if (scelta === 'resta')
        return false;
      return await scarta();
    }
    pannello.classList.add('salvando');
    try {
      await salvaBozza(b);
    } catch (e) {
      pannello.classList.remove('salvando');
      alert('Non è stato possibile salvare la bozza: ' + e.message);
      return false;
    }
    chiudiScheda();
    await carica();
    return true;
  } finally {
    inUscita = false;
  }
}

// Esegue 'azione' subito se non c'e nessuna scheda aperta; altrimenti solo dopo aver salvato (o eliminato) la bozza.
export function conUscitaBozza(azione) {
  if (!state.bozza) {
    azione();
    return;
  }
  richiediUscita().then((ok) => {
    if (ok)
      azione();
  });
}

// ---- Eliminazione ----

function chiediElimina(messaggio) {
  return chiedi({
    titolo : 'Eliminare la bozza?',
    messaggio,
    azioni : [ { testo : 'Annulla', valore : 'annulla' }, { testo : 'Elimina bozza', valore : 'elimina', tipo : 'pericolo' } ],
    annulla : 'annulla'
  });
}

// Pulsante "Elimina bozza" della scheda
async function eliminaDallaScheda() {
  const b = state.bozza;
  if (!b)
    return;
  const scelta = await chiediElimina(b.id ? 'Sei sicuro di voler eliminare la bozza? Verrà cancellata anche dalla lista dei PDF e non potrà essere recuperata.'
                                          : 'Sei sicuro di voler eliminare la bozza? Non è stata salvata da nessuna parte e non potrà essere recuperata.');
  if (scelta === 'elimina')
    await scarta();
}

// Voce "Elimina bozza" nel menu di una bozza della lista dei PDF
export async function eliminaBozza(materia, d) {
  const scelta = await chiediElimina('Sei sicuro di voler eliminare la bozza «' + (d.nome || 'senza nome') + '»? Non potrà essere recuperata.');
  if (scelta !== 'elimina')
    return;
  try {
    await eliminaBozzaSulServer(materia, d.id);
  } catch (e) {
    alert('Non è stato possibile eliminare la bozza: ' + e.message);
    return;
  }
  if (state.bozza && state.bozza.id === d.id)
    chiudiScheda();
  await carica();
}

// ---- Collegamenti ----

onStateChange('bolla-piu', () => fileScelta.click()); // "bolla +": si apre la scelta dei file del computer
aggiungiFileBtn.addEventListener('click', () => fileScelta.click());
fileScelta.addEventListener('change', () => {
  const scelti = [...fileScelta.files];
  fileScelta.value = ''; // cosi si puo scegliere di nuovo lo stesso file
  if (!scelti.length)
    return;
  if (state.bozza) {
    state.bozza.files.push(...scelti.map(nuovaVoce));
    disegnaCarte();
  } else {
    apriNuova(scelti);
  }
});
nomeInput.addEventListener('input', () => { if (state.bozza) state.bozza.nome = nomeInput.value; });
materiaSelect.addEventListener('change', () => { if (state.bozza) state.bozza.materia = materiaSelect.value; });
document.getElementById('bozzaElimina').addEventListener('click', eliminaDallaScheda);

// Breve esplosione di bollicine intorno a "Genera": solo animazione, si cancellano da sole
function bollicineGenera(btn) {
  if (window.matchMedia('(prefers-reduced-motion: reduce)').matches)
    return;
  const r = btn.getBoundingClientRect();
  const cx = r.left + r.width / 2, cy = r.top + r.height / 2;
  for (let i = 0; i < 7; i++) {
    const angolo = (-90 + (i - 3) * 26) * Math.PI / 180; // a ventaglio verso l'alto
    const distanza = 46 + Math.random() * 34;
    const lato = 8 + Math.random() * 10;
    const b = el('span', 'bollicina');
    b.style.width = b.style.height = lato.toFixed(0) + 'px';
    b.style.left = cx + 'px';
    b.style.top = cy + 'px';
    b.style.setProperty('--dx', (Math.cos(angolo) * distanza).toFixed(0) + 'px');
    b.style.setProperty('--dy', (Math.sin(angolo) * distanza).toFixed(0) + 'px');
    b.style.animationDelay = (i * 18) + 'ms';
    b.addEventListener('animationend', () => b.remove());
    document.body.appendChild(b);
  }
}

const ETICHETTE_PASSI = {
  transcribe : 'Trascrizione della registrazione',
  clean : 'Pulizia del testo e degli appunti',
  slides : 'Lettura delle slide',
  align : 'Collegamento tra audio e slide',
  plan : 'Organizzazione del capitolo',
  check : 'Controllo dei contenuti',
  render : 'Creazione del PDF'
};

function mostraErrore(messaggio) {
  erroreBox.textContent = messaggio;
  erroreBox.hidden = !messaggio;
}

function impostaElaborazione(attiva) {
  nomeInput.disabled = attiva;
  materiaSelect.disabled = attiva;
  generaBtn.disabled = attiva;
  eliminaBtn.disabled = attiva;
  aggiungiFileBtn.disabled = attiva;
  generaBtn.textContent = attiva ? 'Elaborazione…' : 'Genera PDF';
  generazione.hidden = !attiva;
}

function aggiornaStato(job) {
  generazioneProgresso.max = Math.max(job.n || 1, 1);
  generazioneProgresso.value = job.i || 0;
  if (job.state === 'queued') {
    generazioneTesto.textContent = 'In attesa di avviare l’elaborazione…';
  } else {
    const nomePasso = ETICHETTE_PASSI[job.step] || 'Preparazione della lezione';
    const avanzamento = job.i && job.n ? ` (${job.i}/${job.n})` : '';
    generazioneTesto.textContent = `${nomePasso}${avanzamento}`;
  }
}

function attesa(ms) {
  return new Promise(resolve => setTimeout(resolve, ms));
}

function estensioneFile(nome) {
  const i = nome.lastIndexOf('.');
  return i < 0 ? '' : nome.slice(i).toLowerCase();
}

async function seguiGenerazione(b, jobId) {
  let tentativiConnessione = 0;
  while (state.bozza === b && b.jobId === jobId) {
    let job;
    try {
      job = await statoGenerazione(jobId);
    } catch (e) {
      if (e.status === 404) {
        b.jobId = null;
        b.jobState = 'error';
        impostaElaborazione(false);
        mostraErrore('Non trovo più questa elaborazione. Riprova a generare il PDF.');
        return;
      }
      tentativiConnessione++;
      if (tentativiConnessione >= 10) {
        b.jobId = null;
        b.jobState = 'error';
        impostaElaborazione(false);
        generazione.hidden = false;
        mostraErrore('Connessione al server non disponibile. Ricarica la pagina e controlla la lista dei PDF.');
        return;
      }
      generazioneTesto.textContent = 'Connessione interrotta: sto provando a ristabilirla…';
      await attesa(2000);
      continue;
    }
    tentativiConnessione = 0;

    if (job.state === 'done') {
      const materia = b.materia;
      const file = job.pdf;
      b.jobId = null;
      chiudiScheda();
      await carica();
      state.selezionata = materia;
      state.aperto = { m : materia, f : file };
      mostraPdf('/pdf/' + encodeURIComponent(materia) + '/' + encodeURIComponent(file));
      emit('render');
      return;
    }
    if (job.state === 'error') {
      b.jobId = null;
      b.jobState = 'error';
      impostaElaborazione(false);
      generazione.hidden = false;
      generazioneTesto.textContent = 'Elaborazione non riuscita.';
      mostraErrore(job.error || 'Errore durante la generazione del PDF');
      return;
    }

    aggiornaStato(job);
    await attesa(1000);
  }
}

async function genera() {
  const b = state.bozza;
  if (!b || b.jobId)
    return;
  b.nome = nomeInput.value.trim();
  b.materia = materiaSelect.value;
  if (!b.nome) {
    mostraErrore('Inserisci il titolo della lezione.');
    nomeInput.focus();
    return;
  }
  if (!b.materia) {
    mostraErrore('Scegli la materia.');
    materiaSelect.focus();
    return;
  }
  if (!b.files.length) {
    mostraErrore('Aggiungi una registrazione audio o un PDF di slide; gli appunti sono facoltativi.');
    return;
  }
  const estensioni = b.files.map(f => estensioneFile(f.nome));
  const audio = estensioni.filter(x => ['.wav', '.mp3', '.m4a', '.flac', '.ogg', '.aac'].includes(x));
  const slides = estensioni.filter(x => x === '.pdf');
  const supportate = [...audio, ...slides, ...estensioni.filter(x => ['.md', '.txt'].includes(x))];
  if (supportate.length !== estensioni.length) {
    mostraErrore('Formato non supportato. Usa audio, PDF, .md o .txt.');
    return;
  }
  if (!audio.length && !slides.length) {
    mostraErrore('Per generare il capitolo serve una registrazione audio o un PDF di slide.');
    return;
  }
  if (audio.length > 1 || slides.length > 1) {
    mostraErrore('Puoi caricare al massimo una registrazione audio e un PDF di slide per lezione.');
    return;
  }
  mostraErrore('');
  impostaElaborazione(true);
  generazioneTesto.textContent = 'Salvataggio dei materiali…';
  try {
    await salvaBozza(b);
    const job = await avviaGenerazione(b.materia, b.id);
    b.jobId = job.id;
    b.jobState = 'running';
    await seguiGenerazione(b, job.id);
  } catch (e) {
    b.jobId = null;
    impostaElaborazione(false);
    mostraErrore(e.message || 'Impossibile avviare la generazione');
  }
}

generaBtn.addEventListener('click', (e) => {
  bollicineGenera(e.currentTarget);
  genera();
});
onStateChange('render', riconcilia);
