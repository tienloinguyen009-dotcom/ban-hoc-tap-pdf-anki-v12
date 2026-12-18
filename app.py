import os, tempfile, unicodedata
from urllib.parse import quote
from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from starlette.background import BackgroundTask
import core

MAX_MB = int(os.environ.get("MAX_PDF_MB", "300"))
app = FastAPI(title="Ban Học Tập · PDF → Anki")

@app.get("/healthz")
def health(): return {"ok": True}

def _inspect_resp(bid, filename, ext, lang, img=False):
    try: b = core.reader(bid); ch = b.chapters(); has = bool(getattr(b, "hl", False)) or bool(b.text(1, min(b.n, 5), 3000).strip())
    except Exception as e: raise HTTPException(400, f"Không đọc được file: {e}")
    return {"book_id": bid, "pages": b.n, "filename": filename, "chapters": ch, "has_text": has, "scanned": img or not has,
            "virtual": ext != ".pdf" and not img, "ext": ext,
            "bi": bool(getattr(b, "bi", False)), "pairs": getattr(b, "pairs", 0), "lang": lang, "sample": getattr(b, "sample", []),
            "hl": bool(getattr(b, "hl", False)), "hl_count": getattr(b, "hl_count", 0), "hl_skipped": getattr(b, "hl_skipped", 0), "hl_sample": getattr(b, "hl_sample", []),
            "yt": getattr(b, "yt", None), "timed": bool(getattr(b, "units", None))}

class PasteReq(BaseModel):
    text: str
    lang: str = "en"
    mode: str = ""
    title: str = ""

@app.post("/api/paste")
def paste(req: PasteReq):
    if req.lang not in core.LANGS: raise HTTPException(400, "Ngôn ngữ không hỗ trợ")
    # Người dùng bỏ trống tiêu đề → lấy dòng đầu tiên có nghĩa của văn bản (thay vì "Văn bản dán"); file xuất sẽ là "(BHT) 📚 <tiêu đề>.apkg"
    title = req.title.strip() or core.guess_title(req.text, req.lang) or "Văn bản dán"
    try: bid = core.save_text(req.text, req.lang, req.mode, title=title)
    except ValueError as e: raise HTTPException(400, str(e))
    resp = _inspect_resp(bid, title, ".txt", req.lang); resp["title"] = title
    return resp

@app.post("/api/inspect")
def inspect(files: list[UploadFile] = File(...), mode: str = Form(""), lang: str = Form("en")):
    if lang not in core.LANGS: raise HTTPException(400, "Ngôn ngữ không hỗ trợ")
    exts = [os.path.splitext(f.filename or "")[1].lower() for f in files]
    try:
        if all(e in core.IMG_EXTS for e in exts): bid = core.save_images([(f.filename, f.file) for f in files], MAX_MB << 20)
        elif len(files) == 1: bid = core.save_book(files[0].file, exts[0], MAX_MB << 20, mode, lang)
        else: raise ValueError("Chọn 1 file sách/PDF, hoặc nhiều file ảnh (không trộn lẫn).")
    except ValueError as e: raise HTTPException(413 if "lớn" in str(e) else 400, str(e))
    return _inspect_resp(bid, files[0].filename, exts[0] if len(files) == 1 else "ẢNH", lang, exts[0] in core.IMG_EXTS)

@app.post("/api/test-ai")
def test_ai(provider: str = Form(...), model: str = Form(...), api_key: str = Form(...)):
    try: core.call_ai(provider, model, api_key, 'Return JSON {"ok":true}')
    except Exception as e: raise HTTPException(400, str(e))
    return {"message": "Kết nối AI thành công."}

@app.post("/api/analyze")
def analyze(book_id: str = Form(...), start_page: int = Form(...), end_page: int = Form(...),
            lang: str = Form(...), level: str = Form(...), provider: str = Form(...),
            model: str = Form(...), api_key: str = Form(...), mode: str = Form(""), practice: str = Form(""), known: str = Form("")):
    if lang not in core.LANGS: raise HTTPException(400, "Ngôn ngữ không hỗ trợ")
    try: b = core.reader(book_id)
    except FileNotFoundError: raise HTTPException(404, "BOOK_MISSING: hãy tải lại file")
    try: text = b.text(start_page, end_page, lang=lang)
    except Exception as e: raise HTTPException(502, f"Đọc/OCR lỗi: {e}")
    if len(text) < 40: return {"cards": [], "blank": True}
    try: cards = core.parse_cards(core.call_ai(provider, model, api_key, (core.build_prompt_bi(lang, level, text, bool(practice), known.split("|")) if mode == "bi" else core.build_prompt(lang, level, text, practice=bool(practice), known=known.split("|")))), lang)
    except Exception as e: raise HTTPException(502, f"AI lỗi: {e}")
    for c in cards: c["page"] = start_page
    return {"cards": cards}

