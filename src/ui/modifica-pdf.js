import { el } from './dom.js';
import { state } from './state.js';

/* ------------------------------------------------------------------ */
/*  Utilità API                                                       */
/* ------------------------------------------------------------------ */

async function getJson(url) {
  const r = await fetch(url);
  const d = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(d.errore || 'Richiesta non riuscita');
  return d;
}

async function postJson(url, corpo) {
  const r = await fetch(url, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(corpo),
  });
  const d = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(d.errore || 'Operazione non riuscita');
  return d;
}

function materiaPdf() {
  const m = state.aperto.m;
  const f = state.aperto.f;
  if (!m || !f) throw new Error('Nessun PDF aperto');
  return { m, f };
}

/* ------------------------------------------------------------------ */
/*  Modale editor documento (split screen: .typ + anteprima PDF)      */
/* ------------------------------------------------------------------ */

export async function apriEditorTypst() {
  let m, f;
  try {
    m = state.aperto.m;
    f = state.aperto.f;
    if (!m || !f) throw new Error('Nessun PDF aperto');
  } catch (e) {
    alert(e.message);
    return;
  }

  // Carica il contenuto del file .typ
  let contenuto, nomeFile;
  try {
    const d = await getJson(
      `/api/lezione/typst?materia=${encodeURIComponent(m)}&pdf=${encodeURIComponent(f)}`
    );
    contenuto = d.contenuto;
    nomeFile = d.file;
  } catch (e) {
    alert('Impossibile leggere il file della lezione: ' + e.message);
    return;
  }

  // ---- Overlay e struttura ----
  const sfondo = el('div', 'dialogo-sfondo');
  sfondo.style.zIndex = '200';
  sfondo.style.background = 'rgba(17, 17, 17, 0.55)';

  const box = el('div');
  box.style.width = 'min(98vw, 1400px)';
  box.style.height = 'min(90vh, 900px)';
  box.style.maxWidth = '1400px';
  box.style.maxHeight = '900px';
  box.style.background = '#fff';
  box.style.border = 'var(--bordo-grosso)';
  box.style.borderRadius = '22px';
  box.style.boxShadow = '0 24px 48px rgba(17, 17, 17, 0.35)';
  box.style.display = 'flex';
  box.style.flexDirection = 'column';
  box.style.overflow = 'hidden';
  box.style.position = 'relative';

  // Barra titolo
  const barra = el('div');
  barra.style.display = 'flex';
  barra.style.alignItems = 'center';
  barra.style.justifyContent = 'space-between';
  barra.style.padding = '14px 20px';
  barra.style.background = 'var(--blu)';
  barra.style.color = '#fff';
  barra.style.borderBottom = 'var(--bordo-grosso)';
  barra.style.flexShrink = '0';

  const titolo = el('h2', null, 'Modifica documento — ' + nomeFile);
  titolo.style.margin = '0';
  titolo.style.fontFamily = 'var(--titolo)';
  titolo.style.fontWeight = '800';
  titolo.style.fontSize = '18px';
  titolo.style.flex = '1';

  const sottotitolo = el('div', null, 'Materia: ' + m + '  ·  PDF: ' + f);
  sottotitolo.style.fontSize = '12px';
  sottotitolo.style.opacity = '0.9';
  sottotitolo.style.fontWeight = '700';
  sottotitolo.style.marginLeft = '12px';
  sottotitolo.style.whiteSpace = 'nowrap';

  barra.append(titolo);
  barra.append(sottotitolo);

  // Split view container
  const split = el('div');
  split.style.display = 'flex';
  split.style.flex = '1';
  split.style.height = '100%';
  split.style.overflow = 'hidden';

  // --------- Pannello editor ----------
  const editorPanel = el('div');
  editorPanel.style.display = 'flex';
  editorPanel.style.flexDirection = 'column';
  editorPanel.style.width = '50%';
  editorPanel.style.minWidth = '300px';
  editorPanel.style.borderRight = 'var(--bordo)';
  editorPanel.style.background = '#fafafa';

  const editorToolbar = el('div');
  editorToolbar.style.display = 'flex';
  editorToolbar.style.alignItems = 'center';
  editorToolbar.style.gap = '8px';
  editorToolbar.style.padding = '10px 14px';
  editorToolbar.style.borderBottom = 'var(--bordo)';
  editorToolbar.style.background = '#fff';
  editorToolbar.style.flexShrink = '0';

  const btnCompila = el('button', 'tb tb-primario', '▶ Compila anteprima', () => compila());
  btnCompila.style.fontSize = '13px';
  btnCompila.style.padding = '6px 14px';

  const btnSalva = el('button', 'tb', '💾 Salva su PDF', () => salvaESalva());
  btnSalva.style.fontSize = '13px';
  btnSalva.style.padding = '6px 14px';

  const btnChiudi = el('button', 'tb tb-pericolo', '✕ Chiudi senza salvare', () => chiudi());
  btnChiudi.style.fontSize = '13px';
  btnChiudi.style.padding = '6px 14px';

  const indicatore = el('span', null, '');
  indicatore.style.fontSize = '12px';
  indicatore.style.color = 'var(--grigio)';
  indicatore.style.fontWeight = '700';
  indicatore.style.marginLeft = 'auto';

  editorToolbar.append(btnCompila);
  editorToolbar.append(btnSalva);
  editorToolbar.append(btnChiudi);
  editorToolbar.append(indicatore);

  const textarea = el('textarea');
  textarea.style.width = '100%';
  textarea.style.height = '100%';
  textarea.style.flex = '1';
  textarea.style.fontFamily = 'ui-monospace, SFMono-Regular, Menlo, Consolas, monospace';
  textarea.style.fontSize = '13px';
  textarea.style.lineHeight = '1.5';
  textarea.style.padding = '14px';
  textarea.style.border = 'none';
  textarea.style.outline = 'none';
  textarea.style.background = '#fafafa';
  textarea.style.color = '#111';
  textarea.style.resize = 'none';
  textarea.value = contenuto;
  textarea.spellcheck = false;

  // Conta caratteri e righe
  function aggiornaIndicatore() {
    const righe = textarea.value.split('\n').length;
    const char = textarea.value.length;
    indicatore.textContent = righe + ' righe  ·  ' + char + ' caratteri  ·  non salvato';
  }
  textarea.addEventListener('input', aggiornaIndicatore);
  aggiornaIndicatore();

  editorPanel.append(editorToolbar);
  editorPanel.append(textarea);

  // --------- Pannello anteprima ----------
  const anteprimaPanel = el('div');
  anteprimaPanel.style.display = 'flex';
  anteprimaPanel.style.flexDirection = 'column';
  anteprimaPanel.style.width = '50%';
  anteprimaPanel.style.minWidth = '300px';
  anteprimaPanel.style.background = '#fff';

  const anteprimaToolbar = el('div');
  anteprimaToolbar.style.display = 'flex';
  anteprimaToolbar.style.alignItems = 'center';
  anteprimaToolbar.style.gap = '8px';
  anteprimaToolbar.style.padding = '10px 14px';
  anteprimaToolbar.style.borderBottom = 'var(--bordo)';
  anteprimaToolbar.style.background = '#fff';
  anteprimaToolbar.style.flexShrink = '0';

  const lblAnteprima = el('span', null, 'Anteprima PDF');
  lblAnteprima.style.fontSize = '13px';
  lblAnteprima.style.fontWeight = '800';
  lblAnteprima.style.color = 'var(--inchiostro)';

  const btnRicarica = el('button', 'tb', '↻ Ricarica', () => ricaricaAnteprima());
  btnRicarica.style.fontSize = '12px';
  btnRicarica.style.padding = '4px 10px';

  const statoAnteprima = el('span', null, 'in attesa di compilazione');
  statoAnteprima.style.fontSize = '11px';
  statoAnteprima.style.color = 'var(--grigio)';
  statoAnteprima.style.fontWeight = '700';
  statoAnteprima.style.marginLeft = 'auto';

  anteprimaToolbar.append(lblAnteprima);
  anteprimaToolbar.append(btnRicarica);
  anteprimaToolbar.append(statoAnteprima);

  const anteprimaContainer = el('div');
  anteprimaContainer.style.flex = '1';
  anteprimaContainer.style.overflow = 'auto';
  anteprimaContainer.style.background = '#f0f0f0';
  anteprimaContainer.style.display = 'flex';
  anteprimaContainer.style.alignItems = 'center';
  anteprimaContainer.style.justifyContent = 'center';
  anteprimaContainer.style.padding = '16px';

  const vuoto = el('div', null, 'Anteprima non disponibile. Clicca “Compila anteprima” per generarla.');
  vuoto.style.fontSize = '14px';
  vuoto.style.color = 'var(--grigio)';
  vuoto.style.textAlign = 'center';
  vuoto.style.padding = '40px';
  anteprimaContainer.append(vuoto);

  let iframePdf = null;

  function mostraAnteprimaPdf(urlPdf) {
    anteprimaContainer.innerHTML = '';
    iframePdf = el('iframe');
    iframePdf.style.width = '100%';
    iframePdf.style.height = '100%';
    iframePdf.style.border = 'none';
    iframePdf.style.background = '#fff';
    iframePdf.src = urlPdf + '?v=' + Date.now();
    anteprimaContainer.append(iframePdf);
  }

  function ricaricaAnteprima() {
    if (!iframePdf) return;
    statoAnteprima.textContent = 'caricamento…';
    iframePdf.src = iframePdf.src.split('?')[0] + '?v=' + Date.now();
    iframePdf.onload = () => { statoAnteprima.textContent = 'anteprima aggiornata'; };
  }

  anteprimaPanel.append(anteprimaToolbar);
  anteprimaPanel.append(anteprimaContainer);

  split.append(editorPanel);
  split.append(anteprimaPanel);

  // --------- Azioni in basso ----------
  const azioni = el('div');
  azioni.style.display = 'flex';
  azioni.style.justifyContent = 'flex-end';
  azioni.style.gap = '10px';
  azioni.style.padding = '12px 20px';
  azioni.style.background = '#f5f5f5';
  azioni.style.borderTop = 'var(--bordo)';
  azioni.style.flexShrink = '0';

  const btnAnnulla = el('button', 'tb', 'Annulla', () => chiudi());
  btnAnnulla.style.fontSize = '14px';
  btnAnnulla.style.padding = '8px 20px';

  const btnSalvaChiudi = el('button', 'tb tb-primario', 'Salva e chiudi', async () => {
    await salvaESalva();
    chiudi();
  });
  btnSalvaChiudi.style.fontSize = '14px';
  btnSalvaChiudi.style.padding = '8px 24px';

  azioni.append(btnAnnulla);
  azioni.append(btnSalvaChiudi);

  box.append(barra);
  box.append(split);
  box.append(azioni);
  sfondo.append(box);
  document.body.append(sfondo);

  textarea.focus();

  // Stato
  let compilando = false;
  let salvando = false;

  function chiudi() {
    sfondo.remove();
  }

  async function compila() {
    if (compilando) return;
    compilando = true;
    btnCompila.disabled = true;
    btnCompila.textContent = 'Compilazione…';
    statoAnteprima.textContent = 'compilazione in corso…';
    try {
      await postJson('/api/lezione/modifica-typst', {
        materia: m,
        pdf: f,
        contenuto: textarea.value,
      });
      // Ricava l'URL del PDF generato (è lo stesso path di prima, sovrascritto)
      const urlPdf = '/pdf/' + encodeURIComponent(m) + '/' + encodeURIComponent(f);
      mostraAnteprimaPdf(urlPdf);
      statoAnteprima.textContent = 'anteprima aggiornata';
      indicatore.textContent = indicatore.textContent.replace('non salvato', 'compilato');
    } catch (e) {
      alert('Compilazione fallita: ' + e.message);
      statoAnteprima.textContent = 'errore';
    } finally {
      compilando = false;
      btnCompila.disabled = false;
      btnCompila.textContent = '▶ Compila anteprima';
    }
  }

  async function salvaESalva() {
    if (salvando) return;
    salvando = true;
    btnSalva.disabled = true;
    btnSalva.textContent = 'Salvataggio…';
    try {
      // Prima compiliamo (assicura che il .typ sia valido), poi sovrascriviamo il PDF reale
      await postJson('/api/lezione/modifica-typst', {
        materia: m,
        pdf: f,
        contenuto: textarea.value,
      });
      // Ricompila e copia sul PDF definitivo (già fatto dall'endpoint, che scrive direttamente su target)
      const urlPdf = '/pdf/' + encodeURIComponent(m) + '/' + encodeURIComponent(f);
      mostraAnteprimaPdf(urlPdf);
      // Aggiorna anche il PDF aperto nella pagina principale, se c'è
      try {
        if (window.ricaricaPdfAttuale) {
          window.ricaricaPdfAttuale();
        }
      } catch (e2) {
        // se non riesce a ricaricare il PDF aperto, non è critica: il PDF è già salvato
        console.warn('Impossibile ricaricare il PDF aperto:', e2.message);
      }
      statoAnteprima.textContent = 'salvato su PDF';
      indicatore.textContent = indicatore.textContent.replace('non salvato', 'salvato');
    } catch (e) {
      alert('Salvataggio fallito: ' + e.message);
    } finally {
      salvando = false;
      btnSalva.disabled = false;
      btnSalva.textContent = '💾 Salva su PDF';
    }
  }
}

