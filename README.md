# Scrubble

Progetto di Gestione dell'Innovazione e dei Progetti del gruppo Claudyboys
Da registrazione, slide e appunti a un capitolo in PDF per ogni lezione.
 
## Avvio rapido
 
### Requisiti
 
- Python **3.11 o successivo**
- Solo per la modalità reale (non serve per la modalità di prova):
  - [Ollama](https://ollama.com) installato e in esecuzione
  - qualche GB libero per i modelli (Whisper, bge-m3, qwen3)
 
### 1. Installazione
 
Tutti i comandi vanno lanciati dalla cartella principale del progetto.
 
```bash
git clone https://github.com/pierror404/claudy-notes.git
cd claudy-notes
python -m venv .venv
```
 
Attiva l'ambiente virtuale:
 
```bash
# Windows (PowerShell)
.venv\Scripts\Activate.ps1
# Linux / macOS
source .venv/bin/activate
```
 
Installa le dipendenze:
 
```bash
pip install -e ".[dev]"          # base + test: basta per la modalità di prova
pip install -e ".[real,dev]"     # aggiunge Whisper, embedding, Ollama, PyMuPDF, Typst
```
 
### 2. Prova senza modelli (modalità `--fake`)
 
La modalità `--fake` usa adattatori finti: non scarica modelli e non serve Ollama.
È il modo più veloce per vedere se tutto funziona.
 
```bash
python -m src.cli run data/lezioni/demo --fake
```
 
La cartella `data/lezioni/demo/` (con `input/`, `work/` e `output/`) viene creata da sola.
Dovresti vedere i 7 passi (`transcribe` → `render`) e alla fine
`Fatto. Output in data/lezioni/demo/output`. Puoi mettere degli appunti `.md` in
`data/lezioni/demo/input/` e rilanciare con `--force` per vedere un capitolo con del testo.
 
### 3. Modalità reale
 
1. Scarica il modello LLM con Ollama (il nome deve coincidere con `llm_model` in `config/default.toml`):
 
```bash
ollama pull qwen3:4b
```
 
2. Prepara la cartella della lezione in `data/lezioni/<id>/input/`. Ogni file è facoltativo:
 
   | File | Uso |
   |---|---|
   | un file audio (`.wav`, `.mp3`, `.m4a`, `.flac`, `.ogg`, `.aac`) | registrazione da trascrivere (si usa il primo in ordine alfabetico) |
   | un `.pdf` | slide della lezione (PowerPoint: convertilo prima in PDF) |
   | file `.md` o `.txt` | appunti dello studente |
 
3. Avvia la pipeline:
 
```bash
python -m src.cli run data/lezioni/<id>
```
 
   Al primo avvio i modelli di trascrizione (`large-v3-turbo`) e di embedding (`BAAI/bge-m3`)
   vengono scaricati automaticamente da Hugging Face: può volerci un po'.
 
> **Template Typst:** il passo `render` cerca `templates/libro.typ` (vedi `template_path` in
> `config/default.toml`). Il file deve esistere ed esportare una funzione `libro`, altrimenti la
> compilazione del PDF fallisce.
 
### Risultato
 
- `data/lezioni/<id>/output/capitolo.typ` e `libro.pdf`: il capitolo finale
- `data/lezioni/<id>/work/`: file intermedi (`segments.json`, `blocks.json`, `alignment.json`, `plan.json`, `check.json`…) e `status.json` con lo stato dell'ultimo passo
 
### Comandi utili
 
| Comando | Cosa fa |
|---|---|
| `python -m src.cli steps` | elenca i passi della pipeline |
| `python -m src.cli run <lezione>` | esegue tutta la pipeline, saltando i passi già fatti |
| `python -m src.cli run <lezione> --force` | rifà tutti i passi |
| `python -m src.cli run <lezione> --from align` | rifà `align` e tutti i passi successivi |
| `python -m src.cli step <passo> <lezione>` | esegue un solo passo |
| `--config percorso.toml` | usa un file di configurazione diverso da `config/default.toml` |
| `--fake` | usa gli adattatori finti (nessun modello) |
 
### Configurazione
 
Tutte le impostazioni sono in `config/default.toml`: backend (`faster-whisper`, `ollama`, …),
nomi dei modelli, lingua, indirizzo di Ollama (`ollama_host`) e soglie della pipeline.
Ogni backend si può impostare a `"fake"` singolarmente.
 
### Test
 
```bash
python -m pytest test/test-smoke.py
```
 
## Avviare l'interfaccia

Su Windows, fai doppio clic su `avvia-ui.bat`: si aprirà Scrubble nel browser. Dalla UI puoi creare una materia, caricare una registrazione audio e/o un PDF di slide, aggiungere appunti `.md` o `.txt`, generare il capitolo e leggere il PDF risultante. La generazione usa i modelli e il template configurati in `config/default.toml`.

## Struttura delle cartelle:

```text
./
├── pyproject.toml            # dipendenze e versioni (uv o venv)
├── README.md
├── .gitignore                # data/, modelli scaricati, .venv
├── config/
│   └── default.toml          # nomi dei modelli, soglie, percorsi
├── templates/
│   └── libro.typ             # il tuo template già pronto
├── src/
│   ├── cli.py                # "libro run <lezione>", "libro step <nome>"
│   ├── config.py
│   ├── models.py             # pydantic: Blocco, Slide, Abbinamento, Piano, Capitolo
│   ├── pipeline.py           # esegue i passi in ordine, salta quelli già fatti
│   ├── steps/                # codice deterministico: i passi della pipeline
│   │   ├── transcribe.py
│   │   ├── clean.py
│   │   ├── extract_slides.py
│   │   ├── align.py
│   │   ├── plan.py
│   │   ├── check.py
│   │   └── render.py
│   ├── adapters/             # tutto ciò che parla con modelli o programmi esterni
│   │   ├── asr.py            # Parakeet / faster-whisper
│   │   ├── embeddings.py
│   │   ├── llm.py            # Ollama
│   │   └── typst.py
|   ├── ui/
|   |   ├── app.py            # avvio dell'interfaccia
|   |   ├── pages/            # carica lezione · avanzamento · risultato e dubbi
|   |   └── assets/
│   └── util/                 # escape per Typst, gestione dei tempi
├── tests/
│   ├── fixtures/             # lezione finta di 2 minuti
│   └── test_*.py
├── eval/                     # verità di riferimento e script di misura
├── scripts/
└── data/                     # nel .gitignore
    └── lezioni/<id>/
        ├── input/            # audio, slide.pdf, appunti.md
        ├── work/             # blocks.json, slides.json, alignment.json, plan.json, check.json
        └── output/           # capitolo.typ, immagini/, libro.pdf
```