@app.post("/api/analyze-hl")
def analyze_hl(book_id: str = Form(...), start_page: int = Form(...), end_page: int = Form(...),
               lang: str = Form(...), level: str = Form(""), provider: str = Form(...),
               model: str = Form(...), api_key: str = Form(...), mode: str = Form(""), practice: str = Form("")):
    """Thẻ từ vựng từ file highlight: mỗi chỗ đã tô = một thẻ; câu chứa nó là Ví dụ 1 (tô đúng chữ đã highlight)."""
    if lang not in core.LANGS: raise HTTPException(400, "Ngôn ngữ không hỗ trợ")
    try: b = core.reader(book_id)
    except FileNotFoundError: raise HTTPException(404, "BOOK_MISSING: hãy tải lại file")
    if not getattr(b, "hl", False): raise HTTPException(400, "File này không phải file highlight — hãy chọn lại nguồn ‘File đã highlight’ và tải lại.")
    items = core.hl_items(b.marked(start_page, end_page), lang)
    if not items: return {"cards": [], "blank": True, "missing": 0}
    cards, missing = [], 0
    try:
        for k in range(0, len(items), core._hl_batch(bool(practice))):          # mỗi lần gọi AI tối đa HL_BATCH chỗ tô (mỗi thẻ nay kèm ngân hàng luyện dịch → output dài hơn)
            batch = items[k:k + core._hl_batch(bool(practice))]
            got = core.parse_hl_cards(core.call_ai(provider, model, api_key, core.build_prompt_hl(lang, level, batch, bool(practice))), batch, lang)
            missing += len(batch) - len(got); cards += got
    except Exception as e: raise HTTPException(502, f"AI lỗi: {e}")
    for c in cards: c["page"] = start_page
    return {"cards": cards, "missing": missing}

@app.post("/api/analyze-dialogue")
def analyze_dialogue(book_id: str = Form(...), start_page: int = Form(...), end_page: int = Form(...), lang: str = Form(...),
                     level: str = Form("B2+"), n: int = Form(6), provider: str = Form(...), model: str = Form(...), api_key: str = Form(...)):
    """Chọn các câu hội thoại hay, đáng học trong đoạn; nếu nguồn có mốc thời gian (phụ đề) thì ghi lại giây của câu."""
    if lang not in core.LANGS: raise HTTPException(400, "Ngôn ngữ không hỗ trợ")
    try: b = core.reader(book_id)
    except FileNotFoundError: raise HTTPException(404, "BOOK_MISSING: hãy tải lại file")
    try: text = b.text(start_page, end_page, lang=lang)
    except Exception as e: raise HTTPException(502, f"Đọc/OCR lỗi: {e}")
    if len(text) < 60: return {"cards": [], "blank": True}
    n = max(1, min(int(n), 15))
    try: cards = core.parse_dialogue(core.call_ai(provider, model, api_key, core.build_prompt_dialogue(lang, level, text, n)), getattr(b, "units", []), getattr(b, "yt", None), start_page)
    except Exception as e: raise HTTPException(502, f"AI lỗi: {e}")
    return {"cards": cards}

@app.post("/api/analyze-qa")
def analyze_qa(book_id: str = Form(...), start_page: int = Form(...), end_page: int = Form(...), lang: str = Form(...),
               kind: str = Form("qa"), qlang: str = Form("vi"), n: int = Form(6), provider: str = Form(...), model: str = Form(...), api_key: str = Form(...)):
    if lang not in core.LANGS or kind not in ("qa", "mcq"): raise HTTPException(400, "Yêu cầu không hợp lệ")
    try: b = core.reader(book_id)
    except FileNotFoundError: raise HTTPException(404, "BOOK_MISSING: hãy tải lại file")
    try: text = b.text(start_page, end_page, lang=lang)
    except Exception as e: raise HTTPException(502, f"Đọc/OCR lỗi: {e}")
    if len(text) < 80: return {"cards": [], "blank": True}
    n = max(1, min(int(n), 20))
    try: cards = core.parse_qa(core.call_ai(provider, model, api_key, core.build_prompt_qa(lang, text, n, qlang, kind)), kind, start_page)
    except Exception as e: raise HTTPException(502, f"AI lỗi: {e}")
    return {"cards": cards}

@app.post("/api/passages")
def passages(book_id: str = Form(...), start_page: int = Form(...), end_page: int = Form(...), lang: str = Form(...)):
    if lang not in core.LANGS: raise HTTPException(400, "Ngôn ngữ không hỗ trợ")
    try: b = core.reader(book_id)
    except FileNotFoundError: raise HTTPException(404, "BOOK_MISSING: hãy tải lại file")
    if getattr(b, "hl", False): return {"passages": core.hl_passages(b.marked(start_page, end_page, cap=200000), lang)}   # chỉ lấy đoạn có chữ đã highlight
    try: text = b.text(start_page, end_page, cap=60000, lang=lang)
    except Exception as e: raise HTTPException(502, f"Đọc/OCR lỗi: {e}")
    return {"passages": core.bi_passages(text, lang) if getattr(b, "bi", False) else core.split_passages(text, lang)}