/* ------------------------------------------------------------------ */
/*  Aggiungi foto al documento                                        */
/* ------------------------------------------------------------------ */

export async function apriAggiungiImmagine() {
  let m, f;
  try {
    m = state.aperto.m;
    f = state.aperto.f;
    if (!m || !f) throw new Error('Nessun PDF aperto');
  } catch (e) {
    alert(e.message);
    return;
  }

  let sezioni;
  try {
    const d = await getJson(
      `/api/lezione/sezioni?materia=${encodeURIComponent(m)}&pdf=${encodeURIComponent(f)}`
    );
    sezioni = d.sezioni || [];
  } catch (e) {
    alert('Impossibile leggere le sezioni del documento: ' + e.message);
    return;
  }

  const fileScelta = el('input');
  fileScelta.type = 'file';
  fileScelta.accept = '.png,.jpg,.jpeg,.gif,.webp,.svg';
  fileScelta.hidden = true;
  document.body.appendChild(fileScelta);

  const errore = el('div');
  errore.style.color = 'var(--rosso)';
  errore.style.fontWeight = '700';
  errore.style.fontSize = '13px';
  errore.hidden = true;

  const selectSezione = el('select');
  selectSezione.style.width = '100%';
  selectSezione.style.minHeight = '44px';
  selectSezione.style.padding = '0 14px';
  selectSezione.style.border = 'var(--bordo)';
  selectSezione.style.borderRadius = 'var(--raggio-piccolo)';
  selectSezione.style.background = '#fff';
  selectSezione.style.color = 'var(--inchiostro)';
  selectSezione.style.fontWeight = '700';
  selectSezione.style.fontSize = '15px';
  selectSezione.style.outline = 'none';
  const optVuoto = el('option', null, 'Scegli la sezione…');
  optVuoto.value = '';
  optVuoto.disabled = true;
  selectSezione.appendChild(optVuoto);
  for (const s of sezioni) {
    const opt = el('option', null, ' '.repeat(Math.max(0, s.livello - 1) * 2) + s.titolo);
    opt.value = s.titolo;
    selectSezione.appendChild(opt);
  }

  const posizioneInizio = el('input');
  posizioneInizio.type = 'radio';
  posizioneInizio.name = 'posizione';
  posizioneInizio.value = 'inizio';
  posizioneInizio.checked = true;
  const lblInizio = el('span', null, 'Inizio sezione');
  lblInizio.style.fontSize = '13px';
  lblInizio.style.fontWeight = '700';
  lblInizio.style.cursor = 'pointer';
  const rigaInizio = el('div');
  rigaInizio.style.display = 'flex';
  rigaInizio.style.alignItems = 'center';
  rigaInizio.style.gap = '8px';
  rigaInizio.style.marginBottom = '8px';
  rigaInizio.appendChild(posizioneInizio);
  rigaInizio.appendChild(lblInizio);
  posizioneInizio.onclick = () => { posizioneInizio.checked = true; };
  lblInizio.onclick = () => { posizioneInizio.checked = true; };

  const posizioneFine = el('input');
  posizioneFine.type = 'radio';
  posizioneFine.name = 'posizione';
  posizioneFine.value = 'fine';
  const lblFine = el('span', null, 'Fine sezione');
  lblFine.style.fontSize = '13px';
  lblFine.style.fontWeight = '700';
  lblFine.style.cursor = 'pointer';
  const rigaFine = el('div');
  rigaFine.style.display = 'flex';
  rigaFine.style.alignItems = 'center';
  rigaFine.style.gap = '8px';
  rigaFine.appendChild(posizioneFine);
  rigaFine.appendChild(lblFine);
  posizioneFine.onclick = () => { posizioneFine.checked = true; };
  lblFine.onclick = () => { posizioneFine.checked = true; };

  const inputDidascalia = el('input');
  inputDidascalia.type = 'text';
  inputDidascalia.placeholder = 'Didascalia (opzionale)';
  inputDidascalia.style.width = '100%';
  inputDidascalia.style.minHeight = '44px';
  inputDidascalia.style.padding = '0 14px';
  inputDidascalia.style.border = 'var(--bordo)';
  inputDidascalia.style.borderRadius = 'var(--raggio-piccolo)';
  inputDidascalia.style.background = '#fff';
  inputDidascalia.style.color = 'var(--inchiostro)';
  inputDidascalia.style.fontWeight = '700';
  inputDidascalia.style.fontSize = '15px';
  inputDidascalia.style.outline = 'none';

  let caricamento = false;
  const btnAggiungi = el('button', 'tb tb-primario', 'Aggiungi e ricompila', async () => {
    if (caricamento) return;
    if (!fileScelta.files.length) {
      errore.textContent = 'Scegli un file immagine.';
      errore.hidden = false;
      return;
    }
    if (!selectSezione.value) {
      errore.textContent = 'Scegli la sezione dove inserire la foto.';
      errore.hidden = false;
      return;
    }
    errore.hidden = true;
    caricamento = true;
    btnAggiungi.disabled = true;
    btnAggiungi.textContent = 'Caricamento…';
    try {
      const form = new FormData();
      form.append('file', fileScelta.files[0]);
      form.append('materia', m);
      form.append('pdf', f);
      form.append('sezione', selectSezione.value);
      form.append('posizione', posizioneInizio.checked ? 'inizio' : 'fine');
      form.append('didascalia', inputDidascalia.value);

      const r = await fetch('/api/lezione/aggiungi-immagine', {
        method: 'POST',
        body: form,
      });
      const d = await r.json().catch(() => ({}));
      if (!r.ok) {
        throw new Error(d.errore || 'Aggiunta immagine fallita');
      }
      if (window.ricaricaPdfAttuale) {
        window.ricaricaPdfAttuale();
      }
      sfondo.remove();
    } catch (e) {
      errore.textContent = e.message;
      errore.hidden = false;
    } finally {
      caricamento = false;
      btnAggiungi.disabled = false;
      btnAggiungi.textContent = 'Aggiungi e ricompila';
    }
  });

  const corpo = el('div');
  corpo.style.display = 'flex';
  corpo.style.flexDirection = 'column';
  corpo.style.gap = '14px';

  const lblFile = el('span', null, 'Scegli immagine:');
  lblFile.style.fontSize = '13px';
  lblFile.style.fontWeight = '800';
  lblFile.style.color = 'var(--inchiostro)';
  const btnScegliFile = el('button', 'tb', 'Scegli file…', () => fileScelta.click());
  btnScegliFile.style.fontSize = '14px';
  btnScegliFile.style.padding = '8px 20px';

  const lblSezione = el('span', null, 'Sezione del documento:');
  lblSezione.style.fontSize = '13px';
  lblSezione.style.fontWeight = '800';
  lblSezione.style.color = 'var(--inchiostro)';

  const lblPosizione = el('span', null, 'Posizione nella sezione:');
  lblPosizione.style.fontSize = '13px';
  lblPosizione.style.fontWeight = '800';
  lblPosizione.style.color = 'var(--inchiostro)';

  const lblDidascalia = el('span', null, 'Didascalia (opzionale):');
  lblDidascalia.style.fontSize = '13px';
  lblDidascalia.style.fontWeight = '800';
  lblDidascalia.style.color = 'var(--inchiostro)';

  corpo.append(lblFile, btnScegliFile, lblSezione, selectSezione, lblPosizione, rigaInizio, rigaFine, lblDidascalia, inputDidascalia, errore);

  const sfondo = el('div', 'dialogo-sfondo');
  sfondo.style.zIndex = '200';
  const box = el('div', 'dialogo');
  box.style.width = 'min(600px, 90vw)';
  box.style.maxHeight = '85vh';
  box.style.overflow = 'hidden';
  box.style.display = 'flex';
  box.style.flexDirection = 'column';

  const h = el('h2', 'dialogo-titolo', 'Aggiungi foto — ' + f);
  h.style.margin = '0 -22px 6px';
  h.style.padding = '12px 20px';
  h.style.background = 'var(--blu)';
  h.style.borderBottom = 'var(--bordo-grosso)';
  h.style.color = '#fff';
  h.style.fontFamily = 'var(--titolo)';
  h.style.fontWeight = '800';
  h.style.fontSize = '19px';

  const interno = el('div');
  interno.style.padding = '0 22px 20px';
  interno.style.display = 'flex';
  interno.style.flexDirection = 'column';
  interno.style.gap = '14px';
  interno.style.flex = '1';
  interno.style.overflow = 'auto';
  interno.append(corpo);

  const azioni = el('div');
  azioni.style.display = 'flex';
  azioni.style.justifyContent = 'space-between';
  azioni.style.alignItems = 'center';
  azioni.style.padding = '12px 22px';
  azioni.style.borderTop = 'none';
  azioni.style.background = 'transparent';
  azioni.style.flexShrink = '0';

  const btnAnnulla = el('button', 'tb', 'Annulla', () => sfondo.remove());
  btnAnnulla.style.fontSize = '14px';
  btnAnnulla.style.padding = '8px 24px';

  azioni.append(btnAnnulla, btnAggiungi);

  box.append(h, interno, azioni);
  sfondo.append(box);
  document.body.append(sfondo);

  fileScelta.addEventListener('change', () => {
    if (fileScelta.files.length) {
      btnScegliFile.textContent = fileScelta.files[0].name;
      btnScegliFile.style.background = 'var(--menta)';
    } else {
      btnScegliFile.textContent = 'Scegli file…';
      btnScegliFile.style.background = '';
    }
  });
}

