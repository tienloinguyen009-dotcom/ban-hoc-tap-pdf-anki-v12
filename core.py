"""Logic lõi: đọc PDF, gọi AI, dựng thẻ Anki theo mẫu Ban Học Tập (Future Learning Theme)."""
import hashlib, html, json, os, random, re, time
from pathlib import Path
import requests
from pypdf import PdfReader

BASE = Path(__file__).parent
ASSETS = BASE / "assets"
BOOKS = Path(os.environ.get("BOOK_DIR", "/tmp/books")); BOOKS.mkdir(parents=True, exist_ok=True)

# code: (tên cho AI, hệ cấp độ, kiểu phiên âm)
LANGS = {
    "en": ("English", "CEFR", "IPA"), "fr": ("French", "CEFR", "IPA"),
    "de": ("German", "CEFR", "IPA"), "it": ("Italian", "CEFR", "IPA"),
    "ja": ("Japanese", "JLPT", "hiragana reading (furigana), no slashes"),
    "zh": ("Simplified Chinese", "HSK", "pinyin with tone marks, no slashes"),
}
SLOGAN = "«Chăm lo học hỏi là yêu mến Đức Khôn ngoan.» (Kn 6,17)"
FIELDS = ["Từ vựng", "IPA", "Từ loại", "Nghĩa tiếng Việt", "Nghĩa tiếng Anh", "Ví dụ 1", "Nghĩa ví dụ 1",
          "Ví dụ 2", "Nghĩa ví dụ 2", "Classify", "Đồng nghĩa", "Trái nghĩa", "Sắc độ"]
# Trường mới (luôn nằm CUỐI danh sách trường → thẻ cũ không bị xáo trộn): JSON gồm ngân hàng câu luyện dịch + Thesaurus Check + quiz sắc thái.
PRACTICE_FIELD = "Luyện tập"
# Số mục tối đa AI trả về mỗi lượt gọi. Mỗi thẻ nay kèm ngân hàng luyện dịch (≈ 800 token) nên hạ từ 30 xuống để JSON không bị cắt cụt.
# Model có giới hạn output lớn (Gemini 2.5 …) có thể tăng bằng biến môi trường BHT_MAX_ITEMS / BHT_HL_BATCH trên Render.
MAX_ITEMS = max(3, int(os.environ.get("BHT_MAX_ITEMS", "12")))
HL_BATCH = max(2, int(os.environ.get("BHT_HL_BATCH", "8")))
def _cap(practice): return MAX_ITEMS if practice else 30          # không kèm luyện tập → thẻ ngắn, giữ mức 30 mục/lượt như bản gốc
def _hl_batch(practice): return HL_BATCH if practice else 25

# ---------------- TÊN BỘ THẺ & TÊN FILE .apkg: luôn "(BHT) 📚 <tiêu đề>" ----------------
BHT_PREFIX = "(BHT) 📚 "
_BHT_PRE = re.compile(r"^(?:[\s\uFE0F]*(?:\(\s*BHT\s*\)|\U0001F4DA))+[\s\uFE0F]*", re.I)
_FN_SEP = re.compile(r"\s*[:|/\\]+\s*")                       # ký tự cấm dùng làm dấu ngăn → " - "
_FN_BAD = re.compile(r'[*?"<>\x00-\x1f\x7f]')                   # ký tự cấm còn lại (Windows/macOS/Linux) → bỏ

def clean_title(t, max_bytes=150):
    """Chuỗi tiêu đề an toàn làm tên file/deck: giữ emoji, ngoặc đơn, dấu cách, chữ có dấu; chỉ bỏ ký tự cấm (\\ / : * ? \" < > |).
    Bỏ tiền tố (BHT) 📚 nếu người dùng đã tự gõ (tránh lặp) và cắt theo byte UTF-8 để tên file không vượt giới hạn 255 byte."""
    t = str(t or "").strip()
    t = re.sub(r"\.apkg\s*$", "", t, flags=re.I)
    t = _BHT_PRE.sub("", t)
    t = _FN_SEP.sub(" - ", t); t = _FN_BAD.sub("", t)
    t = re.sub(r"\s+", " ", t).strip(" .-")
    while len(t.encode("utf8")) > max_bytes: t = t[:-1]
    return t.strip(" .-")

MODE_NAMES = {"vocab": "Thẻ từ vựng tối giản", "vocab2": "Thẻ từ vựng đặc biệt", "reading": "Thẻ đọc đoạn văn", "qa": "Hỏi đáp tự luận", "mcq": "Trắc nghiệm", "dialogue": "Câu hội thoại hay"}

def mode_label(cards):
    """Tên chế độ tạo thẻ của các thẻ sắp xuất (nhiều chế độ trộn → nối bằng " + ", theo thứ tự xuất hiện)."""
    out = []
    for c in cards or []:
        k = (c or {}).get("ctype") or "vocab"
        if k == "vocab" and (c or {}).get("tab3"): k = "vocab2"      # từ vựng đặc biệt = có tab Tự kiểm tra / Ghi chú
        n = MODE_NAMES.get(k)
        if n and n not in out: out.append(n)
    return " + ".join(out)

def bht_title(t, cards=None):
    """Tên deck cha / tên file (không có đuôi): (BHT) 📚 <tiêu đề> - <tên chế độ tạo thẻ>. Không lặp hậu tố nếu tiêu đề đã có sẵn."""
    label = mode_label(cards)
    title = clean_title(t, 150 - len(label.encode("utf8")) - 3 if label else 150)
    if label and title.lower().endswith(" - " + label.lower()): title = title[: -len(label) - 3].rstrip(" .-")
    title = title or "Ban Học Tập"
    return BHT_PREFIX + title + (" - " + label if label else "")

def export_filename(t, cards=None): return bht_title(t, cards) + ".apkg"

_TS_ONLY = re.compile(r"^\W*(?:\d{1,2}:)?\d{1,2}:\d{2}(?:[.,]\d{1,3})?(?:\s*-->.*)?\W*$")
def guess_title(text, lang="en", maxlen=80):
    """Tiêu đề cho văn bản dán khi người dùng bỏ trống: lấy dòng đầu tiên có nghĩa (bỏ #, mốc thời gian, WEBVTT, dòng tiêu đề cột,
    chỉ số/đường link); dòng quá dài thì lấy câu đầu, rồi cắt gọn theo từ."""
    skip = set(_HEAD_SRC) | set(_HEAD_VI)
    for raw in str(text or "").replace("\r", "\n").split("\n"):
        l = re.sub(r"^[#>*\-\s•·]+", "", raw.strip()).split("\t")[0].strip()
        l = re.sub(r"^(?:\d{1,2}:)?\d{1,2}:\d{2}(?:[.,]\d{1,3})?\s+", "", l).strip()
        if not l or l.upper().startswith(("WEBVTT", "NOTE ", "KIND:", "LANGUAGE:")) or _TS_ONLY.match(l) or re.match(r"https?://", l, re.I): continue
        if l.lower().strip(" :") in skip or len(re.sub(r"[\W\d_]", "", l)) < 3: continue
        if len(l) > maxlen:
            first = re.split(r"(?<=[.!?。！？])\s+", l)[0]
            l = first if len(first) <= maxlen else (l[:maxlen].rsplit(" ", 1)[0] if " " in l[:maxlen] else l[:maxlen]) + "…"
        return l.strip(" .,;:-–—") if not l.endswith("…") else l
    return ""

# ---------------- SÁCH: PDF / EPUB / MOBI / AZW3 / DOC / DOCX ----------------
import json as _json, posixpath, shutil, subprocess, zipfile
from html.parser import HTMLParser
from urllib.parse import unquote
import xml.etree.ElementTree as ET

EXTS = {".pdf", ".epub", ".mobi", ".azw3", ".azw", ".doc", ".docx", ".txt", ".md", ".srt", ".vtt"}
SUB_EXTS = {".srt", ".vtt"}
PAGE_CHARS = 2500   # sách điện tử/Word không có trang: cắt "trang ảo" ~2.500 ký tự

def save_book(stream, ext, max_bytes, mode="", lang="en", title=""):
    ext = ext.lower()
    if ext not in EXTS: raise ValueError("Định dạng không hỗ trợ: " + ext)
    h = hashlib.sha1(); tmp = BOOKS / f"up_{time.time_ns()}.tmp"; n = 0
    with open(tmp, "wb") as f:
        while chunk := stream.read(1 << 20):
            n += len(chunk)
            if n > max_bytes: f.close(); tmp.unlink(); raise ValueError("File quá lớn.")
            h.update(chunk); f.write(chunk)
    if ext in SUB_EXTS:   # phụ đề .srt/.vtt
        data = tmp.read_bytes(); tmp.unlink()
        return save_transcript(_decode_text(data), lang, ext, title=title)
    if mode == "bi":
        if ext not in (".doc", ".docx"): tmp.unlink(); raise ValueError("Chế độ song ngữ chỉ hỗ trợ file .doc / .docx.")
        h.update(f"|bi|{lang}".encode())
    elif mode == "hl":
        if ext not in (".docx", ".pdf"): tmp.unlink(); raise ValueError("Chế độ highlight chỉ hỗ trợ file Word .docx hoặc .pdf (với .doc hãy lưu lại thành .docx).")
        h.update(f"|hl|{lang}".encode())
    bid = h.hexdigest()[:20]; raw = BOOKS / f"{bid}{ext}"; tmp.replace(raw)
    if mode == "hl":
        if not (BOOKS / f"{bid}.json").exists():
            try: d = hl_book(raw, ext, lang)
            except ValueError: raw.unlink(missing_ok=True); raise
            except Exception as e: raw.unlink(missing_ok=True); raise ValueError(f"Không đọc được highlight trong file {ext}: {e}")
            (BOOKS / f"{bid}.json").write_text(_json.dumps(d, ensure_ascii=False), encoding="utf8")
        raw.unlink(missing_ok=True)
    elif mode == "bi" and not (BOOKS / f"{bid}.json").exists():
        try: items = _bi_pairs(raw, ext, lang)
        except ValueError: raise
        except Exception as e: raise ValueError(f"Không đọc được file {ext}: {e}")
        pairs = [(x[1], x[2]) for x in items if x[0] == "pair"]
        if not pairs: raise ValueError(f"Không tách được cặp {LANG_VI[lang]}–Việt. Cần bảng 2 cột ({LANG_VI[lang]} | Việt) hoặc đoạn {LANG_VI[lang]} rồi đoạn Việt xen kẽ.")
        pages, chs = _pair_pages(items)
        (BOOKS / f"{bid}.json").write_text(_json.dumps({"pages": pages, "chapters": chs, "bi": True, "lang": lang, "pairs": len(pairs), "sample": pairs[:6]}, ensure_ascii=False), encoding="utf8")
        raw.unlink()
    elif ext != ".pdf" and not (BOOKS / f"{bid}.json").exists():
        try: blocks = _blocks(raw, ext)
        except ValueError: raise
        except Exception as e: raise ValueError(f"Không đọc được file {ext}: {e}")
        pages, chs = _paginate(blocks, lang)
        if not pages: raise ValueError("File không có chữ để đọc (có thể bị DRM hoặc chỉ là ảnh).")
        (BOOKS / f"{bid}.json").write_text(_json.dumps({"pages": pages, "chapters": chs}, ensure_ascii=False), encoding="utf8")
        raw.unlink()
    return bid
save_pdf = lambda stream, mx: save_book(stream, ".pdf", mx)

def save_text(text, lang="en", mode="", max_chars=40_000_000, title=""):
    """Văn bản dán trực tiếp (không giới hạn số từ ở mức thực dụng) → một 'cuốn' như file tải lên."""
    text = text.replace("\r\n", "\n").replace("\r", "\n").strip()
    if len(text) < 20: raise ValueError("Văn bản quá ngắn.")
    if len(text) > max_chars: raise ValueError("Văn bản quá lớn.")
    if not mode and (cues := parse_timestamped(text)): return save_cues(cues, lang, None, title)   # transcript có mốc thời gian (0:12 …)
    bid = hashlib.sha1(f"{mode}|{lang}|{text}".encode()).hexdigest()[:20]
    if not (BOOKS / f"{bid}.json").exists():
        if mode == "bi":
            items = _bi_items([("row", [x.strip() for x in l.split("\t")]) if "\t" in l else ("p", l.strip()) for l in text.split("\n") if l.strip()], lang)
            pairs = [(x[1], x[2]) for x in items if x[0] == "pair"]
            if not pairs: raise ValueError(f"Không tách được cặp {LANG_VI[lang]}–Việt. Hãy dán xen kẽ: đoạn {LANG_VI[lang]} rồi đoạn Việt (hoặc mỗi dòng: gốc ⇥ Việt).")
            pages, chs = _pair_pages(items)
            d = {"pages": pages, "chapters": chs, "bi": True, "lang": lang, "pairs": len(pairs), "sample": pairs[:6]}
        else:
            blocks = [(0, re.sub(r"\s*\n\s*", " ", b).strip()) for b in re.split(r"\n\s*\n", text) if b.strip()]
            pages, chs = _paginate(blocks, lang)
            d = {"pages": pages, "chapters": chs}
        (BOOKS / f"{bid}.json").write_text(_json.dumps(d, ensure_ascii=False), encoding="utf8")
    return bid

IMG_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".tif", ".tiff", ".bmp", ".gif"}
OCR_LANG = {"en": "eng", "fr": "fra", "de": "deu", "it": "ita", "ja": "jpn", "zh": "chi_sim"}

def _tesseract(path, lang):
    try: r = subprocess.run(["tesseract", str(path), "stdout", "-l", OCR_LANG[lang], "--psm", "3"], capture_output=True, timeout=180)
    except FileNotFoundError: raise RuntimeError("Máy chủ chưa cài Tesseract (OCR). Hãy triển khai bằng Docker (đã kèm Dockerfile).")
    if r.returncode != 0:
        raise RuntimeError("Tesseract lỗi: " + r.stderr.decode("utf8", "replace")[:160])
    t = r.stdout.decode("utf8", "replace")
    if lang in ("ja", "zh"): t = re.sub(r"(?<=[\u3000-\u9fff\uff00-\uffef]) +(?=[\u3000-\u9fff\uff00-\uffef])", "", t)
    return re.sub(r"[ \t]+", " ", t).strip()

class _OcrCache:
    def __init__(s, bid): s.p = BOOKS / f"{bid}.ocr.json"; s.d = _json.loads(s.p.read_text(encoding="utf8")) if s.p.exists() else {}
    def get(s, key, fn):
        if key not in s.d:
            s.d[key] = fn(); s.p.write_text(_json.dumps(s.d, ensure_ascii=False), encoding="utf8")
        return s.d[key]

class _Pdf:
    def __init__(s, p, bid): s.path = p; s.r = PdfReader(str(p)); s.n = len(s.r.pages); s.c = _OcrCache(bid); s.doc = None
    def chapters(s): return outline_chapters(s.r)
    def _ocr(s, i, lang):
        def run():
            import pypdfium2 as pdfium
            if s.doc is None: s.doc = pdfium.PdfDocument(str(s.path))
            img = s.doc[i].render(scale=2.5).to_pil().convert("L")
            tmp = BOOKS / f"o_{time.time_ns()}.png"; img.save(tmp)
            try: return _tesseract(tmp, lang)
            finally: tmp.unlink(missing_ok=True)
        return s.c.get(f"{lang}:{i}", run)
    def text(s, a, b, cap=14000, lang=None):
        parts = []
        for i in range(a - 1, min(b, s.n)):
            try: t = s.r.pages[i].extract_text() or ""
            except Exception: t = ""
            t = re.sub(r"[ \t]+", " ", t).strip()
            if len(t) < 20 and lang: t = s._ocr(i, lang)   # trang scan → OCR
            parts.append(t)
        return "\n\n".join(x for x in parts if x)[:cap]

class _Img:
    def __init__(s, files, bid): s.files = files; s.n = len(files); s.c = _OcrCache(bid)
    def chapters(s): return []
    def text(s, a, b, cap=14000, lang=None):
        if not lang: return ""
        parts = [s.c.get(f"{lang}:{i}", lambda i=i: _tesseract(s.files[i], lang)) for i in range(a - 1, min(b, s.n))]
        return "\n\n".join(x for x in parts if x)[:cap]

