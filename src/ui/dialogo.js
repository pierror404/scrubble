import { el } from './dom.js';

// Finestra di dialogo con pulsanti a scelta (confirm() non permette di dare un nome ai pulsanti).
// azioni: [{ testo, valore, tipo }], tipo opzionale: 'pericolo' | 'primario'. 'annulla' e il valore restituito con Esc.
// Restituisce una Promise con il valore del pulsante premuto. Il primo pulsante e quello a fuoco (l'azione piu sicura).
export function chiedi({ titolo, messaggio, azioni, annulla }) {
  return new Promise((resolve) => {
    const precedente = document.activeElement;
    const sfondo = el('div', 'dialogo-sfondo');
    const box = el('div', 'dialogo');
    box.setAttribute('role', 'alertdialog');
    box.setAttribute('aria-modal', 'true');
    box.setAttribute('aria-labelledby', 'dialogoTitolo');
    box.setAttribute('aria-describedby', 'dialogoTesto');
    const h = el('h2', 'dialogo-titolo', titolo);
    h.id = 'dialogoTitolo';
    const p = el('p', 'dialogo-testo', messaggio);
    p.id = 'dialogoTesto';
    const riga = el('div', 'dialogo-azioni');

    function chiudi(valore) {
      document.removeEventListener('keydown', tasto, true);
      sfondo.remove();
      if (precedente && precedente.focus)
        precedente.focus();
      resolve(valore);
    }
    function tasto(e) {
      if (e.key === 'Escape') {
        e.preventDefault();
        e.stopPropagation();
        chiudi(annulla);
      } else if (e.key === 'Tab') { // il fuoco resta dentro la finestra
        const bottoni = [...riga.querySelectorAll('button')];
        const primo = bottoni[0], ultimo = bottoni[bottoni.length - 1];
        if (e.shiftKey && document.activeElement === primo) {
          e.preventDefault();
          ultimo.focus();
        } else if (!e.shiftKey && document.activeElement === ultimo) {
          e.preventDefault();
          primo.focus();
        }
      }
    }

    for (const a of azioni)
      riga.appendChild(el('button', 'tb' + (a.tipo ? ' tb-' + a.tipo : ''), a.testo, () => chiudi(a.valore)));
    box.append(h, p, riga);
    sfondo.appendChild(box);
    document.body.appendChild(sfondo);
    document.addEventListener('keydown', tasto, true);
    riga.querySelector('button').focus();
  });
}
