import json
import threading
import time
from http.server import ThreadingHTTPServer
from io import BytesIO
from pathlib import Path
from urllib.request import Request, urlopen

import pytest

from src.config import load_config
from src.ui import app, bozze


def make_book(root: Path) -> Path:
    book = root / "templates"
    (book / "lessons").mkdir(parents=True)
    (book / "index.typ").write_text('#include "document-flow.typ"\n', encoding="utf-8")
    (book / "functions.typ").write_text('#let title = ""\n#let subject = ""\n', encoding="utf-8")
    (book / "document-flow.typ").write_text("", encoding="utf-8")
    return book


def create_draft(pdf_dir: Path, materia: str, nome: str, files: list[tuple[str, bytes]]) -> str:
    (pdf_dir / materia).mkdir(parents=True)
    elenco = [{"nome": filename, "dimensione": len(content), "tipo": ""} for filename, content in files]
    saved = bozze.salva(pdf_dir, {"materia": materia, "nome": nome, "files": elenco})
    for metadata, (_, content) in zip(saved["files"], files):
        bozze.scrivi_file(
            pdf_dir, materia, saved["id"], metadata["chiave"], BytesIO(content), len(content)
        )
    return saved["id"]


def test_ui_generation_runs_pipeline_and_publishes_pdf(tmp_path, monkeypatch):
    pdf_dir = (tmp_path / "pdf").resolve()
    pdf_dir.mkdir()
    lesson_id = create_draft(pdf_dir, "Biologia", "Cellula", [("lezione.wav", b"audio")])
    book = make_book(tmp_path)
    cfg = load_config(None, fake=True)
    cfg.min_block_chars = 60
    cfg.book_dir = str(book)

    monkeypatch.setattr(app, "PDF_DIR", pdf_dir)
    monkeypatch.setattr(app, "LESSONS_DIR", tmp_path / "lezioni")
    monkeypatch.setattr(app, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(app, "load_config", lambda _: cfg)
    monkeypatch.setattr(app, "JOBS", {})
    monkeypatch.setattr(app, "ACTIVE_JOBS", {})
    monkeypatch.setattr(app, "JOBS_LOCK", threading.Lock())

    server = ThreadingHTTPServer(("127.0.0.1", 0), app.Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_port}"
    try:
        with urlopen(base + "/") as response:
            html = response.read().decode("utf-8")
            assert response.headers["Cache-Control"] == "no-store"
        assert f'src="app.js?v={app.ASSET_VERSION}"' in html
        with urlopen(base + f"/app.js?v={app.ASSET_VERSION}") as response:
            app_js = response.read().decode("utf-8")
            assert response.headers["Cache-Control"] == "no-store"
        assert f"./bozza.js?v={app.ASSET_VERSION}" in app_js

        request = Request(
            base + "/api/bozze/genera",
            data=json.dumps({"materia": "Biologia", "id": lesson_id}).encode(),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urlopen(request) as response:
            job_id = json.loads(response.read())["id"]

        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            with urlopen(base + "/api/generazioni/" + job_id) as response:
                status = json.loads(response.read())
                assert response.headers["Cache-Control"] == "no-store"
            if status["state"] in {"done", "error"}:
                break
            time.sleep(0.02)

        assert status["state"] == "done", status.get("error")
        generated = pdf_dir / "Biologia" / "Cellula.pdf"
        assert generated.read_bytes().startswith(b"%PDF-fake")
        assert not (pdf_dir / "Biologia" / bozze.NOME_CARTELLA / lesson_id).exists()
        assert (tmp_path / "lezioni" / f"ui-{lesson_id}" / "work" / "status.json").is_file()
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


@pytest.mark.parametrize(
    ("files", "message"),
    [
        ([("appunti.md", b"appunti")], "registrazione audio o un PDF"),
        ([("a.wav", b"a"), ("b.mp3", b"b")], "una sola registrazione audio"),
        ([("slides.pdf", b"pdf"), ("altre.pdf", b"pdf")], "un solo PDF di slide"),
    ],
)
def test_ui_rejects_materials_the_pipeline_cannot_process(tmp_path, monkeypatch, files, message):
    pdf_dir = (tmp_path / "pdf").resolve()
    pdf_dir.mkdir()
    lesson_id = create_draft(pdf_dir, "Biologia", "Cellula", files)
    monkeypatch.setattr(app, "PDF_DIR", pdf_dir)

    with pytest.raises(ValueError, match=message):
        app.start_generation("Biologia", lesson_id)


def test_ui_accepts_audio_and_slides_in_the_same_draft(tmp_path, monkeypatch):
    pdf_dir = (tmp_path / "pdf").resolve()
    pdf_dir.mkdir()
    lesson_id = create_draft(
        pdf_dir, "Biologia", "Cellula",
        [("lezione.wav", b"audio"), ("slide.pdf", b"%PDF"), ("appunti.md", b"testo")],
    )
    monkeypatch.setattr(app, "PDF_DIR", pdf_dir)

    files = app._draft_source_files("Biologia", lesson_id)

    assert len(files["audio"]) == 1
    assert len(files["slides"]) == 1
    assert len(files["notes"]) == 1
