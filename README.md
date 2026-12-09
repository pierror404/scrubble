# Claudy-notes

Progetto di Gestione dell'Innovazione e dei Progetti del gruppo Claudyboys

## Avviare l'interfaccia

Su Windows, fai doppio clic su `avvia-ui.bat`: si aprirà Scrubble nel browser. Dalla UI puoi creare una materia, caricare una registrazione audio e/o un PDF di slide, aggiungere appunti `.md` o `.txt`, generare il capitolo e leggere il PDF risultante. La generazione usa i modelli e il template configurati in `config/default.toml`.

Struttura delle cartelle:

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
        └── output/           # copia completa del template, lessons/, immagini/, libro.pdf
```