class ReadReq(BaseModel):
    passages: list[dict]
    lang: str
    level: str
    bi: bool = False
    provider: str
    model: str
    api_key: str
    page: int = 0

@app.post("/api/analyze-reading")
def analyze_reading(req: ReadReq):
    if req.lang not in core.LANGS or not req.passages: raise HTTPException(400, "Yêu cầu không hợp lệ")
    try:
        raw = core.call_ai(req.provider, req.model, req.api_key, core.build_prompt_reading(req.lang, req.level, req.passages, req.bi))
        return {"cards": core.make_reading_cards(req.passages, core.parse_reading(raw), req.bi, req.page)}
    except Exception as e: raise HTTPException(502, f"AI lỗi: {e}")

class PreviewReq(BaseModel):
    card: dict
    lang: str
    book: str = ""
    seq: int = 1

@app.post("/api/preview")
def preview(req: PreviewReq):
    if req.lang not in core.LANGS: raise HTTPException(400, "Ngôn ngữ không hỗ trợ")
    return core.preview(req.card, req.lang, req.book, max(1, req.seq))

class TtsReq(BaseModel):
    items: list[dict]          # [{"i": số thứ tự, "kind": "term"|"ex", "text": "..."}]
    lang: str
    engine: str                # "gtts" | "openai"
    voice: str = ""
    api_key: str = ""

@app.post("/api/tts")
def tts(req: TtsReq):
    if req.lang not in core.LANGS: raise HTTPException(400, "Ngôn ngữ không hỗ trợ")
    out = []
    for it in req.items[:10]:
        try: out.append({"i": it["i"], "kind": it["kind"], "file": core.tts(it["text"], req.lang, req.engine, req.api_key, req.voice)})
        except Exception as e:
            if req.engine == "openai" and ("401" in str(e) or "Thiếu" in str(e) or "429" in str(e)): raise HTTPException(502, str(e))
            out.append({"i": it.get("i"), "kind": it.get("kind"), "error": str(e)[:160]})
    return {"results": out}

@app.get("/api/audio/{name}")
def audio(name: str):
    import re
    p = core.AUDIO_DIR / name
    if not re.fullmatch(r"bht_[0-9a-f]{16}\.mp3", name) or not p.exists(): raise HTTPException(404, "Không có file âm thanh")
    return FileResponse(p, media_type="audio/mpeg")

class ExportReq(BaseModel):
    deck_title: str = "Ban Học Tập"
    lang: str
    cards: list[dict]
    book: str = ""

@app.post("/api/export")
def export(req: ExportReq):
    if req.lang not in core.LANGS: raise HTTPException(400, "Ngôn ngữ không hỗ trợ")
    fd, path = tempfile.mkstemp(suffix=".apkg"); os.close(fd)
    # Tên deck cha và tên file luôn là "(BHT) 📚 <tiêu đề>" (không lặp tiền tố nếu người dùng đã tự gõ)
    deck = core.bht_title(req.deck_title or req.book, req.cards)
    try: n, d, am = core.build_apkg(path, deck, req.lang, req.cards, req.book)
    except Exception as e: os.unlink(path); raise HTTPException(500, f"Không xuất được: {e}")
    if not n: os.unlink(path); raise HTTPException(400, "Không có thẻ hợp lệ để xuất.")
    fname = deck + ".apkg"
    # Content-Disposition: bản ASCII dự phòng + filename*=UTF-8'' (RFC 5987/6266) để trình duyệt giữ nguyên emoji, ngoặc, chữ Việt có dấu
    ascii_fb = unicodedata.normalize("NFKD", fname.replace("Đ", "D").replace("đ", "d")).encode("ascii", "ignore").decode()
    ascii_fb = " ".join(ascii_fb.replace('"', "").replace("\\", "").split()) or "export.apkg"
    cd = f"attachment; filename=\"{ascii_fb}\"; filename*=UTF-8''{quote(fname, safe='')}"
    return FileResponse(path, media_type="application/octet-stream",
                        headers={"Content-Disposition": cd, "X-Exported-Count": str(n), "X-Deck-Count": str(d), "X-Audio-Count": str(am),
                                 "X-Export-Filename": quote(fname, safe="")},
                        background=BackgroundTask(os.unlink, path))

app.mount("/", StaticFiles(directory=os.path.join(os.path.dirname(__file__), "static"), html=True), name="static")