/* ------------------------------------------------------------------ */
/*  Gestione immagini (invariata, solo stile leggermente ritoccato)   */
/* ------------------------------------------------------------------ */

export async function apriGestioneImmagini() {
  let m, f;
  try {
    m = state.aperto.m;
    f = state.aperto.f;
    if (!m || !f) throw new Error('Nessun PDF aperto');
  } catch (e) {
    alert(e.message);
    return;
  }

  let immagini;
  try {
    const d = await getJson(
      `/api/lezione/immagini?materia=${encodeURIComponent(m)}&pdf=${encodeURIComponent(f)}`
    );
    immagini = d.immagini || [];
  } catch (e) {
    alert('Impossibile leggere le immagini: ' + e.message);
    return;
  }

  // Stato: insieme di percorsi immagine selezionati per l'eliminazione
  const selezionate = new Set();

  const elenco = el('div');
  elenco.style.display = 'flex';
  elenco.style.flexDirection = 'column';
  elenco.style.gap = '8px';
  elenco.style.maxHeight = '300px';
  elenco.style.overflowY = 'auto';
  elenco.style.border = 'var(--bordo)';
  elenco.style.borderRadius = 'var(--raggio-piccolo)';
  elenco.style.padding = '10px';
  elenco.style.background = '#fff';

  // Stile spinner inline
  const stileSpinner = el('style');
  stileSpinner.textContent = '@keyframes spin { to { transform: rotate(360deg); } }';
  document.head.appendChild(stileSpinner);

  let eliminazioneInCorso = false;

  function aggiornaPulsanteElimina() {
    btnElimina.disabled = selezionate.size === 0 || eliminazioneInCorso;
    btnElimina.textContent = selezionate.size === 0
      ? 'Elimina selezionate'
      : `Elimina ${selezionate.size} selezionate`;
  }

  function ridisegna(lista) {
    elenco.innerHTML = '';
    if (!lista.length) {
      elenco.append(el('div', 'vuoto-lista', 'Nessuna immagine nel documento.'));
      return;
    }
    for (const item of lista) {
      // item può essere oggetto {percorso, posizione} o stringa (retro-compatibilità)
      const img = typeof item === 'string' ? item : item.percorso;
      const posizione = typeof item === 'object' ? (item.posizione || '') : '';
      const isSel = selezionate.has(img);

      const riga = el('div');
      riga.style.display = 'flex';
      riga.style.alignItems = 'center';
      riga.style.gap = '10px';
      riga.style.padding = '8px';
      riga.style.border = 'var(--bordo)';
      riga.style.borderRadius = '12px';
      riga.style.background = isSel ? '#fff3e0' : '#fff';
      riga.style.transition = 'background 0.15s ease';

      // Checkbox selezione
      const chk = el('input');
      chk.type = 'checkbox';
      chk.checked = isSel;
      chk.style.width = '20px';
      chk.style.height = '20px';
      chk.style.cursor = 'pointer';
      chk.onchange = () => {
        if (chk.checked) selezionate.add(img);
        else selezionate.delete(img);
        riga.style.background = chk.checked ? '#fff3e0' : '#fff';
        aggiornaPulsanteElimina();
      };

      // Anteprima immagine
      const imgEl = el('img');
      imgEl.src = `/api/lezione/immagine?materia=${encodeURIComponent(m)}&pdf=${encodeURIComponent(f)}&immagine=${encodeURIComponent(img)}`;
      imgEl.style.width = '120px';
      imgEl.style.height = '90px';
      imgEl.style.objectFit = 'cover';
      imgEl.style.border = 'var(--bordo)';
      imgEl.style.borderRadius = '8px';
      imgEl.style.background = '#f0f0f0';
      imgEl.alt = img;
      imgEl.onerror = () => {
        imgEl.style.display = 'none';
      };

      const info = el('div');
      info.style.flex = '1';
      info.style.display = 'flex';
      info.style.flexDirection = 'column';
      info.style.gap = '4px';
      const pos = el('span', null, posizione ? '📍 ' + posizione : '📍 posizione non rilevata');
      pos.style.fontSize = '13px';
      pos.style.fontWeight = '700';
      pos.style.overflowWrap = 'anywhere';
      info.appendChild(pos);

      const spinner = el('span');
      spinner.style.display = 'none';
      spinner.style.width = '16px';
      spinner.style.height = '16px';
      spinner.style.border = '2px solid var(--grigio)';
      spinner.style.borderTop = '2px solid var(--blu)';
      spinner.style.borderRadius = '50%';
      spinner.style.animation = 'spin 0.8s linear infinite';

      riga.append(chk, imgEl, info, spinner);
      elenco.append(riga);
    }
  }

  ridisegna([...immagini]);

  // Pulsanti in fondo alla modale
  const btnElimina = el('button', 'tb tb-pericolo', 'Elimina selezionate');
  btnElimina.disabled = true;
  btnElimina.style.fontSize = '14px';
  btnElimina.style.padding = '8px 24px';

  const btnAggiungi = el('button', 'tb', 'Aggiungi foto');
  btnAggiungi.style.fontSize = '14px';
  btnAggiungi.style.padding = '8px 24px';

  const btnChiudi = el('button', 'tb', 'Chiudi', () => sfondo.remove());
  btnChiudi.style.fontSize = '14px';
  btnChiudi.style.padding = '8px 24px';

  btnElimina.onclick = async () => {
    if (eliminazioneInCorso || selezionate.size === 0) return;
    eliminazioneInCorso = true;
    btnElimina.disabled = true;
    btnAggiungi.disabled = true;
    btnChiudi.disabled = true;

    try {
      await postJson('/api/lezione/rimuovi-immagini', {
        materia: m,
        pdf: f,
        immagini: [...selezionate],
      });
      // Rimuovi dalla lista locale
      selezionate.forEach(img => {
        const idx = immagini.findIndex(item =>
          typeof item === 'string' ? item === img : item.percorso === img
        );
        if (idx >= 0) immagini.splice(idx, 1);
      });
      selezionate.clear();
      if (window.ricaricaPdfAttuale) {
        window.ricaricaPdfAttuale();
      }
      ridisegna([...immagini]);
    } catch (e) {
      alert('Impossibile eliminare le immagini: ' + e.message);
    } finally {
      eliminazioneInCorso = false;
      aggiornaPulsanteElimina();
      btnChiudi.disabled = false;
    }
  };

  btnAggiungi.onclick = apriAggiungiImmagine;

  const azioni = el('div');
  azioni.style.display = 'flex';
  azioni.style.justifyContent = 'space-between';
  azioni.style.alignItems = 'center';
  azioni.style.padding = '12px 22px';
  azioni.style.borderTop = 'none';
  azioni.style.background = 'transparent';
  azioni.style.flexShrink = '0';

  const gruppoSinistra = el('div');
  gruppoSinistra.style.display = 'flex';
  gruppoSinistra.style.gap = '10px';
  gruppoSinistra.append(btnElimina, btnAggiungi);

  azioni.append(gruppoSinistra, btnChiudi);

  const sfondo = el('div', 'dialogo-sfondo');
  sfondo.style.zIndex = '200';
  const box = el('div', 'dialogo');
  box.style.width = 'min(600px, 90vw)';
  box.style.maxHeight = '85vh';
  box.style.overflow = 'hidden';
  box.style.display = 'flex';
  box.style.flexDirection = 'column';

  const h = el('h2', 'dialogo-titolo', 'Aggiungi / Rimuovi foto — ' + f);
  h.style.margin = '0 -22px 6px';
  h.style.padding = '12px 20px';
  h.style.background = 'var(--blu)';
  h.style.borderBottom = 'var(--bordo-grosso)';
  h.style.color = '#fff';
  h.style.fontFamily = 'var(--titolo)';
  h.style.fontWeight = '800';
  h.style.fontSize = '19px';

  const interno = el('div');
  interno.style.padding = '0 22px 20px';
  interno.style.display = 'flex';
  interno.style.flexDirection = 'column';
  interno.style.gap = '14px';
  interno.style.flex = '1';
  interno.style.overflow = 'auto';
  interno.append(elenco, azioni);

  box.append(h, interno);
  sfondo.append(box);
  document.body.append(sfondo);
}

