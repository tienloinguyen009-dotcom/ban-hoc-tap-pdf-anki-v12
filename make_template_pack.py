"""Tạo thư mục anki-template/ (Fields, Front, Back, CSS, JavaScript) để dán thẳng vào Anki: Tools → Manage Note Types → Cards…
Chạy: python make_template_pack.py   (cần chạy lại mỗi khi sửa assets/front.html, back.html, base.css, front.js, back.js)"""
import pathlib, core
OUT = pathlib.Path(__file__).parent / "anki-template"
for audio, tag in ((False, "13-truong"), (True, "15-truong-co-am-thanh")):
    fr, bk, flds, css = core.templates(audio)
    d = OUT / tag; d.mkdir(parents=True, exist_ok=True)
    (d / "Fields.txt").write_text("\n".join(flds) + "\n", encoding="utf8")
    (d / "Front-Template.html").write_text(fr, encoding="utf8")
    (d / "Back-Template.html").write_text(bk, encoding="utf8")
    (d / "Styling.css").write_text(css, encoding="utf8")
a = core.ASSETS
(OUT / "Script-front.js").write_text((a / "front.js").read_text(encoding="utf8"), encoding="utf8")
(OUT / "Script-back.js").write_text((a / "back.js").read_text(encoding="utf8"), encoding="utf8")
(OUT / "CAI-DAT.md").write_text("""# Cài mẫu thẻ nâng cấp (v7) vào bộ thẻ hiện có

## Điểm mới: trường **Luyện tập** (luôn là trường CUỐI CÙNG)
Tab 3 "Tự kiểm tra" có **Luyện dịch Việt → Anh** (chấm điểm offline, 5–6 câu theo 3 mức) và **Kiểm tra Thesaurus & Sắc thái** (bảng đối chiếu + 2 câu quiz).
Dữ liệu nằm trong một trường JSON tên đúng là `Luyện tập`. **Tab 3 mặc định ẨN**: chỉ hiện khi trường `Luyện tập` có dữ liệu (web app ghi dữ liệu này ở chế độ **Thẻ từ vựng đặc biệt**; AI sinh cùng lúc khi phân tích). Trường trống (chế độ **Thẻ từ vựng tối giản**) → thẻ chỉ có Tab 1 và Tab 2.
**Đừng sửa tay nội dung trường `Luyện tập`** (là JSON do app sinh).

## Cách 1 — Nhập file .apkg mới từ web app (khuyên dùng)
Note type giữ nguyên ID + tên, chỉ thêm trường `Luyện tập` ở cuối, nên Anki cập nhật mẫu thẻ và thẻ cũ (cùng GUID) được cập nhật tại chỗ.
Nếu Anki tạo thêm một note type trùng tên (có hậu tố), dùng Cách 2 cho note type cũ.

## Cách 2 — Dán thủ công vào note type có sẵn
1. Anki → **Tools → Manage Note Types** → chọn **Future Learning Theme 10 Fields + Audio** (hoặc bản không âm thanh) → **Fields** → **Add** → đặt tên đúng `Luyện tập` → **Save**.
   (Trường mới nằm cuối danh sách; không đổi thứ tự các trường cũ.)
2. Quay lại → **Cards…**. Tab **Front Template**: xoá hết, dán `Front-Template.html`.
3. Tab **Back Template**: xoá hết, dán `Back-Template.html`.
4. Nút **Styling**: xoá hết, dán `Styling.css`.
5. **Save**. Thẻ cũ chưa có dữ liệu `Luyện tập` vẫn dùng được; để có phần luyện dịch cho thẻ cũ hãy tạo lại thẻ bằng web app (phân tích lại bằng chế độ Thẻ từ vựng đặc biệt rồi xuất .apkg nhập đè).

Tên thư mục giữ nguyên để tương thích: `13-truong/` = 13 trường gốc + `Luyện tập` (không âm thanh); `15-truong-co-am-thanh/` = 13 trường gốc + 3 trường âm thanh (`Âm thanh`, `Âm thanh ví dụ`, `Âm thanh ví dụ 2`) + `Luyện tập`; nếu note type âm thanh cũ của bạn chưa có `Âm thanh ví dụ 2` thì thêm trường này (cùng `Luyện tập`) ở Bước 1.
Xem `Fields.txt` trong mỗi thư mục để biết thứ tự trường chính xác.

JavaScript đã được nhúng sẵn (thẻ <script>) ở cuối Front/Back Template; `Script-front.js` và `Script-back.js` là bản tách riêng để đọc/sửa.
Phím tắt: mặt trước Alt+G (mở/đóng luyện chủ động), Alt+H (gợi ý chữ), Alt+N (gợi ý nghĩa); mặt sau Alt+1/2/3 (chuyển tab), Alt+0 (xem tất cả).
Trong ô gõ bản dịch (Tab 3): Enter = kiểm tra, Shift+Enter = xuống dòng; các phím gõ không kích hoạt phím tắt của Anki.
""", encoding="utf8")
print("ok")
