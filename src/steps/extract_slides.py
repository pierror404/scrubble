"""Passo 3 (regole): PDF delle slide -> testo e immagini PNG delle slide da mostrare.
Per PowerPoint: converti prima in PDF con LibreOffice."""
from __future__ import annotations

import json

from ..context import Context
from ..models import Slide


def run(ctx: Context) -> None:
    inp, out = ctx.lesson.input_dir, ctx.lesson.out_dir
    fixture = inp / "slides_fixture.json"  # per provare senza PyMuPDF
    if fixture.exists():
        data = json.loads(fixture.read_text(encoding="utf-8"))
        ctx.save("slides.json", [Slide(index=i, **d) for i, d in enumerate(data, start=1)])
        return

    pdfs = sorted(inp.glob("*.pdf"))
    if not pdfs:  # le slide sono opzionali
        ctx.save("slides.json", [])
        return

    import fitz  # PyMuPDF

    (out / "images").mkdir(parents=True, exist_ok=True)
    slides: list[Slide] = []
    doc = fitz.open(pdfs[0])
    for i, page in enumerate(doc, start=1):
        text = page.get_text().strip()
        lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
        title = lines[0] if lines else f"Slide {i}"
        visual = bool(page.get_images(full=True)) or len(page.get_drawings()) >= ctx.cfg.visual_min_drawings
        image = None
        if visual:
            image = f"images/slide_{i:02d}.png"
            page.get_pixmap(dpi=ctx.cfg.slide_dpi).save(str(out / image))
        slides.append(Slide(index=i, title=title, text=text, image=image, is_visual=visual))
    ctx.save("slides.json", slides)