class _Txt:
    def __init__(s, p):
        d = _json.loads(p.read_text(encoding="utf8")); s.pages = d["pages"]; s.ch = d["chapters"]; s.n = len(s.pages); s.bi = d.get("bi", False); s.pairs = d.get("pairs", 0); s.sample = d.get("sample", [])
        s.hl = bool(d.get("hl")); s.hl_count = d.get("hl_count", 0); s.hl_skipped = d.get("hl_skipped", 0); s.hl_sample = d.get("hl_sample", [])   # chế độ file highlight
        s.units = d.get("units", []); s.yt = d.get("yt")                                                                                          # chế độ YouTube / phụ đề
    def chapters(s): return s.ch
    def text(s, a, b, cap=14000, lang=None):
        t = "\n\n".join(s.pages[a - 1:b]); return (_unmark(t) if s.hl else t)[:cap]
    def marked(s, a, b, cap=2_000_000): return "\n\n".join(s.pages[a - 1:b])[:cap]   # văn bản kèm dấu ⟦ ⟧ quanh chỗ đã highlight

def save_images(items, max_bytes):
    """items: [(tên file, stream)] → một 'cuốn' gồm nhiều ảnh theo thứ tự tên file."""
    items = sorted(items, key=lambda x: [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", x[0])])
    h = hashlib.sha1(); blobs = []; tot = 0
    for name, st in items:
        d = st.read(); tot += len(d)
        if tot > max_bytes: raise ValueError("File quá lớn.")
        h.update(d); blobs.append((os.path.splitext(name)[1].lower(), d))
    bid = h.hexdigest()[:20]; folder = BOOKS / f"img_{bid}"; folder.mkdir(exist_ok=True); paths = []
    for i, (ext, d) in enumerate(blobs):
        p = folder / f"{i:04d}{ext}"; p.write_bytes(d); paths.append(str(p))
    (BOOKS / f"{bid}.imgs.json").write_text(_json.dumps(paths), encoding="utf8")
    return bid

def reader(bid):
    bid = re.sub(r"[^0-9a-f]", "", bid)
    if (BOOKS / f"{bid}.json").exists(): return _Txt(BOOKS / f"{bid}.json")
    if (BOOKS / f"{bid}.imgs.json").exists(): return _Img(_json.loads((BOOKS / f"{bid}.imgs.json").read_text()), bid)
    if (BOOKS / f"{bid}.pdf").exists(): return _Pdf(BOOKS / f"{bid}.pdf", bid)
    raise FileNotFoundError("BOOK_MISSING")

def outline_chapters(r):
    """Chương lấy từ bookmark PDF (cấp cao nhất; nếu chỉ có 1 mục thì lấy cấp con)."""
    n = len(r.pages)
    def walk(items, depth, out):
        for it in items:
            if isinstance(it, list): walk(it, depth + 1, out); continue
            try: out.append((depth, (it.title or "").strip(), r.get_destination_page_number(it) + 1))
            except Exception: pass
    raw = []
    try: walk(r.outline, 0, raw)
    except Exception: return []
    for d in (0, 1):
        lv = sorted({(p, t) for dd, t, p in raw if dd == d and t}, key=lambda x: x[0])
        if len(lv) >= 2: break
    else: return []
    return [{"title": t[:120], "start": p, "end": max(p, (lv[i + 1][0] - 1) if i + 1 < len(lv) else n)} for i, (p, t) in enumerate(lv)]

# --- HTML/XHTML → khối văn bản [(mức, chữ)], mức 1 = tiêu đề chương ---
_BLOCK = {"p", "div", "br", "li", "tr", "section", "article", "blockquote", "h1", "h2", "h3", "h4", "h5", "h6", "dt", "dd", "pre"}
class _P(HTMLParser):
    def __init__(s, mark): super().__init__(convert_charrefs=True); s.mark = mark; s.out = []; s.buf = []; s.skip = 0
    def flush(s, lvl=0):
        t = re.sub(r"\s+", " ", "".join(s.buf)).strip(); s.buf = []
        if t: s.out.append((lvl, t))
    def handle_starttag(s, tag, a):
        if tag in ("script", "style", "head", "title"): s.skip += 1
        elif tag in _BLOCK: s.flush()
    def handle_endtag(s, tag):
        if tag in ("script", "style", "head", "title"): s.skip = max(0, s.skip - 1)
        elif tag in ("h1", "h2") and s.mark: s.flush(1)
        elif tag in _BLOCK: s.flush()
    def handle_data(s, d):
        if not s.skip: s.buf.append(d)
def _html_blocks(data, mark=False):
    p = _P(mark); p.feed(data if isinstance(data, str) else data.decode("utf-8", "replace")); p.flush(); return p.out

def _epub_blocks(path):
    z = zipfile.ZipFile(path)
    opf = re.search(r'full-path="([^"]+)"', z.read("META-INF/container.xml").decode("utf8", "replace")).group(1)
    od = posixpath.dirname(opf); root = ET.fromstring(z.read(opf))
    loc = lambda e: e.tag.rsplit("}", 1)[-1]
    man = {e.get("id"): e for e in root.iter() if loc(e) == "item"}
    spine = [man[e.get("idref")] for e in root.iter() if loc(e) == "itemref" and e.get("idref") in man]
    full = lambda h: posixpath.normpath(posixpath.join(od, unquote(h.split("#")[0])))
    toc = {}
    for it in man.values():
        try:
            if it.get("media-type") == "application/x-dtbncx+xml":
                for np in ET.fromstring(z.read(full(it.get("href")))).iter():
                    if loc(np) == "navPoint":
                        t = next((x.text for x in np.iter() if loc(x) == "text" and x.text), "")
                        c = next((x.get("src") for x in np.iter() if loc(x) == "content"), "")
                        if t and c: toc.setdefault(full(c), t.strip())
            elif "nav" in (it.get("properties") or ""):
                h = z.read(full(it.get("href"))).decode("utf8", "replace")
                m = re.search(r'<nav[^>]*epub:type="toc"[^>]*>(.*?)</nav>', h, re.S) or re.search(r"<nav.*?</nav>", h, re.S)
                for href, txt in re.findall(r'<a[^>]*href="([^"]+)"[^>]*>(.*?)</a>', m.group(1) if m and m.lastindex else (m.group(0) if m else ""), re.S):
                    t = re.sub(r"<[^>]+>|\s+", " ", txt).strip()
                    if t: toc.setdefault(full(href), t)
        except Exception: pass
    use_toc = sum(full(i.get("href")) in toc for i in spine) >= 2
    out = []
    for it in spine:
        if "html" not in (it.get("media-type") or ""): continue
        p = full(it.get("href"))
        try: data = z.read(p)
        except KeyError: continue
        if use_toc and p in toc: out.append((1, toc[p]))
        out += _html_blocks(data, mark=not use_toc)
    return out

def _docx_blocks(path):
    W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    root = ET.fromstring(zipfile.ZipFile(path).read("word/document.xml")); out = []
    for p in root.iter(W + "p"):
        st = p.find(f"{W}pPr/{W}pStyle"); sty = st.get(W + "val", "") if st is not None else ""
        t = "".join(e.text or "" if e.tag == W + "t" else "\t" if e.tag == W + "tab" else " " if e.tag == W + "br" else "" for e in p.iter()).strip()
        if t: out.append((1 if re.fullmatch(r"(?i)(heading|title|titre|titolo)\s*[12]?|berschrift\s*[12]", sty.replace("Ü", "")) and len(t) < 150 else 0, t))
    return out

def _doc_blocks(path):
    for cmd in (["antiword", "-w", "0", "-m", "UTF-8", str(path)], ["catdoc", "-w", "-d", "utf-8", str(path)]):
        try:
            r = subprocess.run(cmd, capture_output=True, timeout=180)
            if r.returncode == 0 and r.stdout.strip(): return [(0, l.strip()) for l in r.stdout.decode("utf8", "replace").splitlines() if l.strip()]
        except FileNotFoundError: continue
    if shutil.which("soffice"):
        d = BOOKS / f"conv_{time.time_ns()}"; d.mkdir()
        try:
            subprocess.run(["soffice", "--headless", "--convert-to", "docx", "--outdir", str(d), str(path)], capture_output=True, timeout=240)
            return _docx_blocks(next(d.glob("*.docx")))
        finally: shutil.rmtree(d, ignore_errors=True)
    raise ValueError("Máy chủ chưa có antiword/LibreOffice nên chưa đọc được .doc. Hãy lưu thành .docx, hoặc triển khai bằng Docker (đã kèm Dockerfile).")

def _mobi_blocks(path):
    import mobi
    tmp, fp = mobi.extract(str(path))
    try:
        if fp.lower().endswith(".epub"): return _epub_blocks(fp)
        return _html_blocks(Path(fp).read_bytes(), mark=True)
    finally: shutil.rmtree(tmp, ignore_errors=True)

def _txt_blocks(path):
    data = Path(path).read_bytes()
    try: t = data.decode("utf-8-sig")
    except UnicodeDecodeError: t = data.decode("cp1252", "replace")
    return [(0, re.sub(r"\s*\n\s*", " ", b).strip()) for b in re.split(r"\n\s*\n", t.replace("\r\n", "\n")) if b.strip()]

def _blocks(path, ext):
    return {".epub": _epub_blocks, ".docx": _docx_blocks, ".doc": _doc_blocks, ".txt": _txt_blocks, ".md": _txt_blocks}.get(ext, _mobi_blocks)(path)

def _paginate(blocks, lang="en"):
    pages, starts, cur, size = [], [], [], 0
    nb = []
    for lvl, t in blocks:      # khối quá dài (vd. dán 1 cục văn bản) → cắt theo câu để mỗi "đoạn" không phình to
        if len(t) > PAGE_CHARS * 1.5 and lvl == 0:
            nb += [(0, "".join(g) if lang in ("ja", "zh") else " ".join(g)) for g in _group(_sentences(t, lang), len, PAGE_CHARS // 2)]
        else: nb.append((lvl, t))
    blocks = nb
    def flush():
        nonlocal cur, size
        if cur: pages.append("\n".join(cur)); cur, size = [], 0
    for lvl, t in blocks:
        if lvl == 1 and len(t) < 150:
            flush(); starts.append((len(pages) + 1, t[:120]))
        cur.append(t); size += len(t)
        if size >= PAGE_CHARS: flush()
    flush()
    seen, chs = set(), []
    for p, t in starts:
        if p <= len(pages) and p not in seen: seen.add(p); chs.append({"title": t, "start": p})
    for i, c in enumerate(chs): c["end"] = chs[i + 1]["start"] - 1 if i + 1 < len(chs) else len(pages)
    return pages, chs

# ---------------- SONG NGỮ (cột 1: ngoại ngữ · cột 2: tiếng Việt) — .doc/.docx ----------------
LANG_VI = {"en": "Anh", "fr": "Pháp", "de": "Đức", "it": "Ý", "ja": "Nhật", "zh": "Trung"}
LANG_NAME_VI = {"en": "English", "fr": "Français", "de": "Deutsch", "it": "Italiano", "ja": "日本語", "zh": "中文"}
# ký tự CHỈ có trong tiếng Việt (không xuất hiện trong Anh/Pháp/Đức/Ý): đ, ă, ơ, ư và các nguyên âm có dấu thanh dưới/hỏi/ngã/mũ+thanh
_VI = re.compile("[ăđơưạảãấầẩẫậắằẳẵặẹẻẽếềểễệỉĩịọỏõốồổỗộớờởỡợụủũứừửữựỳỵỷỹý]", re.I)
_VIW = re.compile(r"\b(và|của|là|không|một|những|được|trong|cho|với|này|các|người|có|để)\b", re.I)
_CJK = re.compile(r"[\u3040-\u30ff\u3400-\u9fff\uf900-\ufaff]")
def _is_vi(t, lang="en"):
    """Ô/đoạn này là tiếng Việt (True) hay ngoại ngữ (False)?"""
    import unicodedata
    t = unicodedata.normalize("NFC", t)
    if lang in ("ja", "zh"):
        letters = sum(ch.isalpha() for ch in t) or 1
        return len(_CJK.findall(t)) / letters < 0.15
    n = sum(ch.isalpha() for ch in t) or 1
    return len(_VI.findall(t)) / n > 0.03 or len(_VIW.findall(t)) >= 2

def _docx_items(path):
    W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    root = ET.fromstring(zipfile.ZipFile(path).read("word/document.xml")); body = root.find(W + "body")
    pt = lambda p: "".join(e.text or "" if e.tag == W + "t" else " " if e.tag in (W + "tab", W + "br") else "" for e in p.iter()).strip()
    out = []
    for ch in (body if body is not None else []):
        if ch.tag == W + "tbl":
            for tr in ch.iter(W + "tr"):
                out.append(("row", ["\n".join(x for x in (re.sub(r"[ \t]+", " ", pt(p)).strip() for p in tc.iter(W + "p")) if x) for tc in tr.findall(W + "tc")]))
        elif ch.tag == W + "p":
            t = pt(ch)
            if t: out.append(("p", t))
    return out

def _doc_items(path):
    if shutil.which("soffice"):
        d = BOOKS / f"conv_{time.time_ns()}"; d.mkdir()
        try:
            subprocess.run(["soffice", "--headless", "--convert-to", "docx", "--outdir", str(d), str(path)], capture_output=True, timeout=240, env={**os.environ, "HOME": "/tmp"})
            return _docx_items(next(d.glob("*.docx")))
        except StopIteration: pass
        finally: shutil.rmtree(d, ignore_errors=True)
    for cmd in (["antiword", "-w", "0", "-m", "UTF-8", str(path)], ["catdoc", "-w", "-d", "utf-8", str(path)]):
        try:
            r = subprocess.run(cmd, capture_output=True, timeout=180)
            if r.returncode or not r.stdout.strip(): continue
            out = []
            for l in r.stdout.decode("utf8", "replace").splitlines():
                l = l.strip()
                if not l or re.fullmatch(r"[-|+= ]+", l): continue
                if l.startswith("|") and l.count("|") >= 3: out.append(("row", [c.strip() for c in l.strip("|").split("|")]))
                elif "\t" in l: out.append(("row", [c.strip() for c in l.split("\t")]))
                else: out.append(("p", l))
            return out
        except FileNotFoundError: continue
    raise ValueError("Máy chủ chưa đọc được .doc (thiếu antiword/LibreOffice). Hãy lưu thành .docx hoặc triển khai bằng Docker.")

_HEAD_VI = {"vietnamese", "tiếng việt", "vi", "việt", "bản dịch", "translation", "dịch", "target", "tiếng việt nam", "vn"}
_HEAD_SRC = {"english", "tiếng anh", "en", "anh", "original", "bản gốc", "nguyên văn", "source", "français", "francais", "french", "tiếng pháp", "pháp", "fr",
             "deutsch", "german", "tiếng đức", "đức", "de", "italiano", "italian", "tiếng ý", "ý", "it", "日本語", "japanese", "tiếng nhật", "nhật", "ja", "jp",
             "中文", "chinese", "tiếng trung", "trung", "zh", "cn", "原文", "nguồn", "bản gốc"}
_END = re.compile(r"[.!?…。！？:;,，、：；]$")
def _take_title(paras, lang):
    """Những dòng đầu NGẮN, không kết thúc bằng dấu câu (tối đa 3 dòng) = tên bài/chương; phải còn nội dung phía sau."""
    maxlen = 40 if lang in ("ja", "zh") else 110
    t = []
    for p in paras[:3]:
        if len(p) <= maxlen and not _END.search(p.rstrip("\"'”’»)」』 ")): t.append(p)
        else: break
    if len(t) >= len(paras): t = t[:-1]
    return t, paras[len(t):]

def _prop_groups(sy, wts):
    tot = sum(len(s) for s in sy) or 1; wsum = sum(wts) or 1; bnd, k = [], 0
    for w in wts: k += w; bnd.append(k / wsum)
    groups = [[] for _ in wts]; cum = 0
    for s in sy:
        mid = (cum + len(s) / 2) / tot; cum += len(s)
        groups[next((i for i, bd in enumerate(bnd) if mid <= bd), len(wts) - 1)].append(s)
    return groups

def _align(pa, pb):
    """Ghép đoạn gốc với đoạn dịch: bằng số đoạn → ghép 1-1; lệch → ghép theo vị trí tương đối trong bài."""
    if not pa or not pb: return []
    if len(pa) == len(pb): return list(zip(pa, pb))
    out, carry = [], []
    for x, g in zip(pa, _prop_groups(pb, [len(x) for x in pa])):
        if not g: carry.append(x); continue         # đoạn gốc chưa có bản dịch → gộp vào cặp kế tiếp
        out.append((" ".join(carry + [x]), " ".join(g))); carry = []
    if carry and out: out[-1] = (out[-1][0] + " " + " ".join(carry), out[-1][1])
    return out

def _split_pair(x, y, lang):
    """Đoạn quá dài → tách thành các cặp ngắn (theo câu nếu số câu hai bên bằng nhau, nếu không thì chia theo tỉ lệ độ dài)."""
    cjk = lang in ("ja", "zh"); lim = 260 if cjk else 520
    if len(x) <= lim: return [(x, y)]
    sx, sy = _sentences(x, lang), _sentences(y, "vi")
    if len(sx) < 2 or not sy: return [(x, y)]
    if len(sx) == len(sy): return list(zip(sx, sy))
    chunks = _group(sx, len, lim); sp = "" if cjk else " "
    return [(sp.join(g), " ".join(h)) for g, h in zip(chunks, _prop_groups(sy, [sum(map(len, g)) for g in chunks])) if g and h]

def _bi_items(items, lang="en"):
    """items → [("ch", tên bài gốc, tên bài Việt) | ("pair", gốc, Việt)]. Bảng: cột 1 = ngoại ngữ, cột 2 = Việt (tự đổi nếu ngược);
    ô nhiều đoạn = một bài: dòng đầu là tên bài/chương, phần còn lại được ghép đoạn và tách nhỏ."""
    out, ps, pv = [], None, None
    vi = lambda t: _is_vi(t, lang)
    def pair(a, b): out.extend(("pair", s, t) for s, t in _split_pair(a, b, lang))
    def para(t):
        nonlocal ps, pv
        if len(t) < 2 or not any(ch.isalpha() for ch in t): return
        if vi(t):
            if ps: pair(ps, t); ps = None
            else: pv = t
        else:
            if pv: pair(t, pv); pv = None
            else: ps = t
    for kind, v in items:
        if kind == "row":
            cells = [x for x in v if len(x) >= 2 and any(ch.isalpha() for ch in x)]
            if len(cells) >= 2:
                a, b = cells[0], cells[1]
                if vi(a) and not vi(b): a, b = b, a
                if a.split("\n")[0].lower().strip(" :") in _HEAD_SRC and b.split("\n")[0].lower().strip(" :") in _HEAD_VI: continue
                pa = [x.strip() for x in a.split("\n") if x.strip()]; pb = [x.strip() for x in b.split("\n") if x.strip()]
                if len(pa) >= 2 or len(pb) >= 2:                      # ô = một bài viết
                    ta, ra = _take_title(pa, lang); tb, rb = _take_title(pb, "vi")
                    if ta: out.append(("ch", " – ".join(ta), " – ".join(tb))); pb2 = rb if tb else pb
                    else: ra, pb2 = pa, pb
                    for x, y in _align(ra, pb2): pair(x, y)
                else: pair(a, b)
                ps = pv = None
            elif len(cells) == 1: para(cells[0])
        else: para(v)
    return out

def _bi_pairs(path, ext, lang="en"):
    return _bi_items(_docx_items(path) if ext == ".docx" else _doc_items(path), lang)

def _pair_pages(items):
    """→ (các 'trang ảo', các chương). Mỗi bài/chương bắt đầu một trang mới."""
    pages, starts, cur, size = [], [], [], 0
    def flush():
        nonlocal cur, size
        if cur: pages.append("\n\n".join(cur)); cur, size = [], 0
    for it in items:
        if it[0] == "ch": flush(); starts.append((len(pages) + 1, it[1][:120])); continue
        cur.append(f"SRC: {it[1]}\nVI: {it[2]}"); size += len(it[1]) + len(it[2])
        if size >= PAGE_CHARS: flush()
    flush()
    chs, seen = [], set()
    for p, t in starts:
        if p <= len(pages) and p not in seen: seen.add(p); chs.append({"title": t, "start": p})
    if chs and chs[0]["start"] > 1: chs.insert(0, {"title": "Phần đầu", "start": 1})
    for i, ch in enumerate(chs): ch["end"] = chs[i + 1]["start"] - 1 if i + 1 < len(chs) else len(pages)
    return pages, chs

def _practice_spec(lang):
    """Khối JSON bổ sung vào MỖI thẻ: ngân hàng luyện dịch Việt→{ngôn ngữ} (5–6 câu, 3 mức) + Thesaurus Check + quiz sắc thái."""
    name = LANGS[lang][0]
    return f""" "tr": TRANSLATION-PRACTICE BANK, EXACTLY 5 or 6 objects (Vietnamese → {name}) in ascending difficulty, each {{"lv": 1|2|3, "vi": a natural Vietnamese sentence the learner must translate, "en": the model {name} translation, which MUST contain the target item, "tw": the exact substring of "en" that is the target item (inflected form as written there), "alts": [ONE other acceptable {name} translation of the same Vietnamese sentence, still using the target item], "note": max 12 Vietnamese words explaining why this structure / preposition / connector is used}}.
   lv 1 = exactly 2 items: basic, short simple or compound sentences, everyday-life situations.
   lv 2 = exactly 2 items: intermediate, real-world study / workplace / news contexts, containing a collocation or prepositional phrase that goes with the target.
   lv 3 = 1 or 2 items: advanced, academic register (IELTS / academic / philosophy / science), complex sentence, relative clause or inversion.
   The Vietnamese sentences must make the target's meaning unambiguous (so the learner can recall the item) and must differ from ex1/ex2 and from each other. Never put the {name} target word inside "vi".
 "th": THESAURUS CHECK, 2 or 3 objects comparing the target with its closest synonyms (at least one) and one antonym if natural: {{"w": the {name} word/phrase, "rel": "syn" or "ant", "vi": short Vietnamese gloss, "nu": the nuance difference versus the target in Vietnamese (max 15 words), "reg": "formal" or "neutral" or "informal", "co": up to 3 typical collocations of that word, comma-separated}},
 "treg": {{"reg": "formal" or "neutral" or "informal" (register of the TARGET), "co": up to 3 typical collocations of the TARGET, comma-separated}},
 "qz": MINI NUANCE QUIZ, EXACTLY 2 objects: {{"q": a short {name} situation sentence containing ONE blank written "____" (style/context must decide the word), "opts": [the target, one word taken from "th"] (exactly two {name} strings), "a": index 0 or 1 of the correct option, "why": short Vietnamese explanation of why that word fits the register/context and why the other one does not}}. In quiz 1 the TARGET must be the correct answer; in quiz 2 the thesaurus word should be the correct answer, so the learner learns the boundary in both directions."""

def _pr(lang, practice):
    """Phần JSON luyện tập — chỉ chèn khi người dùng bật (tốn thêm ~800 token output / thẻ)."""
    return ",\n" + _practice_spec(lang) if practice else ""

def _known_line(known):
    """Danh sách từ đã có thẻ / đã biết → bảo AI bỏ qua ngay từ đầu (đỡ tốn token output cho các mục sẽ bị loại ở bước lọc trùng)."""
    ks, seen = [], set()
    for k in known or []:
        k = re.sub(r"\s+", " ", str(k)).strip()[:60]
        if k and k.lower() not in seen: seen.add(k.lower()); ks.append(k)
        if len(ks) >= 400: break
    return ("\nDo NOT pick any of these (the learner already has cards for them or already knows them): " + "; ".join(ks) + "\n") if ks else ""

def build_prompt_bi(lang, level, text, practice=False, known=None):
    name, scale, rd = LANGS[lang]; pl = phrase_level(lang, level)
    return f"""You are a lexicographer and a careful {name}–Vietnamese translation reviewer. The TEXT below is a human translation: pairs "SRC:" ({name} original) and "VI:" (the translator's Vietnamese). Older lines may use "EN:" instead of "SRC:".
Pick up to {_cap(practice)} items from the {name} side, in two kinds:
 (1) "word": single words at level {level} or harder ({scale} scale; skip names, numbers, trivial words).
 (2) "phrase": genuinely DIFFICULT multi-word units at level {pl} or harder: idioms, figurative expressions, phrasal/separable verbs, non-obvious collocations, fixed formulas, formal/literary expressions. REJECT transparent combinations. Never pad with easy phrases; aim for ~1/3 phrases only if enough real ones exist.
For each item, align it with the translator's VI line.
Return JSON: {{"cards":[{{
 "kind": "word" or "phrase",
 "term": dictionary/canonical {name} form (for Japanese use kanji form if normal),
 "reading": {rd},
 "pos": part of speech in Vietnamese; for phrases "thành ngữ", "cụm động từ", "kết hợp từ"...,
 "level": {scale} level only,
 "vi": the Vietnamese wording the translator actually used for this item in its pair (copy the matching words from the VI line, in dictionary-style form if natural). If the VI line has no clear equivalent, give the correct dictionary meaning and explain in "note",
 "vi_alt": ONLY if the translator's rendering of this item is wrong, inaccurate or clearly unnatural: a better Vietnamese rendering. Otherwise "". Be conservative: do NOT flag stylistic variation or acceptable paraphrase,
 "en": short English definition (one clause),
 "ex1": the exact {name} sentence from the pair that contains the item, "ex1_vi": the translator's exact VI sentence of that pair,
 "ex1_hl": the exact substring of ex1 that is the item (inflected form as written there), "ex1_vi_hl": the exact substring of the translator's ex1_vi that renders it ("" if the translator has no equivalent),
 "ex1_vi_alt": ONLY if the translator's VI sentence mistranslates the meaning of this item/sentence: a corrected full Vietnamese translation. Otherwise "",
 "note": short Vietnamese explanation of what is wrong when vi_alt or ex1_vi_alt is non-empty (else ""),
 "ex2": a second, different {name} example using the item, "ex2_vi": its Vietnamese translation,
 "ex2_hl": exact substring of ex2 that is the item, "ex2_vi_hl": exact substring of ex2_vi that expresses its meaning,
 "synonyms": up to 4 near-synonyms/equivalent expressions in {name}, each {{"w":word_or_phrase,"vi":short Vietnamese gloss}},
 "antonyms": up to 3 antonyms in the same format ([] if none),
 "shade": ONE line in Vietnamese placing the item on a thesaurus intensity/register scale, e.g. "nhẹ → mạnh: dislike < loathe < detest < abhor — 'detest' mạnh hơn, trang trọng hơn"{_pr(lang, practice)}
}}]}}
{_known_line(known)}Output valid JSON only, no markdown.

TEXT:
{text}"""

# ---------------- AI ----------------
_ORDER = {"CEFR": ["A1", "A2", "B1", "B2", "C1", "C2"], "JLPT": ["N5", "N4", "N3", "N2", "N1"], "HSK": ["1", "2", "3", "4", "5", "6"]}
_PHRASE_MIN = {"CEFR": "B2", "JLPT": "N2", "HSK": "5"}   # cụm từ: tối thiểu B2 / N2 / HSK5

def phrase_level(lang, level):
    """Ngưỡng cho CỤM TỪ = mức nào khó hơn giữa trình độ người dùng chọn và B2 (N2, HSK5)."""
    scale = LANGS[lang][1]; order = _ORDER[scale]
    m = re.search(r"(A[12]|B[12]|C[12]|N[1-5]|\d)", level.replace("HSK", "").replace("JLPT", "").strip())
    user = m.group(1) if m else _PHRASE_MIN[scale]
    pm = _PHRASE_MIN[scale]
    pick = user if user in order and order.index(user) > order.index(pm) else pm
    return {"CEFR": pick, "JLPT": "JLPT " + pick, "HSK": "HSK " + pick}[scale]

def build_prompt(lang, level, text, support="Vietnamese", practice=False, known=None):
    name, scale, rd = LANGS[lang]
    pl = phrase_level(lang, level)
    return f"""You are a lexicographer building Anki cards from a {name} text for an advanced learner.
Pick up to {_cap(practice)} items that actually appear in the text, in TWO kinds:
 (1) "word": single words at level {level} or harder ({scale} scale). Skip proper names, numbers, trivial words.
 (2) "phrase": multi-word units at level {pl} or harder, and they must be genuinely DIFFICULT and worth studying: idioms, figurative expressions, phrasal/separable verbs, non-obvious collocations, fixed formulas, set constructions and literary/formal expressions whose meaning or usage a learner cannot guess from the individual words. REJECT transparent combinations (e.g. "go to school", "very good", 'adjective + noun' with literal meaning) and anything below {pl}. Aim for roughly 1/3 of the list as phrases if the text has enough real ones; never pad with easy phrases.
Use dictionary/canonical form (for phrases, the fixed expression with placeholders such as "sb"/"sth" only if natural in that language).
Return JSON: {{"cards":[{{
 "kind": "word" or "phrase",
 "term": the word or phrase in {name} (for Japanese use kanji form if normal),
 "reading": {rd} (for a phrase, the reading of the whole phrase),
 "pos": part of speech in {support}; for phrases use the type, e.g. "thành ngữ", "cụm động từ", "kết hợp từ", "cấu trúc cố định",
 "level": the {scale} level only (e.g. B2, C1 / N2 / HSK5),
 "vi": concise meaning in {support},
 "en": short English definition (one clause),
 "ex1": natural example sentence in {name} using the term exactly as a learner should use it (prefer a sentence from the text), "ex1_vi": {support} translation,
 "ex1_hl": the exact substring of ex1 that is the item, copied character for character in the inflected form used there, "ex1_vi_hl": the exact substring of ex1_vi that expresses its meaning (copied exactly; "" if none),
 "ex2": a second, different example in {name}, "ex2_vi": {support} translation,
 "ex2_hl": exact substring of ex2 that is the item, "ex2_vi_hl": exact substring of ex2_vi that expresses its meaning,
 "synonyms": up to 4 near-synonyms/equivalent expressions in {name}, each as {{"w":word_or_phrase,"vi":short {support} gloss}},
 "antonyms": up to 3 antonyms/opposites in {name} in the same format ([] if none exist),
 "shade": ONE line in {support} placing the term on a thesaurus intensity/register scale, e.g. "nhẹ → mạnh: dislike < loathe < detest < abhor — 'detest' mạnh hơn, trang trọng hơn"{_pr(lang, practice)}
}}]}}
{_known_line(known)}Output valid JSON only, no markdown.

TEXT:
{text}"""

def _post(url, **kw):
    err = None
    for i in range(3):
        try:
            r = requests.post(url, timeout=150, **kw)
            if r.status_code in (429, 500, 502, 503, 504): err = f"HTTP {r.status_code}"; time.sleep(4 * (i + 1)); continue
            if r.status_code >= 400:
                try: msg = r.json()["error"]["message"]
                except Exception: msg = r.text[:200]
                raise RuntimeError(f"{r.status_code}: {msg}")
            return r.json()
        except requests.RequestException as e:
            err = str(e)
            if i >= 1: break          # lỗi mạng/timeout: tối đa 2 lần (mỗi lần AI có thể đã tính phí)
            time.sleep(3)
    raise RuntimeError(err or "Lỗi mạng")

def _gen_cfg(model):
    cfg = {"responseMimeType": "application/json"}
    # Gemini 2.5 Flash / Flash-Lite mặc định "suy nghĩ" và tính phí token suy nghĩ như token output; việc trích xuất thẻ không cần → tắt (budget 0).
    if re.search(r"gemini-2\.5-flash", str(model)): cfg["thinkingConfig"] = {"thinkingBudget": 0}
    # Gemini 3.x (vd. gemini-3.5-flash-lite) dùng thinkingLevel thay cho thinkingBudget (gửi cả hai → lỗi 400); riêng Flash-Lite mặc định đã là "minimal" nên không cần cấu hình thêm.
    return cfg

def call_ai(provider, model, key, prompt):
    if provider == "openai":
        d = _post("https://api.openai.com/v1/chat/completions", headers={"Authorization": f"Bearer {key}"},
                  json={"model": model, "response_format": {"type": "json_object"},
                        "messages": [{"role": "user", "content": prompt}]})
        return d["choices"][0]["message"]["content"]
    d = _post(f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
              headers={"x-goog-api-key": key},
              json={"contents": [{"parts": [{"text": prompt}]}], "generationConfig": _gen_cfg(model)})
    return "".join(p.get("text", "") for p in d["candidates"][0]["content"]["parts"])

def _loads(raw):
    """json.loads có cứu dữ liệu: nếu AI bị cắt cụt giữa chừng (hết token), vẫn lấy được các thẻ đã hoàn chỉnh."""
    s = re.sub(r"^```(?:json)?|```$", "", str(raw).strip(), flags=re.M).strip()
    try: return json.loads(s)
    except ValueError as e:
        m = re.search(r'"cards"\s*:\s*\[', s)
        if not m: raise e
        dec, i, out = json.JSONDecoder(), m.end(), []
        while True:
            while i < len(s) and s[i] in " \n\r\t,": i += 1
            if i >= len(s) or s[i] != "{": break
            try: obj, i = dec.raw_decode(s, i)
            except ValueError: break
            out.append(obj)
        if not out: raise e
        return {"cards": out}

_REG = {"formal", "neutral", "informal"}
def _s(x, n=400): return re.sub(r"\s+", " ", str(x if x is not None else "")).strip()[:n]

def _find_target(en, term):
    """Khi AI không chỉ ra 'tw': dò dạng chia của từ mục tiêu trong câu."""
    t = str(term or "").strip()
    if not t: return ""
    for pat in (_flex(t), re.escape(t)):
        if pat:
            m = re.search(pat, en, re.I)
            if m: return m.group(0)
    return ""

def norm_practice(c, lang="en"):
    """Lọc & chuẩn hoá dữ liệu luyện tập do AI sinh (keys tr/th/treg/qz) → dict gọn {"v","l","tr","th","tg","qz"} hoặc None.
    Không bao giờ ném lỗi: dữ liệu hỏng chỉ khiến thẻ không có phần luyện tập, thẻ vẫn hợp lệ."""
    try:
        term = str(c.get("term", "")).strip()
        tr = []
        for x in (c.get("tr") or [])[:10]:
            if not isinstance(x, dict): continue
            vi, en = _s(x.get("vi")), _s(x.get("en"))
            if len(vi) < 3 or len(en) < 3: continue
            try: lv = min(3, max(1, int(x.get("lv"))))
            except (TypeError, ValueError): lv = 2
            tw = _s(x.get("tw"), 80)
            if not tw or tw.lower() not in en.lower(): tw = _find_target(en, term)
            alts = []
            for a in (x.get("alts") or []) if isinstance(x.get("alts"), list) else []:
                a = _s(a)
                if a and a.lower() != en.lower() and a not in alts: alts.append(a)
            tr.append({"lv": lv, "vi": vi, "en": en, "tw": tw, "alts": alts[:3], "note": _s(x.get("note"), 260)})
        tr.sort(key=lambda t: t["lv"]); tr = tr[:6]          # sort ổn định: giữ thứ tự AI trong cùng mức
        th = []
        for x in (c.get("th") or [])[:5]:
            if not isinstance(x, dict) or not _s(x.get("w"), 60): continue
            reg = _s(x.get("reg"), 12).lower()
            th.append({"w": _s(x.get("w"), 60), "rel": "ant" if _s(x.get("rel"), 5).lower().startswith("ant") else "syn", "vi": _s(x.get("vi"), 80),
                       "nu": _s(x.get("nu"), 240), "reg": reg if reg in _REG else "neutral", "co": _s(x.get("co"), 120)})
        th = th[:3]
        if not th:    # AI bỏ sót → dựng tạm từ trường Đồng nghĩa/Trái nghĩa để vẫn có bảng đối chiếu
            for key, rel in (("synonyms", "syn"), ("antonyms", "ant")):
                for x in (c.get(key) or [])[:2 if rel == "syn" else 1]:
                    w, vi = (x.get("w"), x.get("vi")) if isinstance(x, dict) else (x, "")
                    if w: th.append({"w": _s(w, 60), "rel": rel, "vi": _s(vi, 80), "nu": "", "reg": "neutral", "co": ""})
        tgt = c.get("treg") if isinstance(c.get("treg"), dict) else {}
        treg = _s(tgt.get("reg"), 12).lower()
        tg = {"reg": treg if treg in _REG else "neutral", "co": _s(tgt.get("co"), 120)}
        qz = []
        for x in (c.get("qz") or [])[:4]:
            if not isinstance(x, dict) or not isinstance(x.get("opts"), list): continue
            q = _s(x.get("q"), 300); opts = [_s(o, 60) for o in x["opts"] if _s(o, 60)][:3]
            try: a = int(x.get("a"))
            except (TypeError, ValueError): continue
            if len(opts) < 2 or not 0 <= a < len(opts) or not re.search(r"_{2,}|…{1,}|\.{3,}", q): continue
            q = re.sub(r"_{2,}|…+|\.{3,}", "____", q, count=1)
            order = list(range(len(opts))); random.Random(f"{term}|{q}").shuffle(order)      # xáo vị trí đáp án (ổn định theo thẻ)
            qz.append({"q": q, "opts": [opts[k] for k in order], "a": order.index(a), "why": _s(x.get("why"), 360)})
        qz = qz[:2]
        if not (tr or th or qz): return None
        return {"v": 1, "l": lang, "tr": tr, "th": th, "tg": tg, "qz": qz}
    except Exception:
        return None

def _attach_practice(cards, lang):
    for c in cards:
        c["pr"] = norm_practice(c, lang)
        for k in ("tr", "th", "treg", "qz"): c.pop(k, None)
        if not c["pr"]: c.pop("pr")
    return cards

def parse_cards(raw, lang="en"):
    d = _loads(raw)
    d = d.get("cards", []) if isinstance(d, dict) else d
    return _attach_practice([c for c in d if isinstance(c, dict) and str(c.get("term", "")).strip() and str(c.get("vi", "")).strip()], lang)

# ---------------- ANKI ----------------
def _chips(items):
    out = []
    for x in items or []:
        w, vi = (x.get("w"), x.get("vi")) if isinstance(x, dict) else (x, "")
        if w: out.append(f'<span class="chip">{html.escape(str(w))}' + (f' <small>({html.escape(str(vi))})</small>' if vi else "") + "</span>")
    return "".join(out)

AUDIO_FIELDS = ["Âm thanh", "Âm thanh ví dụ", "Âm thanh ví dụ 2"]   # từ/cụm từ · ví dụ 1 · ví dụ 2
AUDIO_DIR = BOOKS / "audio"; AUDIO_DIR.mkdir(exist_ok=True)

def _snd(name):
    return f"[sound:{name}]" if name and re.fullmatch(r"bht_[0-9a-f]{16}\.mp3", str(name)) and (AUDIO_DIR / name).exists() else ""

def _flex(term):
    """Mẫu regex cho dạng biến thể (bit/bitten, mitigated…) của từ/cụm từ La-tinh."""
    out = []
    for w in str(term).split():
        if w.isalpha() and len(w) >= 4:
            out.append(re.escape(w[:-2] if len(w) >= 5 else w[:-1]) + r"\w*")
        else: out.append(re.escape(w))
    return r"\b" + r"\s+".join(out) if out else None

def _hl(sent, frags, term=None, flex=False):
    """Bọc từ/cụm từ (hoặc nghĩa của nó) trong câu bằng <span class="hl">. Ưu tiên đoạn AI chỉ ra, rồi dạng biến thể, rồi khớp nguyên văn."""
    sent = str(sent or "").strip()
    if not sent: return ""
    pats = [re.escape(f.strip()) for f in frags if f and f.strip()]
    if term and flex and _flex(term): pats.append(_flex(term))
    if term and term.strip(): pats.append(re.escape(term.strip()))
    for p in pats:
        m = re.search(p, sent, re.I)
        if m: return html.escape(sent[:m.start()]) + '<span class="hl">' + html.escape(m.group(0)) + "</span>" + html.escape(sent[m.end():])
    return html.escape(sent)

def _vi_parts(vi):
    return sorted([p.strip(" .") for p in re.split(r"[,;/()]", str(vi or "")) if len(p.strip()) >= 2], key=len, reverse=True)

def card_fields(c, lang, audio=False):
    e = lambda k: html.escape(str(c.get(k, "") or "").strip())
    rd = e("reading")
    if rd and LANGS[lang][2] == "IPA" and not rd.startswith("/"): rd = f"/{rd.strip('/')}/"
    t, parts = str(c.get("term", "")).strip(), _vi_parts(c.get("vi"))
    f = [e("term"), rd, e("pos"), e("vi"), e("en"),
         _hl(c.get("ex1"), [c.get("ex1_hl")], t, lang in ("en", "fr", "de", "it")), _hl(c.get("ex1_vi"), [c.get("ex1_vi_hl")] + parts),
         _hl(c.get("ex2"), [c.get("ex2_hl")], t, lang in ("en", "fr", "de", "it")), _hl(c.get("ex2_vi"), [c.get("ex2_vi_hl")] + parts),
         e("level"), _chips(c.get("synonyms")), _chips(c.get("antonyms")), e("shade")]
    if audio: f += [_snd(c.get("audio")), _snd(c.get("audio_ex")), _snd(c.get("audio_ex2"))]
    return f + [practice_json(c, lang)]          # trường "Luyện tập" luôn ở cuối (sau cả các trường âm thanh)

def practice_json(c, lang="en"):
    """JSON gọn, an toàn để nhét vào trường HTML của Anki: < > & được mã hoá \\uXXXX nên {{text:Luyện tập}} trả đúng JSON.
    Tab "Tự kiểm tra / Ghi chú" chỉ có ở chế độ "Thẻ từ vựng đặc biệt" (c["tab3"]); chế độ "tối giản" để trường này trống → thẻ không có tab 3.
    Tích mà thẻ chưa có dữ liệu AI → ghi dấu hiệu rỗng để tab vẫn hiện (tự đánh giá + ghi chú), phần luyện dịch báo "chưa có dữ liệu"."""
    if not c.get("tab3"): return ""
    p = c.get("pr")
    if not isinstance(p, dict) or not (p.get("tr") or p.get("th") or p.get("qz")): p = {"v": 1, "l": lang, "tr": [], "th": [], "qz": []}
    return json.dumps(p, ensure_ascii=False, separators=(",", ":")).replace("&", "\\u0026").replace("<", "\\u003c").replace(">", "\\u003e")

def templates(audio=False):
    rd = lambda n: (ASSETS / n).read_text(encoding="utf8")
    fr, bk = rd("front.html"), rd("back.html")
    if audio:   # mô hình riêng "+ Audio": thẻ không âm thanh vẫn dùng mô hình gốc
        fr = fr.replace('<span class="ipa">{{IPA}}</span>', '<span class="ipa">{{IPA}}</span>\n<span class="bht-snd bht-snd-w">{{Âm thanh}}</span>', 1)
        bk = bk.replace('<p class="example-text">{{Ví dụ 1}}</p>', '<p class="example-text">{{Ví dụ 1}}</p>\n<div class="bht-snd bht-snd-ex">{{Âm thanh ví dụ}}</div>', 1)
        bk = bk.replace('<p class="example-text">{{Ví dụ 2}}</p>', '<p class="example-text">{{Ví dụ 2}}</p>\n<div class="bht-snd bht-snd-ex">{{Âm thanh ví dụ 2}}</div>', 1)
    fr = fr.replace("<!--BHT_FRONT_JS-->", "<script>\n" + rd("front.js") + "\n</script>")
    bk = bk.replace("<!--BHT_BACK_JS-->", "<script>\n" + rd("back.js") + "\n</script>")
    return fr, bk, FIELDS + (AUDIO_FIELDS if audio else []) + [PRACTICE_FIELD], rd("base.css")

# ---------------- ÂM THANH (tùy chọn) ----------------
GTTS_LANG = {"en": "en", "fr": "fr", "de": "de", "it": "it", "ja": "ja", "zh": "zh-CN"}
def tts(text, lang, engine, key="", voice=""):
    text = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", str(text))).strip()[:400]
    if not text: raise ValueError("Văn bản trống")
    name = "bht_" + hashlib.sha1(f"{engine}|{lang}|{voice}|{text}".encode()).hexdigest()[:16] + ".mp3"
    path = AUDIO_DIR / name
    if path.exists() and path.stat().st_size > 200: return name
    if engine == "gtts":
        from gtts import gTTS
        try: gTTS(text=text, lang=GTTS_LANG[lang]).save(str(path))
        except Exception as e: raise RuntimeError(f"gTTS lỗi: {e}")
    elif engine == "openai":
        if not key: raise RuntimeError("Thiếu OpenAI API key cho âm thanh")
        r = requests.post("https://api.openai.com/v1/audio/speech", headers={"Authorization": f"Bearer {key}"}, timeout=90,
                          json={"model": "tts-1", "voice": voice or "alloy", "input": text, "response_format": "mp3"})
        if r.status_code >= 400: raise RuntimeError(f"OpenAI TTS {r.status_code}: {r.text[:160]}")
        path.write_bytes(r.content)
    else: raise ValueError("Engine không hỗ trợ")
    return name

def build_apkg(path, deck_title, lang, cards, book=""):
    import genanki  # cài qua requirements.txt
    all_cards = cards
    cards = [c for c in all_cards if c.get("ctype") not in ("reading", "qa", "mcq", "dialogue")]
    reads = [c for c in all_cards if c.get("ctype") == "reading"]
    qas = [c for c in all_cards if c.get("ctype") == "qa"]; mcqs = [c for c in all_cards if c.get("ctype") == "mcq"]
    dlgs = [c for c in all_cards if c.get("ctype") == "dialogue"]
    ngroups = sum(bool(g) for g in (cards, reads, qas, mcqs, dlgs))
    audio = any(_snd(c.get("audio")) or _snd(c.get("audio_ex")) or _snd(c.get("audio_ex2")) for c in cards)
    fr, bk, flds, css = templates(audio)
    model = genanki.Model(1794662185728 if audio else 1794662185727,
        "Future Learning Theme 10 Fields" + (" + Audio" if audio else ""),
        fields=[{"name": n} for n in flds], templates=[{"name": "Card 1", "qfmt": fr, "afmt": bk}], css=css)
    sid = lambda s: int(hashlib.sha1(s.encode()).hexdigest()[:8], 16) | 1 << 30
    decks, order = {}, []
    for c in cards:
        ch = (c.get("chapter") or "").strip()
        if ch not in order: order.append(ch)
    for i, ch in enumerate(order, 1):
        name = f"{deck_title}::{i:02d}. {ch}" if ch and len(order) > 1 else deck_title
        decks[ch] = genanki.Deck(sid(name), name)
    seen = set(); n = 0; media = set()
    for c in cards:
        f = card_fields(c, lang, audio)
        if not (f[0] and f[3]) or f[0].lower() in seen: continue
        seen.add(f[0].lower())
        if audio:
            media |= {str(AUDIO_DIR / m.group(1)) for x in f[13:16] for m in [re.match(r"\[sound:(.+)\]", x)] if m}
        decks[(c.get("chapter") or "").strip()].add_note(genanki.Note(model=model, fields=f,
            guid=genanki.guid_for(deck_title, lang, f[0]), tags=[f"lang_{lang}", "BanHocTap"]))
        n += 1
    if reads:
        rfr, rbk, rfl, rcss = reading_templates()
        rmodel = genanki.Model(READ_MODEL_ID, READ_MODEL_NAME, fields=[{"name": n} for n in rfl],
                               templates=[{"name": "Card 1", "qfmt": rfr, "afmt": rbk}], css=rcss)
        base = f"{deck_title} · Đọc hiểu" if ngroups > 1 else deck_title
        rorder = list(dict.fromkeys((c.get("chapter") or "").strip() for c in reads)); rdecks = {}
        for i, ch in enumerate(rorder, 1):
            name = f"{base}::{i:02d}. {ch}" if ch and len(rorder) > 1 else base
            rdecks[ch] = genanki.Deck(sid(name), name)
        rseen = set(); seqs = {}
        for c in reads:
            pg = int(c.get("page") or 1); seqs[pg] = seqs.get(pg, 0) + 1
            f = reading_fields(c, lang, book, seqs[pg]); key = "".join(c.get("sents", []))
            if not (f[5] and f[10] and (f[8] or f[9])) or key in rseen: continue
            rseen.add(key)
            rdecks[(c.get("chapter") or "").strip()].add_note(genanki.Note(model=rmodel, fields=f,
                guid=genanki.guid_for(deck_title, lang, "reading", key), tags=[f"lang_{lang}", "BanHocTap", "reading"]))
            n += 1
        decks.update({("R", k): v for k, v in rdecks.items()})
    for kind, mid, mname, label, group in (("qa", QA_MODEL_ID, QA_MODEL_NAME, "Hỏi đáp", qas), ("mcq", MCQ_MODEL_ID, MCQ_MODEL_NAME, "Trắc nghiệm", mcqs),
                                           ("dialogue", DLG_MODEL_ID, DLG_MODEL_NAME, "Hội thoại", dlgs)):
        if not group: continue
        dl = kind == "dialogue"
        qfr, qbk, qfl, qcss = (dialogue_templates if dl else qa_templates)()
        qmodel = genanki.Model(mid, mname, fields=[{"name": x} for x in qfl], templates=[{"name": "Card 1", "qfmt": qfr, "afmt": qbk}], css=qcss)
        base = f"{deck_title} · {label}" if ngroups > 1 else deck_title
        qorder = list(dict.fromkeys((c.get("chapter") or "").strip() for c in group)); qdecks = {}
        for i, ch in enumerate(qorder, 1):
            name = f"{base}::{i:02d}. {ch}" if ch and len(qorder) > 1 else base
            qdecks[ch] = genanki.Deck(sid(name), name)
        qseen = set(); seqs = {}
        for c in group:
            pg = int(c.get("page") or 1); seqs[pg] = seqs.get(pg, 0) + 1
            f = (dialogue_fields if dl else qa_fields)(c, lang, book, seqs[pg]); key = re.sub(r"\s+", " ", str(c.get("text" if dl else "q", ""))).strip().lower()
            if not ((f[6] and f[8]) if dl else (f[4] and f[6])) or key in qseen: continue
            qseen.add(key)
            qdecks[(c.get("chapter") or "").strip()].add_note(genanki.Note(model=qmodel, fields=f,
                guid=genanki.guid_for(deck_title, lang, kind, key), tags=[f"lang_{lang}", "BanHocTap", kind]))
            n += 1
        decks.update({(kind, k): v for k, v in qdecks.items()})
    pkg = genanki.Package(list(decks.values()))
    pkg.media_files = ([str(ASSETS / "_brand_logo.png")] if cards else []) + ([str(ASSETS / READ_LOGO)] if (reads or qas or mcqs or dlgs) else []) + sorted(media)
    pkg.write_to_file(path)
    return n, len(decks), len(media)

# ---------------- THẺ ĐỌC ĐOẠN VĂN ----------------
READ_FIELDS = ["CardID", "TargetLanguage", "SupportLanguage", "Book", "ChapterTitle", "SourceText", "ReadingAid", "FocusWords",
               "Vocabulary", "Grammar", "Translation", "ExtraNotes", "Front", "Back"]
READ_MODEL_ID = 1796434244576   # trùng ID + tên + trường với file mẫu .apkg
READ_MODEL_NAME = "Ban Học tập - Bài đọc đa ngôn ngữ"

def _sentences(text, lang, minlen=None):
    t = re.sub(r"\s+", " ", text).strip()
    if lang in ("ja", "zh"): t = re.sub(r"([。！？!?]+[」』”）)]*)", "\\1\x00", t)
    else: t = re.sub(r"([.!?…]+[\"”’»)\u27e7]*)\s+(?=[\"“‘«(\u27e6]*[A-ZÀ-ÖØ-ÞÁÀẢÃẠĂẮẰẲẴẶÂẤẦẨẪẬÉÈẺẼẸÊẾỀỂỄỆÍÌỈĨỊÓÒỎÕỌÔỐỒỔỖỘƠỚỜỞỠỢÚÙỦŨỤƯỨỪỬỮỰÝỲỶỸỴĐ0-9])", "\\1\x00", t)
    out, pend, cjk = [], "", lang in ("ja", "zh")
    sp = "" if cjk else " "; minlen = minlen if minlen is not None else (6 if cjk else 20)
    for s in t.split("\x00"):
        s = s.strip()
        if not s: continue
        if pend: s, pend = pend + sp + s, ""
        if len(s) < minlen:
            if not cjk and re.fullmatch(r"\W*(?:[A-ZÀ-Ö][\wÀ-ÿ]{0,3}\.\s*)+", s) or not out: pend = s   # viết tắt (Dr., Mr.…) → nối vào câu SAU
            else: out[-1] += sp + s                                                                    # mảnh ngắn khác → gộp vào câu trước
        else: out.append(s)
    if pend: out.append(pend)
    return out

def _group(items, size_of, target):
    out, cur, n = [], [], 0
    for it in items:
        cur.append(it); n += size_of(it)
        if n >= target: out.append(cur); cur, n = [], 0
    if cur:
        if out and n < target * 0.4: out[-1] += cur
        else: out.append(cur)
    return out

def split_passages(text, lang):
    """Chia văn bản thành các đoạn ~700 ký tự (~320 với Nhật/Trung), theo ranh giới câu."""
    sents = [s for blk in re.split(r"\n\s*\n", text) for s in _sentences(blk, lang)]
    ps = [{"sents": g, "tr": None, "lines": False} for g in _group(sents, len, 320 if lang in ("ja", "zh") else 700)]
    return [p for p in ps if sum(map(len, p["sents"])) >= 40]

def bi_passages(text, lang="en"):
    pairs = re.findall(r"(?:SRC|EN): (.*)\nVI: (.*)", text)
    return [{"sents": [a for a, _ in g], "tr": [b for _, b in g], "lines": True} for g in _group(pairs, lambda x: len(x[0]), 320 if lang in ("ja", "zh") else 600)]

def build_prompt_reading(lang, level, passages, bi):
    name, scale, rd = LANGS[lang]; pl = phrase_level(lang, level); blocks = []
    hl = any(p.get("hls") for p in passages)     # chế độ file highlight: từ/cụm từ do người học tô sẵn
    for i, p in enumerate(passages, 1):
        ls = []
        for j, s in enumerate(p["sents"], 1):
            ls.append(f"  [{j}] {s}" + (f"\n      VI: {p['tr'][j - 1]}" if bi and p.get("tr") and j - 1 < len(p["tr"]) else ""))
        blocks.append(f"PASSAGE {i}:\n" + "\n".join(ls) + (("\n  HIGHLIGHTS: " + " ".join(f"[{k}] «{h}»" for k, h in enumerate(p["hls"], 1))) if hl and p.get("hls") else ""))
    tr_rule = ('"fixes": [{"wrong": exact substring of one VI line (may be the whole line) that your own translation renders clearly better — more accurate, more natural or more faithful to the original, or that is a mistranslation, "better": your improved Vietnamese for exactly that substring, "note": short Vietnamese reason}] — the VI column is always the default; suggest only when your version is clearly better (not for mere style/synonym differences), [] otherwise; do NOT output "tr"'
               if bi else '"tr": array of Vietnamese translations, ONE per numbered sentence, same order and count, natural and faithful')
    vi_src = "the translator's VI line of the same passage" if bi else 'your own "tr"'
    pick = (f"""For each passage the learner HIGHLIGHTED the items listed after "HIGHLIGHTS". Make exactly ONE item for every highlight, in the same order: never skip, merge, split or add items, and never replace a highlight by another word. Use kind "word" for a single word and "phrase" for a multi-word unit (idiom, phrasal verb, collocation, fixed formula, grammar pattern). "level" is only the {scale} level label of that item.""" if hl else
            f"""For each passage choose up to 8 items actually present in it, in two kinds:
 (1) "word": single words at level {level} or harder ({scale} scale); skip names, numbers, trivial words.
 (2) "phrase": genuinely DIFFICULT multi-word units at level {pl} or harder (idioms, figurative expressions, phrasal/separable verbs, non-obvious collocations, fixed or literary formulas). REJECT transparent combinations; never pad.""")
    h_line = '"h": the highlight number from HIGHLIGHTS,\n   ' if hl else ""
    src_doc = "the highlight text exactly as given" if hl else f"the exact substring of the passage's {name} text that is this item (inflected form as written, copied character for character)"
    return f"""You are a lexicographer and reading tutor building Anki reading cards from {name} passages for an advanced learner.
{pick}
Return JSON: {{"passages":[{{"p": passage number,
 {tr_rule},
 "items":[{{"kind":"word" or "phrase","term": dictionary/canonical form in {name},
   "reading": {rd},
   "pos": part of speech in Vietnamese (phrases: "thành ngữ", "cụm động từ", "kết hợp từ"...),
   "level": {scale} level only,
   "vi": concise Vietnamese meaning as used in this passage ({'copy the translator\'s wording when it exists' if bi else 'matching your "tr"'}),
   {h_line}"src_hl": {src_doc},
   "vi_hl": the exact substring of {vi_src} that expresses its meaning ("" if none),
   {'"vi_alt": a better Vietnamese rendering ONLY if the translator\'s is wrong, unnatural or clearly less accurate than yours, else "", "note": short Vietnamese reason else "",' if bi else ''}
   "ex": a short NEW natural example sentence in {name} using the item (different from the passage), "ex_vi": its Vietnamese translation, "ex_hl": the exact substring of "ex" that is the item,
   "synonyms":[{{"w":word_or_phrase in {name},"vi":short Vietnamese gloss}}] (max 3),
   "antonyms":[same format] (max 2, [] if none),
   "shade": ONE short Vietnamese line placing the item on a thesaurus intensity/register scale}}]}}]}}
Output valid JSON only, no markdown.

{chr(10).join(blocks)}"""

def parse_reading(raw):
    s = re.sub(r"^```(?:json)?|```$", "", raw.strip(), flags=re.M).strip()
    d = json.loads(s)
    lst = d.get("passages", []) if isinstance(d, dict) else d
    return {int(x.get("p", i + 1)): x for i, x in enumerate(lst) if isinstance(x, dict)}

def make_reading_cards(passages, data, bi, page=0):
    cards = []
    for i, p in enumerate(passages, 1):
        d = data.get(i, {})
        tr = p["tr"] if bi else [str(x) for x in d.get("tr", []) if str(x).strip()]
        raw_items = [it for it in d.get("items", []) if isinstance(it, dict)]
        hls = p.get("hls") or []
        for k, it in enumerate(raw_items):                       # chế độ highlight: src_hl luôn là đúng chữ người học đã tô
            if not hls: break
            try: h = int(it.get("h") or 0)
            except (TypeError, ValueError): h = 0
            if not 1 <= h <= len(hls) and len(raw_items) == len(hls): h = k + 1
            if 1 <= h <= len(hls): it["src_hl"] = hls[h - 1]
        items = [it for it in raw_items if str(it.get("term", "")).strip() and str(it.get("vi", "")).strip()]
        card = {"ctype": "reading", "sents": p["sents"], "lines": p.get("lines", False), "tr": tr, "items": items,
                "fixes": [f for f in d.get("fixes", []) if isinstance(f, dict) and f.get("wrong") and f.get("better")], "page": page}
        if p.get("hl"): card["hl"] = p["hl"]; card["hls"] = hls
        if not tr: card["error"] = "AI không trả bản dịch"
        cards.append(card)
    return cards

def _spans(text, specs):
    spans = []
    for frags, term, flex in specs:
        pats = [re.escape(f.strip()) for f in frags if f and f.strip()]
        if term and flex and _flex(term): pats.append(_flex(term))
        if term and term.strip(): pats.append(re.escape(term.strip()))
        for pt in pats:
            hit = next((m for m in re.finditer(pt, text, re.I) if "\n" not in m.group(0) and all(m.end() <= a or m.start() >= b for a, b in spans)), None)
            if hit: spans.append((hit.start(), hit.end())); break
    return sorted(spans)

def _wrap(text, spans):
    out, pos = [], 0
    for a, b in spans:
        out += [html.escape(text[pos:a]), '<span class="hl">' + html.escape(text[a:b]) + "</span>"]; pos = b
    return "".join(out) + html.escape(text[pos:])

LANG_EN = {"en": "English", "fr": "French", "de": "German", "it": "Italian", "ja": "Japanese", "zh": "Chinese"}
READ_LOGO = "ban_hoc_tap_logo.png"
_BRAND = (f"<div class='bht-brand'><img src='{READ_LOGO}' alt=''><div><div class='bht-name'>Ban Học tập</div>"
          "<div class='bht-motto'>«Chăm lo học hỏi là yêu mến Đức Khôn ngoan.» (Kn 6,17)</div></div></div>")
_E = lambda x: html.escape(str(x or "").strip())

def _lines_html(text, spans, cls):
    """Bọc từ cần tô trong cả khối rồi tách lại thành từng dòng <p>."""
    return "".join(f'<p class="{cls}">{ln}</p>' for ln in _wrap(text, spans).split("\n") if re.sub(r"<[^>]+>", "", ln).strip())

def _wrap_segs(texts, spans):
    """Cắt các vùng tô nổi (tính trên chuỗi nối bằng '\\n') về từng câu rồi bọc <span class="hl">."""
    out, off = [], 0
    for t in texts:
        end = off + len(t)
        out.append(_wrap(t, [(max(a, off) - off, min(b, end) - off) for a, b in spans if a < end and b > off])); off = end + 1
    return out

def _bilingual_html(c, sp_src, sp_tr, src_html, tr_html, tgt):
    """Mục "Song ngữ": 2 cột — ngôn ngữ gốc (trái) | tiếng Việt (phải), mỗi hàng một câu, vẫn tô từ vựng / ngữ pháp / phrase.
    Nếu số câu gốc ≠ số câu dịch (hoặc câu có xuống dòng) thì rơi về 1 hàng gồm cả đoạn gốc và cả bản dịch."""
    sents = [str(x) for x in c.get("sents", [])]; trs = [str(x) for x in c.get("tr", [])]
    head = f"<div class='pr-bi-head'><div>{tgt}</div><div>Tiếng Việt</div></div>"
    if sents and len(sents) == len(trs) and not any("\n" in x for x in sents + trs):
        rows = "".join(f"<div class='pr-bi-row'><div class='pr-bi-en'>{l}</div><div class='pr-bi-vi'>{r}</div></div>"
                       for l, r in zip(_wrap_segs(sents, sp_src), _wrap_segs(trs, sp_tr)))
    else:
        rows = f"<div class='pr-bi-row'><div class='pr-bi-en'>{src_html}</div><div class='pr-bi-vi'>{tr_html}</div></div>"
    return f"<div class='pr-bilingual'>{head}{rows}</div>"

def _thes_html(it):
    out = ""
    if it.get("synonyms"): out += "<span class='pr-k'>≈</span>" + _chips(it["synonyms"])
    if it.get("antonyms"): out += " <span class='pr-k'>≠</span>" + _chips(it["antonyms"])
    return (f"<div class='pr-thes'>{out}</div>" if out else "") + (f"<div class='pr-shade'>{_E(it.get('shade'))}</div>" if it.get("shade") else "")

def _ex_html(it, latin):
    ex = str(it.get("ex") or "").strip()
    if not ex: return ""
    vi = _E(it.get("ex_vi"))
    return f"<div class='pr-example'>Ví dụ: {_hl(ex, [it.get('ex_hl')], it.get('term'), latin)}" + (f"<div class='pr-ex-vi'>{vi}</div>" if vi else "") + "</div>"

def reading_fields(c, lang, book="", seq=1):
    """14 trường theo mẫu 'Ban Học tập - Bài đọc đa ngôn ngữ'; Front/Back dựng sẵn (như file mẫu) và có tô nổi từ trong đoạn gốc + bản dịch."""
    items = [it for it in c.get("items", []) if str(it.get("term", "")).strip()]
    latin = lang in ("en", "fr", "de", "it")
    src = "\n".join(s for s in c.get("sents", [])); tr = "\n".join(c.get("tr", []))
    sp_src = _hl_spans(c.get("sents", []), c["hl"]) if c.get("hl") else _spans(src, [([it.get("src_hl")], str(it["term"]), latin) for it in items])
    src_html = _lines_html(src, sp_src, "pr-source-line")
    sp_tr = _spans(tr, [([it.get("vi_hl")] + _vi_parts(it.get("vi")), None, False) for it in items])
    tr_html = _lines_html(tr, sp_tr, "pr-translation-line")
    words = [it for it in items if it.get("kind") != "phrase"]; phrases = [it for it in items if it.get("kind") == "phrase"]
    vocab = grammar = ""
    if words:
        vocab = "<div class='pr-vocab-list'>" + "".join(
            "<div class='pr-vocab-item'><div class='pr-vocab-top'><span class='pr-word'>" + _E(it["term"]) + "</span>"
            + (f"<span class='pr-reading-pill'>{_E(_ipa(it.get('reading'), lang))}</span>" if it.get("reading") else "")
            + (f"<span class='pr-level'>{_E(it.get('pos'))}{' (' + _E(it.get('level')) + ')' if it.get('level') else ''}</span>" if it.get("pos") or it.get("level") else "") + "</div>"
            + f"<div class='pr-meaning'>{_E(it.get('vi'))}</div>" + _ex_html(it, latin) + _thes_html(it) + "</div>" for it in words) + "</div>"
    if phrases:
        grammar = "<div class='pr-grammar'>" + "".join(
            "<div class='pr-grammar-item'><div class='pr-pattern'>" + _E(it["term"])
            + (f" <span class='pr-reading-pill'>{_E(_ipa(it.get('reading'), lang))}</span>" if it.get("reading") else "") + "</div>"
            + f"<div class='pr-grammar-desc'>{_E(it.get('vi'))}</div>" + _ex_html(it, latin) + _thes_html(it) + "</div>" for it in phrases) + "</div>"
    chips = "".join(f"<span class='pr-chip'>{_E(it['term'])}</span>" for it in items)
    focus = f"<div class='pr-focus'><div class='pr-label'>TỪ VỰNG TRỌNG TÂM</div><div class='pr-chips'>{chips}</div></div>" if chips else ""
    page = int(c.get("page") or 1); cid = f"P{page:03d}-{seq:03d}"; chap = _E(c.get("chapter"))
    title = " · ".join(x for x in (_E(book), f"Trang {page}") if x)
    head = f"<div class='pr-header'><span class='pr-id'>{cid}</span><span class='pr-title'>{title}</span>" + (f"<span class='pr-chapter'>{chap}</span>" if chap else "") + "</div>"
    tgt, sup = LANG_EN[lang], "Vietnamese"; cls = f"pr-card %s pr-lang-{lang}' lang='{lang}"
    aid = _E(c.get("aid")); extra = _E(c.get("extra"))
    front = (f"<div class='{cls % 'pr-front'}'>\n{head}\n<div class='pr-language'>{tgt} <span>→</span> {sup}</div>\n"
             f"<div class='pr-source'>{src_html}</div>" + (f"<div class='pr-reading'><div class='pr-label'>CÁCH ĐỌC</div><div class='pr-muted'>{aid}</div></div>" if aid else "")
             + focus + f"\n<div class='pr-prompt'>💡 Đọc hiểu đoạn văn và tự đoán nghĩa trước khi lật thẻ.</div>{_BRAND}</div>")
    secs = [("📖 ĐOẠN VĂN GỐC", f"<div class='pr-source'>{src_html}</div>")]; n = 0
    for icon, name, body in (("📘", "NGHĨA TỪ VỰNG", vocab), ("⚡", "NGỮ PHÁP &amp; CÁC CỤM PHRASE", grammar), ("🌐", "SONG NGỮ", _bilingual_html(c, sp_src, sp_tr, src_html, tr_html, tgt) if tr_html else "")):
        if body: n += 1; secs.append((f"{icon} {n}. {name}", body))
    back = (f"<div class='{cls % 'pr-back'}'>\n{head}\n" + "\n".join(f"<section class='pr-section'><div class='pr-section-title'>{t}</div>{b}</section>" for t, b in secs)
            + (f"\n<div class='pr-extra'>{extra}</div>" if extra else "") + f"\n{_BRAND}</div>")
    return [cid, tgt, sup, _E(book), chap, src_html, aid, "".join(f"<span class='pr-chip'>{_E(it['term'])}</span>" for it in items),
            vocab, grammar, tr_html, extra, front, back]

def _ipa(rd, lang):
    rd = str(rd or "").strip()
    return f"/{rd.strip('/')}/" if rd and LANGS[lang][2] == "IPA" and not rd.startswith("/") else rd

def reading_templates():
    return "{{Front}}", "{{Back}}", READ_FIELDS, (ASSETS / "reading.css").read_text(encoding="utf8")

# ---------------- THẺ HỎI – ĐÁP (TỰ LUẬN / TRẮC NGHIỆM) ----------------
QA_FIELDS = ["CardID", "Book", "ChapterTitle", "QuestionType", "Question", "Options", "Answer", "Explanation", "Excerpt", "Front", "Back"]
QA_MODEL_ID, MCQ_MODEL_ID = 1796434244601, 1796434244602
QA_MODEL_NAME, MCQ_MODEL_NAME = "Ban Học tập - Hỏi đáp tự luận", "Ban Học tập - Trắc nghiệm"

def build_prompt_qa(lang, text, n, qlang, kind):
    name = LANGS[lang][0]; ql = "Vietnamese" if qlang != "src" else name
    common = f"""You are an experienced teacher writing self-study flashcard questions from a {name} text.
Write {n} questions in {ql} (questions, answers and explanations all in {ql}), based ONLY on the text. Rules:
- Each question must be fully self-contained: name the subject explicitly; never write "according to the text/above/this passage".
- Mix cognitive levels: factual recall, understanding/explaining, inference/analysis. No trivial or ambiguous questions; spread across the whole text.
- "excerpt": the shortest verbatim quote (max 200 characters, in {name}) from the text that supports the answer.
- If the TEXT is given as pairs "SRC:" (original {name}) and "VI:" (a Vietnamese translation), use the content of both; quote the SRC side."""
    if kind == "mcq":
        return common + f"""
Multiple choice: exactly one correct option and 3 plausible, clearly wrong distractors of similar length and style (no "all/none of the above", no joke options).
Return JSON: {{"questions":[{{"q": question, "correct": the correct option text, "distractors": [3 wrong option texts], "explain": 1-2 sentences why the correct option is right, "excerpt": quote}}]}}
Output valid JSON only, no markdown.

TEXT:
{text}"""
    return common + f"""
Open-ended: each answer is a complete, correct model answer of 1-4 sentences, and "key_points" lists 2-4 short points a good answer must contain.
Return JSON: {{"questions":[{{"q": question, "a": model answer, "key_points": [short strings], "excerpt": quote}}]}}
Output valid JSON only, no markdown.

TEXT:
{text}"""

def parse_qa(raw, kind, page=0):
    s = re.sub(r"^```(?:json)?|```$", "", raw.strip(), flags=re.M).strip()
    d = json.loads(s); lst = d.get("questions", []) if isinstance(d, dict) else d
    t = lambda x: str(x or "").strip()
    cards = []
    for x in lst:
        if not isinstance(x, dict) or not t(x.get("q")): continue
        q = t(x["q"])
        if kind == "mcq":
            cor = t(x.get("correct")); ds = []
            for p in x.get("distractors", []):
                if t(p) and t(p).lower() != cor.lower() and t(p) not in ds: ds.append(t(p))
            if not cor or len(ds) < 3: continue
            opts = [cor] + ds[:3]; random.Random(hashlib.sha1(q.encode()).hexdigest()).shuffle(opts)
            cards.append({"ctype": "mcq", "q": q, "opts": opts, "ans": opts.index(cor), "explain": t(x.get("explain")), "excerpt": t(x.get("excerpt")), "page": page})
        else:
            a = t(x.get("a"))
            if not a: continue
            cards.append({"ctype": "qa", "q": q, "a": a, "points": [t(p) for p in x.get("key_points", []) if t(p)][:5], "excerpt": t(x.get("excerpt")), "page": page})
    return cards

def qa_fields(c, lang, book="", seq=1):
    mcq = c.get("ctype") == "mcq"; L = "ABCD"; page = int(c.get("page") or 1)
    cid = f"{'M' if mcq else 'Q'}{page:03d}-{seq:03d}"; chap = _E(c.get("chapter")); q = _E(c.get("q"))
    title = " · ".join(x for x in (_E(book), f"Trang {page}") if x)
    head = f"<div class='pr-header'><span class='pr-id'>{cid}</span><span class='pr-title'>{title}</span>" + (f"<span class='pr-chapter'>{chap}</span>" if chap else "") + "</div>"
    exc = _E(c.get("excerpt")); ex = _E(c.get("explain"))
    quote = f"<section class='pr-section'><div class='pr-section-title'>📎 TRÍCH DẪN NGUỒN</div><div class='qa-excerpt'>{exc}</div></section>" if exc else ""
    if mcq:
        opts = [str(o) for o in c.get("opts", [])]; ans = min(max(int(c.get("ans", 0)), 0), max(len(opts) - 1, 0))
        if len(opts) < 2: opts = opts + ["—"] * (2 - len(opts))
        o_front = "".join(f"<div class='qa-opt'><b>{L[i]}.</b><span>{_E(o)}</span></div>" for i, o in enumerate(opts))
        o_back = "".join(f"<div class='qa-opt{' ok' if i == ans else ''}'><b>{L[i]}.</b><span>{_E(o)}</span>{' <em>✓</em>' if i == ans else ''}</div>" for i, o in enumerate(opts))
        answer = f"{L[ans]}. {opts[ans]}"
        front = (f"<div class='pr-card pr-front pr-qa'>\n{head}\n<div class='pr-language'>TRẮC NGHIỆM</div>\n<div class='qa-q'>{q}</div>\n<div class='qa-opts'>{o_front}</div>\n"
                 f"<div class='pr-prompt'>💡 Chọn đáp án đúng trước khi lật thẻ.</div>{_BRAND}</div>")
        back = (f"<div class='pr-card pr-back pr-qa'>\n{head}\n<section class='pr-section'><div class='pr-section-title'>❓ CÂU HỎI</div><div class='qa-q'>{q}</div><div class='qa-opts'>{o_back}</div></section>\n"
                f"<section class='pr-section'><div class='pr-section-title'>✅ ĐÁP ÁN: {L[ans]}</div><div class='qa-ans'>{_E(opts[ans])}</div>" + (f"<div class='pr-extra'>{ex}</div>" if ex else "") + f"</section>\n{quote}{_BRAND}</div>")
        return [cid, _E(book), chap, "Trắc nghiệm", q, o_front, _E(answer), ex, exc, front, back]
    a = _E(c.get("a")); pts = [_E(p) for p in c.get("points", []) if str(p).strip()]
    plist = "<ul class='qa-points'>" + "".join(f"<li>{p}</li>" for p in pts) + "</ul>" if pts else ""
    front = (f"<div class='pr-card pr-front pr-qa'>\n{head}\n<div class='pr-language'>HỎI – ĐÁP TỰ LUẬN</div>\n<div class='qa-q'>{q}</div>\n"
             f"<div class='pr-prompt'>💡 Tự trả lời (nói hoặc viết) trước khi lật thẻ.</div>{_BRAND}</div>")
    back = (f"<div class='pr-card pr-back pr-qa'>\n{head}\n<section class='pr-section'><div class='pr-section-title'>❓ CÂU HỎI</div><div class='qa-q'>{q}</div></section>\n"
            f"<section class='pr-section'><div class='pr-section-title'>✅ ĐÁP ÁN</div><div class='qa-ans'>{a}</div>{plist}</section>\n{quote}{_BRAND}</div>")
    return [cid, _E(book), chap, "Tự luận", q, "", a, "; ".join(pts), exc, front, back]

def qa_templates():
    return "{{Front}}", "{{Back}}", QA_FIELDS, (ASSETS / "reading.css").read_text(encoding="utf8")

# ---------------- XEM TRƯỚC THẺ ----------------
def render_template(tpl, fields, front=""):
    def sec(m):
        v = fields.get(m.group(2), "")
        return m.group(3) if (bool(v.strip()) == (m.group(1) == "#")) else ""
    prev = None
    while prev != tpl:
        prev = tpl; tpl = re.sub(r"\{\{([#^])([^}]+)\}\}(.*?)\{\{/\2\}\}", sec, tpl, flags=re.S)
    tpl = tpl.replace("{{FrontSide}}", front)
    def val(m):
        name = m.group(1).strip()
        if name.startswith("text:"): return html.unescape(re.sub(r"<[^>]+>", "", fields.get(name[5:].strip(), "")))
        return fields.get(name, "")
    return re.sub(r"\{\{([^#^/}][^}]*)\}\}", val, tpl)

def preview(card, lang, book="", seq=1):
    if card.get("ctype") == "reading":
        fr, bk, flds, css = reading_templates(); f = dict(zip(flds, reading_fields(card, lang, book, seq)))
        front = render_template(fr, f); back = render_template(bk, f, front)
        fix = lambda x: x.replace("src='ban_hoc_tap_logo.png'", "src='/logo.png'")
        return {"front": fix(front), "back": fix(back), "css": css}
    if card.get("ctype") in ("qa", "mcq", "dialogue"):
        dl = card.get("ctype") == "dialogue"
        fr, bk, flds, css = (dialogue_templates if dl else qa_templates)(); f = dict(zip(flds, (dialogue_fields if dl else qa_fields)(card, lang, book, seq)))
        front = render_template(fr, f); back = render_template(bk, f, front)
        fix = lambda x: x.replace("src='ban_hoc_tap_logo.png'", "src='/logo.png'")
        return {"front": fix(front), "back": fix(back), "css": css}
    audio = bool(_snd(card.get("audio")) or _snd(card.get("audio_ex")) or _snd(card.get("audio_ex2")))
    fr, bk, flds, css = templates(audio)
    f = dict(zip(flds, card_fields(card, lang, audio)))
    front = render_template(fr, f); back = render_template(bk, f, front)
    # Xem trước: dựng nút phát nhỏ gọn cùng markup với Anki (a.replay-button > svg) để CSS của thẻ áp dụng giống hệt trong Anki
    play = lambda m: ('<a class="replay-button soundLink" href="#" onclick="var a=this._au||(this._au=new Audio(\'/api/audio/' + m.group(1) + '\'));a.currentTime=0;a.play();return false;">'
                      '<span><svg class="playImage" viewBox="0 0 64 64" version="1.1"><circle cx="32" cy="32" r="29"/><path d="M56.502,32.301l-37.502,20.101l0.329,-40.804l37.173,20.703Z"/></svg></span></a>')
    fix = lambda x: re.sub(r"\[sound:([^\]]+)\]", play, x.replace('src="_brand_logo.png"', 'src="/logo.png"'))
    return {"front": fix(front), "back": fix(back), "css": css}

# ---------------- NGUỒN MỚI 1: FILE ĐÃ HIGHLIGHT (Word .docx · PDF tô bằng Microsoft Edge/Acrobat/…) ----------------
HL_OPEN, HL_CLOSE = "⟦", "⟧"          # ⟦ ⟧ bao quanh chỗ đã highlight trong văn bản lưu
_MK = re.compile("⟦([^⟦⟧]*)⟧")
def _unmark(t): return t.replace(HL_OPEN, "").replace(HL_CLOSE, "")
HL_MAXLEN = 150                                   # highlight dài hơn thế coi như cả câu/đoạn, không phải từ/cụm từ → bỏ qua

_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_MC_FALLBACK = "{http://schemas.openxmlformats.org/markup-compatibility/2006}Fallback"

def _iter_paras(el):
    """Mọi đoạn <w:p> theo thứ tự tài liệu (kể cả trong bảng, ô văn bản); bỏ nhánh Fallback để không bị trùng."""
    for c in el:
        if c.tag == _MC_FALLBACK: continue
        if c.tag == _W + "p": yield c
        yield from _iter_paras(c)

_SKIP_IN_P = {_W + t for t in ("pPr", "del", "moveFrom", "delText")}
def _para_runs(p):
    for e in p:
        if e.tag == _W + "r": yield e
        elif e.tag not in _SKIP_IN_P and e.tag != _MC_FALLBACK: yield from _para_runs(e)   # hyperlink, ins, sdt, smartTag…

def _run_hl(r):
    """Run này có được tô không? — <w:highlight> (bút dạ quang của Word) hoặc <w:shd> tô nền (khác trắng/auto)."""
    rp = r.find(_W + "rPr")
    if rp is None: return False
    h = rp.find(_W + "highlight")
    if h is not None and (h.get(_W + "val") or "yellow").lower() != "none": return True
    s = rp.find(_W + "shd")
    if s is not None and (s.get(_W + "val") or "clear").lower() != "nil" and (s.get(_W + "fill") or "auto").lower() not in ("auto", "ffffff", ""): return True
    return False

def _run_text(r):
    out = []
    for e in r:
        if e.tag == _W + "t": out.append(e.text or "")
        elif e.tag in (_W + "tab", _W + "br", _W + "cr"): out.append(" ")
        elif e.tag == _W + "noBreakHyphen": out.append("-")
    return "".join(out)

def _marked_para(p):
    segs = []
    for r in _para_runs(p):
        t = _run_text(r)
        if not t: continue
        hl = _run_hl(r)
        if segs and segs[-1][1] == hl: segs[-1][0] += t
        else: segs.append([t, hl])
    out = []
    for t, hl in segs:
        if hl and t.strip():          # khoảng trắng đầu/cuối nằm NGOÀI dấu ⟦ ⟧
            lead, trail = t[:len(t) - len(t.lstrip())], t[len(t.rstrip()):]
            out.append(lead + HL_OPEN + t.strip() + HL_CLOSE + trail)
        else: out.append(t)
    return re.sub(r"[ \t ]+", " ", "".join(out)).strip()

def _docx_hl_blocks(path):
    root = ET.fromstring(zipfile.ZipFile(path).read("word/document.xml")); body = root.find(_W + "body"); out = []
    for p in _iter_paras(body if body is not None else root):
        t = _marked_para(p)
        if not t: continue
        st = p.find(f"{_W}pPr/{_W}pStyle"); sty = st.get(_W + "val", "") if st is not None else ""
        head = re.fullmatch(r"(?i)(heading|title|titre|titolo)\s*[12]?|berschrift\s*[12]", sty.replace("Ü", "")) and len(_unmark(t)) < 150
        out.append((1 if head else 0, t))
    return out

def _pdf_hl_pages(path):
    """PDF → (danh sách trang: chữ có ⟦ ⟧ ở chỗ đã highlight, '' nếu trang không có highlight, chương theo bookmark).
    Highlight của Edge/Acrobat/Chrome… là annotation /Highlight với /QuadPoints; chữ nằm dưới vùng tô lấy bằng pypdfium2."""
    import pypdfium2 as pdfium
    r = PdfReader(str(path)); n = len(r.pages); rects = {}
    for i, pg in enumerate(r.pages):
        try: an = pg.get("/Annots")
        except Exception: an = None
        if not an: continue
        for a in an:
            try:
                a = a.get_object()
                if str(a.get("/Subtype")) != "/Highlight": continue
                qp = [float(x) for x in (a.get("/QuadPoints") or [])]
                for k in range(0, len(qp) - 7, 8):
                    xs, ys = qp[k:k + 8:2], qp[k + 1:k + 8:2]
                    rects.setdefault(i, []).append((min(xs), min(ys), max(xs), max(ys)))
                if not qp and a.get("/Rect"):
                    x0, y0, x1, y1 = [float(v) for v in a["/Rect"]]; rects.setdefault(i, []).append((min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1)))
            except Exception: continue
    pages = [""] * n
    if rects:
        doc = pdfium.PdfDocument(str(path))
        for i, rs in rects.items():
            tp = doc[i].get_textpage(); cnt = tp.count_chars()
            txt = tp.get_text_range(0, cnt)
            if len(txt) != cnt: txt = "".join(tp.get_text_range(k, 1) or " " for k in range(cnt))   # ký tự ngoài BMP làm lệch chỉ số → đọc từng ký tự
            junk = lambda ch: ch.isspace() or ch in "\x02\x00￾"
            flags = [False] * cnt
            for k in range(cnt):
                if junk(txt[k]): continue
                try: l, b, rr, t = tp.get_charbox(k)
                except Exception: continue
                cx, cy = (l + rr) / 2, (b + t) / 2
                if any(x0 - .5 <= cx <= x1 + .5 and y0 - .5 <= cy <= y1 + .5 for x0, y0, x1, y1 in rs): flags[k] = True
            out, k = [], 0
            while k < cnt:
                if not flags[k]: out.append(txt[k]); k += 1; continue
                end, j = k, k + 1
                while j < cnt:                       # nối các ký tự được tô, kể cả khoảng trắng/xuống dòng nằm giữa
                    if flags[j]: end, j = j, j + 1; continue
                    j2 = j
                    while j2 < cnt and junk(txt[j2]): j2 += 1
                    if j2 > j and j2 < cnt and flags[j2]: end, j = j2, j2 + 1; continue
                    break
                out.append(HL_OPEN + txt[k:end + 1] + HL_CLOSE); k = end + 1
            s = "".join(out)
            s = re.sub(r"\x02\s*", "", s)                       # dấu gạch nối mềm cuối dòng (mit-\\nigate → mitigate)
            s = re.sub(r"\s+", " ", s.replace("\x00", "")).strip()
            if HL_OPEN in s: pages[i] = s
    return pages, outline_chapters(r)

def hl_book(path, ext, lang="en"):
    """File đã highlight → dict lưu thành 'sách ảo' (các trang kèm dấu ⟦ ⟧)."""
    if ext == ".docx":
        pages, chs = _paginate(_docx_hl_blocks(path), lang)
        if not pages: raise ValueError("File Word không có chữ.")
    else:
        pages, chs = _pdf_hl_pages(path)
        if not any(pages):
            try: has_ann = any(str(getattr(a.get_object(), "get", lambda *_: "")("/Subtype")) == "/Highlight" for pg in PdfReader(str(path)).pages for a in (pg.get("/Annots") or []))
            except Exception: has_ann = False
            if has_ann: raise ValueError("PDF có highlight nhưng không đọc được chữ bên dưới (có thể là PDF scan, chưa có lớp chữ). Hãy dùng bản PDF có thể bôi đen chữ.")
            raise ValueError("Không thấy highlight nào trong PDF. Với Microsoft Edge: tô xong phải bấm biểu tượng Lưu (💾) trên thanh công cụ để ghi highlight vào file, rồi tải file đó lên.")
    stats = {"skipped": 0}; items = []; seen = set()
    for pg in pages:
        if HL_OPEN not in pg: continue
        for it in hl_items(pg, lang, stats):
            if it["hl"].lower() not in seen: seen.add(it["hl"].lower()); items.append(it)
    if not items:
        if ext == ".docx": raise ValueError("Không thấy chữ nào được highlight trong file Word. Hãy dùng công cụ ‘Text Highlight Color’ (bút dạ quang) của Word, rồi lưu file .docx.")
        raise ValueError("Có highlight nhưng không có từ/cụm từ hợp lệ (highlight quá dài hoặc không trùng chữ nào).")
    return {"pages": pages, "chapters": chs, "hl": True, "lang": lang, "hl_count": len(items), "hl_skipped": stats["skipped"],
            "hl_sample": [[x["hl"], x["sent"]] for x in items[:8]]}

def hl_items(text, lang="en", stats=None):
    """Văn bản có ⟦ ⟧ → [{'hl': chữ đã tô, 'sent': câu chứa nó}], bỏ trùng theo chữ đã tô (không phân biệt hoa/thường)."""
    out, seen = [], set()
    for blk in re.split(r"\n+", text):
        if HL_OPEN not in blk: continue
        for s in _sentences(blk, lang):
            for m in _MK.finditer(s):
                hl = re.sub(r"\s+", " ", m.group(1)).strip()
                if len(hl) < 1 or not any(ch.isalnum() for ch in hl): continue
                if len(hl) > HL_MAXLEN:
                    if stats is not None: stats["skipped"] = stats.get("skipped", 0) + 1
                    continue
                if hl.lower() in seen: continue
                seen.add(hl.lower()); out.append({"hl": hl, "sent": _unmark(s)})
    return out

def hl_passages(text, lang="en"):
    """Đoạn (~700 ký tự) CÓ chứa highlight, giữ vị trí tô chính xác: sents (sạch), hl=[{s: số câu, a, b, t}], hls = các chữ đã tô (duy nhất)."""
    cjk = lang in ("ja", "zh")
    sents = [s for blk in re.split(r"\n+", text) for s in _sentences(blk, lang)]
    out = []
    for g in _group(sents, len, 320 if cjk else 700):
        clean, hl = [], []
        for si, s in enumerate(g):
            res, pos = "", 0
            for m in _MK.finditer(s):
                res += _unmark(s[pos:m.start()]); inner = re.sub(r"\s+", " ", m.group(1)).strip()
                if inner and len(inner) <= HL_MAXLEN and any(ch.isalnum() for ch in inner):
                    hl.append({"s": si, "a": len(res), "b": len(res) + len(inner), "t": inner}); res += inner
                else: res += m.group(1)
                pos = m.end()
            clean.append(res + _unmark(s[pos:]))
        if hl:
            seen, uniq = set(), []
            for x in hl:
                if x["t"].lower() not in seen: seen.add(x["t"].lower()); uniq.append(x["t"])
            out.append({"sents": clean, "hl": hl, "hls": uniq, "tr": None, "lines": False})
    return out

def _hl_spans(sents, hl):
    """Vị trí tô (trong chuỗi '\\n'.join(sents)) theo đúng chỗ người dùng đã highlight; nếu câu bị sửa thì tìm lại theo chữ."""
    offs, o = [], 0
    for s in sents: offs.append(o); o += len(s) + 1
    whole = "\n".join(sents); spans = []
    for h in hl or []:
        t = str(h.get("t") or "")
        if not t: continue
        si, pos = int(h.get("s", 0)), None
        if 0 <= si < len(sents):
            if sents[si][h.get("a", 0):h.get("b", 0)] == t: pos = offs[si] + h["a"]
            elif (k := sents[si].find(t)) >= 0: pos = offs[si] + k
        if pos is None and (k := whole.find(t)) >= 0: pos = k
        if pos is not None: spans.append((pos, pos + len(t)))
    spans.sort(); merged = []
    for a, b in spans:
        if merged and a < merged[-1][1]: continue
        merged.append((a, b))
    return merged

def build_prompt_hl(lang, level, items, practice=False):
    name, scale, rd = LANGS[lang]
    lines = "\n".join(f"[{i}] HIGHLIGHT: «{it['hl']}»\n    SENTENCE: {it['sent']}" for i, it in enumerate(items, 1))
    return f"""You are a lexicographer building Anki cards from {name} words and phrases that a learner HIGHLIGHTED in a text.
Make exactly ONE card for each numbered highlight below, in the same order. Never skip, merge, split or add items; never replace a highlight by a different word.
Return JSON: {{"cards":[{{
 "i": the highlight's number,
 "kind": "word" for a single word, "phrase" for a multi-word unit (idiom, phrasal verb, collocation, fixed formula, grammar pattern),
 "term": dictionary/canonical form of the highlighted item (base form for a word; for a phrase keep the fixed expression, with "sb"/"sth" only if natural; for Japanese use kanji form if normal),
 "reading": {rd} (for a phrase, the reading of the whole phrase),
 "pos": part of speech in Vietnamese; for phrases the type, e.g. "thành ngữ", "cụm động từ", "kết hợp từ", "cấu trúc cố định",
 "level": the {scale} level of this item only (e.g. B2, C1 / N2 / HSK5),
 "vi": concise Vietnamese meaning AS USED IN THE GIVEN SENTENCE (choose the right sense),
 "en": short English definition (one clause),
 "ex1_vi": faithful natural Vietnamese translation of the given SENTENCE, "ex1_vi_hl": the exact substring of ex1_vi that expresses the meaning of the highlight (copied exactly; "" if none),
 "ex2": a second, different natural example sentence in {name} using the item, "ex2_vi": its Vietnamese translation,
 "ex2_hl": exact substring of ex2 that is the item (inflected form as written), "ex2_vi_hl": exact substring of ex2_vi that expresses its meaning,
 "synonyms": up to 4 near-synonyms/equivalent expressions in {name}, each {{"w":word_or_phrase,"vi":short Vietnamese gloss}},
 "antonyms": up to 3 antonyms in the same format ([] if none),
 "shade": ONE line in Vietnamese placing the item on a thesaurus intensity/register scale, e.g. "nhẹ → mạnh: dislike < loathe < detest < abhor — 'detest' mạnh hơn, trang trọng hơn"{_pr(lang, practice)}
}}]}}
Output valid JSON only, no markdown.

HIGHLIGHTS:
{lines}"""

def parse_hl_cards(raw, items, lang="en"):
    d = _loads(raw); lst = d.get("cards", []) if isinstance(d, dict) else d
    out, got = [], set()
    for pos, c in enumerate(lst):
        if not isinstance(c, dict): continue
        try: i = int(c.get("i"))
        except (TypeError, ValueError): i = pos + 1
        if not 1 <= i <= len(items) or i in got or not str(c.get("vi", "")).strip(): continue
        it = items[i - 1]; got.add(i)
        c["ex1"], c["ex1_hl"], c["hl_src"] = it["sent"], it["hl"], it["hl"]       # câu ví dụ 1 = đúng câu trong file, tô đúng chữ đã highlight
        if not str(c.get("term", "")).strip(): c["term"] = it["hl"]
        if c.get("kind") not in ("word", "phrase"): c["kind"] = "phrase" if re.search(r"\s", it["hl"]) else "word"
        out.append(c)
    return _attach_practice(out, lang)


# ---------------- NGUỒN MỚI 2: PHỤ ĐỀ .srt / .vtt · transcript có mốc thời gian (dán hoặc .txt) ----------------
def _decode_text(data):
    for enc in ("utf-8-sig", "utf-16"):
        try: return data.decode(enc)
        except UnicodeDecodeError: continue
    return data.decode("cp1252", "replace")

_TIMING = re.compile(r"(?:(\d+):)?(\d{1,2}):(\d{2})[.,](\d{1,3})\s*-->")
def parse_subtitles(text):
    """.srt / .vtt → [(giây, chữ)]; bỏ thẻ <c>, dòng lặp kiểu cuộn của phụ đề tự động; '- ' / '>>' đầu dòng = đổi người nói."""
    text = text.replace("\r\n", "\n").replace("\r", "\n").lstrip("﻿"); cues, prev = [], []
    for blk in re.split(r"\n\s*\n", text):
        lines = blk.split("\n")
        k = next((i for i, l in enumerate(lines) if _TIMING.search(l)), None)
        if k is None: continue
        m = _TIMING.search(lines[k]); st = int(m.group(1) or 0) * 3600 + int(m.group(2)) * 60 + int(m.group(3)) + int(m.group(4).ljust(3, "0")[:3]) / 1000
        body = [re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", "", l))).strip() for l in lines[k + 1:]]
        body = [l for l in body if l]
        new = [l for l in body if l not in prev]; prev = body or prev
        if not new: continue
        cues.append((st, " ".join((">> " + l[1:].strip() if re.match(r"^-\s", l) else l) for l in new)))
    return cues

_TS = re.compile(r"^\s*(?:(\d{1,2}):)?([0-5]?\d):([0-5]\d)(?:[.,]\d{1,3})?\s*(.*)$")
def parse_timestamped(text):
    """Transcript copy từ YouTube ('0:12' một dòng rồi chữ, hoặc '0:12 chữ') → [(giây, chữ)]; [] nếu không phải dạng có mốc thời gian."""
    lines = [l for l in text.replace("\r\n", "\n").replace("\r", "\n").split("\n") if l.strip()]
    hits = [i for i, l in enumerate(lines) if _TS.match(l)]
    if len(hits) < 3 or len(hits) < 0.3 * len(lines): return []
    cues, cur = [], None
    for l in lines:
        m = _TS.match(l)
        if m:
            if cur and cur[1].strip(): cues.append((cur[0], cur[1].strip()))
            cur = [int(m.group(1) or 0) * 3600 + int(m.group(2)) * 60 + int(m.group(3)), m.group(4).strip()]
        elif cur: cur[1] += " " + l.strip()
    if cur and cur[1].strip(): cues.append((cur[0], cur[1].strip()))
    return cues

def _fmt_time(t):
    t = int(t or 0); h, m, s = t // 3600, t % 3600 // 60, t % 60
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"

def cues_to_units(cues, lang="en"):
    """[(giây, chữ)] → (blocks cho _paginate, units [[giây, câu]]). Phụ đề tự động không có dấu câu thì ngắt câu theo nhịp phụ đề."""
    cjk = lang in ("ja", "zh"); sp = "" if cjk else " "
    seq = []                                             # (giây, chữ, bắt đầu lượt nói mới?)
    for st, tx in cues:
        tx = html.unescape(re.sub(r"<[^>]+>", "", str(tx))); tx = re.sub(r"\[[^\]]{1,30}\]|[♪♫]+", " ", tx)
        tx = re.sub(r"\s+", " ", tx).strip()
        if not tx: continue
        parts = re.split(r"\s*>>\s*", tx)
        for j, part in enumerate(parts):
            part = part.strip()
            if part: seq.append((st, part, j > 0 or tx.startswith(">>")))
            elif j > 0 and seq == []: pass
    if not seq: return [], []
    sample = sp.join(x[1] for x in seq); ends = len(re.findall(r"[.!?…。！？]", sample))
    unpunct = ends < (len(sample) / 150 if cjk else len(sample.split()) / 40)
    units = []                                           # (giây, câu, số lượt nói)
    turn = 0
    if unpunct:
        cur, cur_t, n = [], None, 0
        def flush():
            nonlocal cur, cur_t, n
            if cur:
                t = sp.join(cur).strip()
                if t:
                    if not cjk: t = t[0].upper() + t[1:]
                    if lang == "en": t = re.sub(r"\bi\b", "I", t)
                    if not re.search(r"[.!?…。！？]$", t): t += "。" if cjk else "."
                    units.append((cur_t, t, turn))
            cur, cur_t, n = [], None, 0
        for st, tx, nt in seq:
            if nt: flush(); turn += 1
            if cur_t is None: cur_t = st
            cur.append(tx); n += len(tx)
            if n >= (24 if cjk else 90): flush()
        flush()
    else:
        groups = []                                      # mỗi lượt nói: (các cue, text ghép)
        for st, tx, nt in seq:
            if nt or not groups: groups.append([])
            groups[-1].append((st, tx))
        for gi, g in enumerate(groups):
            text, offs = "", []
            for st, tx in g:
                offs.append((len(text), st)); text += (sp if text else "") + tx
            cursor = 0
            for sent in _sentences(text, lang, 3 if cjk else 5):
                pos = text.find(sent, cursor); pos = cursor if pos < 0 else pos; cursor = pos + len(sent)
                t = next((st for o, st in reversed(offs) if o <= pos), g[0][0])
                units.append((t, sent, gi))
    blocks, cur, last = [], [], None
    for t, s, tn in units:
        if last is not None and tn != last and cur: blocks.append((0, sp.join(cur))); cur = []
        cur.append(s); last = tn
    if cur: blocks.append((0, sp.join(cur)))
    return blocks, [[round(float(t), 1), s] for t, s, _ in units]

def save_cues(cues, lang="en", yt=None, title=""):
    blocks, units = cues_to_units(cues, lang)
    if not blocks: raise ValueError("Không đọc được chữ nào từ phụ đề/transcript.")
    title = (title or (yt or {}).get("title") or "").strip()[:120]
    if title: blocks = [(1, title)] + blocks
    pages, chs = _paginate(blocks, lang)
    bid = hashlib.sha1(("yt|" + lang + "|" + _json.dumps(units[:400], ensure_ascii=False) + str(len(units))).encode()).hexdigest()[:20]
    meta = dict(yt or {}); meta["duration"] = int(cues[-1][0]) if cues else 0; meta["units"] = len(units)
    (BOOKS / f"{bid}.json").write_text(_json.dumps({"pages": pages, "chapters": chs, "units": units, "yt": meta, "lang": lang}, ensure_ascii=False), encoding="utf8")
    return bid

def save_transcript(text, lang="en", ext="", yt=None, title=""):
    """Phụ đề .srt/.vtt → sách ảo có mốc thời gian."""
    cues = parse_subtitles(text) if ext in SUB_EXTS or "-->" in text[:4000] else parse_timestamped(text)
    if cues: return save_cues(cues, lang, yt, title)
    return save_text(re.sub(r"\n{3,}", "\n\n", text), lang, "", title=title)

def find_time(units, sentence):
    """Tìm giây bắt đầu của một câu trong danh sách units [[giây, câu]]."""
    nz = lambda x: re.sub(r"[\W_]+", " ", str(x or "").lower()).strip()
    q = nz(sentence)
    if not q or not units: return None
    nu = [(t, nz(s)) for t, s in units]
    for test in (lambda u: u == q, lambda u: q in u, lambda u: u and u in q, lambda u: q[:30] and q[:30] in u):
        hit = next((t for t, u in nu if test(u)), None)
        if hit is not None: return hit
    return None

# ---------------- THẺ CÂU HỘI THOẠI HAY CẦN HỌC ----------------
DLG_FIELDS = ["CardID", "Book", "ChapterTitle", "Time", "Link", "Prev", "Sentence", "Reading", "Translation", "Context",
              "Chunks", "Usage", "Alternatives", "Example", "Level", "Register", "Front", "Back"]
DLG_MODEL_ID = 1796434244603
DLG_MODEL_NAME = "Ban Học tập - Câu hội thoại"

def build_prompt_dialogue(lang, level, text, n):
    name, scale, rd = LANGS[lang]; cjk = lang in ("ja", "zh")
    read_rule = ("hiragana reading of the whole sentence" if lang == "ja" else "pinyin with tone marks for the whole sentence") if cjk else '"" (leave empty)'
    return f"""You are a conversation coach for a {name} learner (around level {level}, {scale} scale). The TEXT is a transcript of a video, conversation or dialogue in {name}.
Pick the {n} BEST lines to memorise and reuse in real conversation. A good line is:
 - natural SPOKEN {name} that people really say, reusable in many situations (reactions, opinions, requests, agreeing/disagreeing, softening, small talk, idioms, polite formulas, discourse markers);
 - complete and understandable on its own or together with the one line before it; {'at most about 40 characters' if cjk else 'roughly 4–25 words'};
 - worth the learner's time at level {level}: contains at least one reusable chunk (collocation, phrasal verb, idiom, fixed formula, useful grammar pattern).
Avoid: trivial greetings or one-word answers, names/places/numbers that only make sense in this video, filler, unfinished fragments, offensive or very rude language. Spread the lines across the whole text; no near-duplicates.
Copy "text" and "prev" EXACTLY from the TEXT (character for character). If the TEXT is given as pairs "SRC:" ({name} original) and "VI:" (a Vietnamese translation), copy the SRC side and you may reuse the VI side for the translation.
Return JSON: {{"lines":[{{
 "text": the exact line,
 "prev": the exact line just before it that it answers or reacts to, or "" if it stands alone or the speaker continues,
 "prev_vi": Vietnamese translation of "prev" ("" if prev is empty),
 "vi": natural Vietnamese translation of "text" (how a Vietnamese speaker would really say it),
 "context": ONE short Vietnamese sentence: the situation and when you would say this,
 "reading": {read_rule},
 "level": {scale} level of the line,
 "register": "thân mật" or "trung tính" or "trang trọng",
 "chunks": [{{"w": exact substring of "text" worth learning (a reusable chunk, not a single trivial word), "vi": its Vietnamese meaning}}] (1–3),
 "usage": Vietnamese note, 1–2 sentences: nuance, tone, grammar point or a common mistake to avoid,
 "alts": [{{"w": another natural way to say the same thing in {name}, "vi": short Vietnamese gloss}}] (max 2),
 "ex": a NEW short example exchange in {name} that reuses the key chunk (you may write it as "A: … B: …"), "ex_vi": its Vietnamese translation
}}]}}
Output valid JSON only, no markdown.

TEXT:
{text}"""

def parse_dialogue(raw, units=None, yt=None, page=0):
    s = re.sub(r"^```(?:json)?|```$", "", raw.strip(), flags=re.M).strip()
    d = json.loads(s); lst = d.get("lines", d.get("cards", [])) if isinstance(d, dict) else d
    t = lambda x: str(x or "").strip()
    pairs = lambda v: [{"w": t(x.get("w")), "vi": t(x.get("vi"))} for x in (v or []) if isinstance(x, dict) and t(x.get("w"))]
    out, seen = [], set()
    for x in lst:
        if not isinstance(x, dict) or not t(x.get("text")) or not t(x.get("vi")): continue
        key = re.sub(r"\W+", " ", t(x["text"]).lower()).strip()
        if key in seen: continue
        seen.add(key)
        c = {"ctype": "dialogue", "text": t(x["text"]), "prev": t(x.get("prev")), "prev_vi": t(x.get("prev_vi")), "vi": t(x["vi"]),
             "context": t(x.get("context")), "reading": t(x.get("reading")), "level": t(x.get("level")), "register": t(x.get("register")),
             "chunks": pairs(x.get("chunks"))[:4], "usage": t(x.get("usage")), "alts": pairs(x.get("alts"))[:3], "ex": t(x.get("ex")), "ex_vi": t(x.get("ex_vi")), "page": page}
        tm = find_time(units, c["text"]) if units else None
        if tm is not None:
            c["t"] = int(tm)
            if yt and re.fullmatch(r"[\w-]{11}", str((yt or {}).get("vid", ""))): c["vid"] = yt["vid"]
        out.append(c)
    return out

def dialogue_fields(c, lang, book="", seq=1):
    """18 trường theo mẫu 'Ban Học tập - Câu hội thoại'; Front/Back dựng sẵn (như thẻ đọc). Chunk cần học được tô nổi trong câu."""
    latin = lang in ("en", "fr", "de", "it")
    text = str(c.get("text", "")).strip(); prev = str(c.get("prev", "")).strip()
    chunks = [x for x in (c.get("chunks") or []) if isinstance(x, dict) and str(x.get("w", "")).strip()]
    alts = [x for x in (c.get("alts") or []) if isinstance(x, dict) and str(x.get("w", "")).strip()]
    sent_html = _wrap(text, _spans(text, [([x["w"]], None, False) for x in chunks]))
    page = int(c.get("page") or 1); cid = f"D{page:03d}-{seq:03d}"; chap = _E(c.get("chapter"))
    t = c.get("t"); tm = _fmt_time(t) if t is not None else ""
    vid = str(c.get("vid") or ""); url = (f"https://youtu.be/{vid}?t={int(t)}" if t is not None else f"https://youtu.be/{vid}") if re.fullmatch(r"[\w-]{11}", vid) else ""
    title = " · ".join(x for x in (_E(book), tm) if x)
    head = f"<div class='pr-header'><span class='pr-id'>{cid}</span><span class='pr-title'>{title}</span>" + (f"<span class='pr-chapter'>{chap}</span>" if chap else "") + "</div>"
    tgt = LANG_EN[lang]; cls = f"pr-card %s pr-lang-{lang}' lang='{lang}"
    prev_html = f"<div class='dl-prev'>{_E(prev)}</div>" if prev else ""
    rd = _E(c.get("reading")); reg = _E(c.get("register")); lv = _E(c.get("level"))
    pills = (f"<span class='pr-reading-pill'>{rd}</span>" if rd else "") + (f"<span class='pr-level'>{lv}</span>" if lv else "") + (f"<span class='pr-level dl-reg'>{reg}</span>" if reg else "")
    front = (f"<div class='{cls % 'pr-front'}'>\n{head}\n<div class='pr-language'>HỘI THOẠI · {tgt} <span>→</span> Vietnamese</div>\n"
             f"{prev_html}<div class='pr-source'><p class='pr-source-line'>{sent_html}</p></div>\n"
             f"<div class='pr-prompt'>💡 Đọc câu này, hình dung tình huống và tự đoán nghĩa trước khi lật thẻ.</div>{_BRAND}</div>")
    prev_vi = f"<p class='pr-translation-line dl-prev-vi'>{_E(c.get('prev_vi'))}</p>" if prev and c.get("prev_vi") else ""
    secs = [("💬 CÂU HỘI THOẠI", f"{prev_html}<div class='pr-source'><p class='pr-source-line'>{sent_html}</p></div>" + (f"<div class='dl-meta'>{pills}</div>" if pills else "")),
            ("✨ DỊCH NGHĨA", f"<div class='pr-translation'>{prev_vi}<p class='pr-translation-line'>{_E(c.get('vi'))}</p></div>")]
    if c.get("context") or c.get("usage"):
        secs.append(("🎯 TÌNH HUỐNG &amp; SẮC THÁI", (f"<div class='pr-grammar-desc'>{_E(c.get('context'))}</div>" if c.get("context") else "") + (f"<div class='dl-note'>{_E(c.get('usage'))}</div>" if c.get("usage") else "")))
    chunks_html = "<div class='pr-vocab-list'>" + "".join(f"<div class='pr-vocab-item'><span class='pr-word'>{_E(x['w'])}</span><div class='pr-meaning'>{_E(x.get('vi'))}</div></div>" for x in chunks) + "</div>" if chunks else ""
    if chunks_html: secs.append(("📘 CỤM CẦN NHỚ", chunks_html))
    alts_html = f"<div class='pr-thes'>{_chips(alts)}</div>" if alts else ""
    if alts_html: secs.append(("🔁 CÁCH NÓI KHÁC", alts_html))
    ex_html = (f"<div class='pr-example'>{_E(c.get('ex'))}" + (f"<div class='pr-ex-vi'>{_E(c.get('ex_vi'))}</div>" if c.get("ex_vi") else "") + "</div>") if c.get("ex") else ""
    if ex_html: secs.append(("🧩 VÍ DỤ MỚI", ex_html))
    link_html = f"<div class='dl-link'><a href='{html.escape(url)}'>▶ Nghe lại câu này trong video{' (' + tm + ')' if tm else ''}</a></div>" if url else ""
    back = (f"<div class='{cls % 'pr-back'}'>\n{head}\n" + "\n".join(f"<section class='pr-section'><div class='pr-section-title'>{a}</div>{b}</section>" for a, b in secs)
            + (f"\n{link_html}" if link_html else "") + f"\n{_BRAND}</div>")
    return [cid, _E(book), chap, tm, url, _E(prev), sent_html, rd, _E(c.get("vi")), _E(c.get("context")), chunks_html, _E(c.get("usage")), alts_html, ex_html, lv, reg, front, back]

def dialogue_templates():
    return "{{Front}}", "{{Back}}", DLG_FIELDS, (ASSETS / "reading.css").read_text(encoding="utf8")