/* ------------------------------------------------------------------ */
/*  Aggiungi materiale e rigenera                                     */
/* ------------------------------------------------------------------ */

export async function apriAggiungiMateriale() {
  let m, f;
  try {
    m = state.aperto.m;
    f = state.aperto.f;
    if (!m || !f) throw new Error('Nessun PDF aperto');
  } catch (e) {
    alert(e.message);
    return;
  }

  const fileScelta = el('input');
  fileScelta.type = 'file';
  fileScelta.multiple = true;
  fileScelta.accept = '.wav,.mp3,.m4a,.flac,.ogg,.aac,.pdf,.md,.txt';
  fileScelta.hidden = true;
  document.body.append(fileScelta);

  const scelti = [];

  const elenco = el('div');
  elenco.style.display = 'flex';
  elenco.style.flexDirection = 'column';
  elenco.style.gap = '8px';
  elenco.style.maxHeight = '260px';
  elenco.style.overflowY = 'auto';
  elenco.style.border = 'var(--bordo)';
  elenco.style.borderRadius = 'var(--raggio-piccolo)';
  elenco.style.padding = '10px';
  elenco.style.background = '#fff';

  function dimensioneLeggibile(byte) {
    if (byte < 1024) return byte + ' B';
    const unita = ['KB', 'MB', 'GB'];
    let v = byte / 1024, i = 0;
    while (v >= 1024 && i < unita.length - 1) { v /= 1024; i++; }
    return (v >= 10 ? Math.round(v) : v.toFixed(1)) + ' ' + unita[i];
  }

  function ridisegna() {
    elenco.innerHTML = '';
    if (!scelti.length) {
      elenco.append(el('div', 'vuoto-lista', 'Nessun file scelto.'));
      return;
    }
    for (const s of scelti) {
      const riga = el('div');
      riga.style.display = 'flex';
      riga.style.alignItems = 'center';
      riga.style.gap = '10px';
      riga.style.padding = '6px 8px';
      riga.style.border = 'var(--bordo)';
      riga.style.borderRadius = '12px';
      riga.style.background = '#fff';

      const info = el('div');
      info.style.flex = '1';
      info.style.display = 'flex';
      info.style.flexDirection = 'column';
      const nome = el('span', null, s.nome);
      nome.style.fontSize = '13px';
      nome.style.fontWeight = '700';
      nome.style.overflowWrap = 'anywhere';
      const dettagli = el('span', null, dimensioneLeggibile(s.dimensione) + '  ·  ' + (s.tipo || 'file'));
      dettagli.style.fontSize = '11px';
      dettagli.style.color = 'var(--grigio)';
      dettagli.style.fontWeight = '700';
      info.append(nome, dettagli);

      const btnRimuovi = el('button', 'tb tb-pericolo', 'Rimuovi', () => {
        const i = scelti.indexOf(s);
        if (i >= 0) scelti.splice(i, 1);
        ridisegna();
      });
      btnRimuovi.style.minHeight = '32px';
      btnRimuovi.style.fontSize = '12px';
      btnRimuovi.style.padding = '0 10px';

      riga.append(info, btnRimuovi);
      elenco.append(riga);
    }
  }

  fileScelta.addEventListener('change', () => {
    const nuovi = [...fileScelta.files];
    fileScelta.value = '';
    for (const file of nuovi) {
      scelti.push({
        file,
        nome: file.name,
        chiave: null,
        dimensione: file.size,
        tipo: file.type || '',
      });
    }
    ridisegna();
  });

  const btnScegli = el('button', 'tb', 'Scegli file…', () => fileScelta.click());
  btnScegli.style.fontSize = '14px';
  btnScegli.style.padding = '8px 20px';

  const errore = el('div');
  errore.style.color = 'var(--rosso)';
  errore.style.fontWeight = '700';
  errore.style.fontSize = '13px';
  errore.hidden = true;

  let generando = false;

  const corpo = el('div');
  corpo.style.display = 'flex';
  corpo.style.flexDirection = 'column';
  corpo.style.gap = '10px';
  corpo.append(errore, btnScegli, elenco);

  const sfondo = el('div', 'dialogo-sfondo');
  sfondo.style.zIndex = '200';
  const box = el('div', 'dialogo');
  box.style.width = 'min(700px, 92vw)';
  box.style.maxHeight = '85vh';
  box.style.overflow = 'hidden';
  box.style.display = 'flex';
  box.style.flexDirection = 'column';

  const h = el('h2', 'dialogo-titolo', 'Aggiungi materiale — ' + f);
  h.style.margin = '0 -22px 6px';
  h.style.padding = '12px 20px';
  h.style.background = 'var(--blu)';
  h.style.borderBottom = 'var(--bordo-grosso)';
  h.style.color = '#fff';
  h.style.fontFamily = 'var(--titolo)';
  h.style.fontWeight = '800';
  h.style.fontSize = '19px';

  const interno = el('div');
  interno.style.padding = '0 22px 20px';
  interno.style.display = 'flex';
  interno.style.flexDirection = 'column';
  interno.style.gap = '14px';
  interno.style.flex = '1';
  interno.style.overflow = 'auto';
  interno.append(corpo);

  const riga = el('div', 'dialogo-azioni');
  const btnAnnulla = el('button', 'tb', 'Annulla', () => sfondo.remove());
  btnAnnulla.style.fontSize = '14px';
  btnAnnulla.style.padding = '8px 20px';
  const btnRigenera = el('button', 'tb tb-primario', 'Rigenera PDF', async () => {
    if (!scelti.length) {
      errore.textContent = 'Scegli almeno un file.';
      errore.hidden = false;
      return;
    }
    if (generando) return;
    generando = true;
    btnRigenera.disabled = true;
    btnRigenera.textContent = 'Rigenerazione in corso…';
    errore.hidden = true;
    try {
      const bozzaId = 'temp-' + Date.now().toString(16);
      const salvaRisposta = await postJson('/api/bozze/salva', {
        id: '',
        materiaPrecedente: m,
        materia: m,
        nome: f.replace(/\.pdf$/i, '') + ' - aggiunta',
        opzioni: {},
        files: scelti.map(s => ({
          nome: s.nome,
          chiave: null,
          dimensione: s.dimensione,
          tipo: s.tipo,
        })),
      });
      const bozzaIdReale = salvaRisposta.id;
      const fileConChiave = scelti.map((s, i) => ({
        ...s,
        chiave: salvaRisposta.files[i].chiave,
      }));
      for (const s of fileConChiave) {
        const q = new URLSearchParams({ materia: m, id: bozzaIdReale, chiave: s.chiave });
        const r = await fetch('/api/bozze/file?' + q, { method: 'POST', body: s.file });
        if (!r.ok) {
          const d = await r.json().catch(() => ({}));
          throw new Error(d.errore || 'Caricamento di "' + s.nome + '" non riuscito');
        }
      }
      await postJson('/api/lezione/rigenera-da-bozza', {
        materia: m,
        pdf: f,
        bozza_id: bozzaIdReale,
      });
      sfondo.remove();
      location.reload();
    } catch (e) {
      errore.textContent = e.message;
      errore.hidden = false;
    } finally {
      generando = false;
      btnRigenera.disabled = false;
      btnRigenera.textContent = 'Rigenera PDF';
    }
  });
  btnRigenera.style.fontSize = '14px';
  btnRigenera.style.padding = '8px 24px';
  riga.append(btnAnnulla, btnRigenera);
  interno.append(riga);

  box.append(h, interno);
  sfondo.append(box);
  document.body.append(sfondo);

  ridisegna();
}
