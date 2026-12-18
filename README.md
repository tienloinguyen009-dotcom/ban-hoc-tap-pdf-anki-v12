# Ban Học Tập · PDF → Anki

Web app đổi sách/tài liệu (một ngôn ngữ hoặc **song ngữ ngoại ngữ–Việt**) **PDF (kể cả PDF scan), ẢNH, EPUB, MOBI, AZW3, DOC, DOCX** (English, Français, Deutsch, Italiano, 日本語, 中文) thành bộ thẻ Anki theo mẫu **Future Learning Theme 10 Fields** của Ban Học Tập (logo `_brand_logo.png` + khẩu hiệu Kn 6,17), thêm 3 trường **Thesaurus**: Đồng nghĩa, Trái nghĩa, Sắc độ.

## Chạy thử trên máy
```
pip install -r requirements.txt
uvicorn app:app --reload
```
Mở http://localhost:8000

## Đưa lên GitHub + Render
1. Tạo repo mới trên GitHub, đẩy toàn bộ thư mục này lên (`git init && git add . && git commit -m "init" && git remote add origin <url> && git push -u origin main`).
2. Vào render.com → **New → Blueprint** → chọn repo (Render đọc `render.yaml`, build bằng `Dockerfile`) → Apply. Dùng Docker để máy chủ có `antiword`, cần cho file `.doc`.
3. Mở URL `*.onrender.com`, tải file, nhập API key Gemini/OpenAI, phân tích và xuất `.apkg`.

Lưu ý: gói free của Render ngủ sau ~15 phút và đĩa tạm bị xóa khi khởi động lại (app tự nhờ bạn tải lại PDF khi cần). API key chỉ nằm trong trình duyệt, không lưu trên máy chủ.

## Cấu trúc thẻ
Trường: Từ vựng · IPA (hoặc furigana/pinyin) · Từ loại · Nghĩa tiếng Việt · Nghĩa tiếng Anh · Ví dụ 1/2 + nghĩa · Classify (CEFR/JLPT/HSK) · Đồng nghĩa · Trái nghĩa · Sắc độ. Giao diện thẻ ở `assets/` (`front.html`, `back.html`, `base.css`).

## Định dạng đầu vào
- **PDF**: chương theo bookmark; cần PDF có lớp chữ (PDF scan chưa hỗ trợ OCR).
- **EPUB / MOBI / AZW3**: chương theo mục lục; sách có DRM thì không đọc được.
- **DOCX**: chương theo kiểu Heading 1/2. **DOC**: đọc bằng antiword, không có chương tự động (tự thêm trong bảng).
- Với định dạng không có trang (EPUB, MOBI, AZW3, DOC, DOCX), app cắt thành "đoạn" ≈ 2.500 ký tự để chọn khoảng và theo dõi tiến độ.
- **PDF scan và ảnh** (png, jpg, webp, tif, bmp, gif; chọn nhiều ảnh một lần, sắp theo tên file): OCR bằng Tesseract trên máy chủ khi phân tích, cache kết quả để không OCR lại. Cần Docker (đã cài Tesseract cho 6 ngôn ngữ). Nên để 1–2 trang/lượt vì OCR chậm.

## Tính năng thêm
- Loại từ trùng trên cả cuốn; danh sách "từ đã biết" (dán hoặc tải .txt/.csv, nhớ trong trình duyệt).
- Xem trước/lật thẻ bằng đúng mẫu Anki, sửa nội dung từng thẻ trước khi xuất.
- Lưu tiến độ ra file `.json` và mở lại (không chứa API key) để đổi máy/trình duyệt; tiến độ cũng tự lưu trong trình duyệt.

## Âm thanh phát âm (tùy chọn, mặc định tắt)
Ở bước 4, mở mục "🔊 Âm thanh phát âm" và chọn nguồn giọng đọc: **Google TTS** (miễn phí, không cần key) hoặc **OpenAI TTS** (cần OpenAI key, tính phí). Bấm "Tạo âm thanh" để tạo cho từ/cụm từ (có thể đọc thêm câu ví dụ 1). Khi xuất, nếu có thẻ nào có âm thanh thì file `.apkg` dùng note type riêng "Future Learning Theme 10 Fields + Audio" (thêm 2 trường *Âm thanh*, *Âm thanh ví dụ*); không dùng âm thanh thì vẫn xuất mẫu gốc. File mp3 lưu tạm trên máy chủ — nếu Render khởi động lại, bấm "↻ Tạo lại tất cả" trước khi xuất.

## Nguồn tài liệu: một ngôn ngữ hoặc song ngữ (áp dụng cho CẢ HAI loại thẻ)
Ở bước 1 chọn **② Nguồn tài liệu**:
- **Sách / tài liệu một ngôn ngữ** — English, Français, Deutsch, Italiano, 日本語, 中文. AI tự dịch sang tiếng Việt.
- **Song ngữ (ngoại ngữ ↔ Việt)** — file `.doc/.docx` có **bảng 2 cột: cột 1 = ngoại ngữ (Anh / Pháp / Đức / Ý / Nhật / Trung), cột 2 = tiếng Việt** (dòng tiêu đề cột tự bỏ qua; nếu cột bị ngược app tự đổi chỗ), hoặc đoạn ngoại ngữ xen kẽ đoạn Việt. Chọn ngôn ngữ cột 1 ở ô "Ngôn ngữ cột 1"; app hiện các cặp đã tách để bạn kiểm tra. Đổi ngôn ngữ cột 1 thì chọn lại file để tách lại.
Ở song ngữ, "Nghĩa tiếng Việt" lấy theo đúng chỗ bản dịch của bạn dùng và câu dịch là bản dịch của bạn. Nếu AI thấy bản dịch sai nghĩa, thẻ có 💡 gợi ý (nghĩa khác / câu dịch đúng hơn / ghi chú) với nút "Dùng gợi ý"; bạn cũng sửa tay bằng ✏️. Gợi ý chỉ hiện khi duyệt, không xuất vào thẻ Anki. File `.doc` có bảng đọc tốt nhất khi máy chủ có LibreOffice; với Docker mặc định (antiword) nên lưu thành `.docx`.

## Làm nổi bật trong câu ví dụ
Trong thẻ, từ/cụm từ đang học được tô nổi trong Ví dụ 1 và 2 (màu vàng), và phần nghĩa tương ứng cũng được tô trong câu dịch tiếng Việt (màu xanh nhạt). AI chỉ ra đúng đoạn chữ trong từng câu (kể cả dạng chia như *bit the bullet*); nếu thiếu, app tự dò theo dạng biến thể của từ. Có thể chỉnh trong ✏️ (các ô "Làm nổi bật…"). Kiểu tô nằm ở cuối `assets/base.css` (lớp `.hl`).

## Hai chế độ tạo thẻ
Ở bước 1 chọn **① Chế độ tạo thẻ**:
1. **Chế độ 1 · Thẻ từ vựng** — mỗi từ/cụm từ khó một thẻ (mẫu "Future Learning Theme 10 Fields").
2. **Chế độ 2 · Thẻ đọc đoạn văn** — mỗi thẻ là một đoạn (~700 ký tự, cắt theo câu), theo mẫu **"Ban Học tập - Bài đọc đa ngôn ngữ"** (cùng tên, ID và 14 trường: CardID, TargetLanguage, SupportLanguage, Book, ChapterTitle, SourceText, ReadingAid, FocusWords, Vocabulary, Grammar, Translation, ExtraNotes, Front, Back; giao diện tối `assets/reading.css`).
   - **Mặt trước**: đoạn gốc (từ/cụm từ đang học được **tô nổi vàng**) + chip "Từ vựng trọng tâm".
   - **Mặt sau**: 📖 đoạn văn gốc (tô nổi) · 📘 nghĩa từ vựng (phiên âm, loại từ, cấp độ, nghĩa, ví dụ, đồng/trái nghĩa, sắc độ) · ⚡ ngữ pháp & cụm từ (idiom, cụm động từ…) · ✨ dịch toàn đoạn (nghĩa của từ được **tô nổi xanh nhạt**) · ghi chú thêm (sửa ở ✏️).
   - Có thể nhập lại vào bộ thẻ cũ: cùng note type nên thẻ mới nằm chung với thẻ đã nhập từ file mẫu.
   Một file `.apkg` có thể chứa cả hai loại (thẻ đọc vào deck "… · Đọc hiểu" nếu có cả thẻ từ vựng). Thẻ đọc chưa hỗ trợ âm thanh.

## Dán văn bản trực tiếp
Ở bước 1 mở mục **"📋 Hoặc dán văn bản trực tiếp"**, dán nội dung (không giới hạn số từ ở mức thực dụng, tối đa ~40 triệu ký tự) rồi bấm "Dùng văn bản này". App dùng đúng chế độ tạo thẻ và ngôn ngữ đang chọn; văn bản dài tự được cắt thành các "đoạn" ≈2.500 ký tự. Chế độ song ngữ: dán xen kẽ đoạn gốc – đoạn Việt, hoặc mỗi dòng "gốc ⇥ Việt". Cũng nhận file `.txt` / `.md`.

## File Word song ngữ: mỗi ô = một bài viết
Trong bảng 2 cột, nếu một ô có nhiều đoạn thì ô đó là **một bài**: các dòng đầu NGẮN, không kết thúc bằng dấu câu (tối đa 3 dòng) được nhận là **tên bài/chương** (thành chương và deck con); phần còn lại được ghép đoạn gốc ↔ đoạn dịch (bằng số đoạn thì ghép 1-1, lệch thì ghép theo vị trí tương đối). Đoạn quá dài tự được tách nhỏ theo câu (hoặc theo tỉ lệ độ dài) để mỗi thẻ/đoạn gửi AI không quá dài. Ô chỉ có 1 dòng vẫn là một cặp câu như trước.

## Chế độ 3 & 4: thẻ hỏi – đáp
- **Hỏi – đáp tự luận** (note type "Ban Học tập - Hỏi đáp tự luận"): mặt trước là câu hỏi; mặt sau là câu trả lời mẫu, ý chính cần có và trích dẫn nguồn.
- **Trắc nghiệm** (note type "Ban Học tập - Trắc nghiệm"): mặt trước là câu hỏi + 4 phương án A–D (vị trí đáp án đúng được xáo ngẫu nhiên); mặt sau tô xanh đáp án đúng, kèm giải thích và trích dẫn.
- Câu hỏi viết bằng tiếng Việt hoặc cùng ngôn ngữ với sách (tùy chọn), dùng được với mọi nguồn (file, ảnh/scan, văn bản dán, song ngữ). Có xem trước, sửa, xóa; câu trùng tự bỏ. Mỗi loại vào deck riêng nếu một file `.apkg` chứa nhiều loại thẻ.

## Nguồn mới: file đã highlight (Word / PDF)
Ở bước 1 chọn **② Nguồn tài liệu → File đã highlight**, tải lên file `.docx` hoặc `.pdf` mà bạn đã tô sẵn từ/cụm từ cần học. Mỗi chỗ tô là **một mục**; app không tự chọn từ khác.
- **Word**: tô bằng *Text Highlight Color* (bút dạ quang) hoặc tô nền chữ (Shading). Run bị Word tách nhỏ vẫn được nối lại; chữ trong bảng cũng được đọc.
- **PDF**: mở bằng **Microsoft Edge**, bôi đen chữ → *Highlight*, rồi **bấm biểu tượng Lưu 💾** để highlight được ghi vào file (nếu chỉ tô mà không lưu thì file không có highlight). Acrobat, Chrome… cũng dùng được vì đều ghi annotation *Highlight*. App lấy chữ nằm dưới vùng tô bằng pypdfium2; cụm tô qua nhiều dòng được nối lại. PDF scan (chỉ là ảnh) chưa hỗ trợ.
- Mọi màu tô đều tính. Chỗ tô dài hơn 150 ký tự (cả câu/đoạn) bị bỏ qua và app báo số lượng.
- **Chế độ 1 · Thẻ từ vựng**: mỗi chỗ tô một thẻ; **Ví dụ 1 là đúng câu trong file**, từ/cụm từ được tô nổi vàng; AI điền phiên âm, loại từ, nghĩa theo đúng ngữ cảnh câu, ví dụ 2, thesaurus.
- **Chế độ 2 · Thẻ đọc đoạn văn**: chỉ những đoạn có chỗ tô mới thành thẻ; **đúng những chỗ bạn đã tô được tô nổi** trong đoạn gốc (theo vị trí, không phải lần xuất hiện đầu tiên của từ), nghĩa tương ứng được tô xanh trong bản dịch.
- Trang không có highlight không gọi AI nên tiết kiệm. Chương lấy theo Heading (Word) hoặc bookmark (PDF).

## Phụ đề và transcript có mốc thời gian
Không có chế độ lấy phụ đề từ link YouTube. Nhưng bạn vẫn có thể tải file phụ đề **`.srt` / `.vtt`** như một file thường, hoặc **dán transcript** có mốc thời gian (kiểu `0:12` rồi chữ, copy từ “Hiện bản chép lời” của YouTube). App ngắt câu, giữ mốc thời gian, rồi dùng được cho mọi chế độ thẻ. Phụ đề tự động không có dấu câu được tự ngắt câu theo nhịp phụ đề (kém chính xác hơn).

## Chế độ 5 · Thẻ câu hội thoại hay
Note type **“Ban Học tập - Câu hội thoại”** (18 trường). AI chọn những câu nói tự nhiên, dễ dùng lại (phản hồi, nêu ý kiến, nhờ vả, thành ngữ…), tránh câu quá ngắn/vô nghĩa khi tách khỏi ngữ cảnh. Dùng được với **mọi nguồn** (file, ảnh/scan, văn bản dán, phụ đề…).
- **Mặt trước**: (câu đứng trước nếu là câu đáp) + câu hội thoại, cụm cần nhớ được tô nổi vàng.
- **Mặt sau**: câu + cấp độ + sắc thái (thân mật/trung tính/trang trọng) · dịch (cả câu đứng trước) · tình huống & ghi chú cách dùng · cụm cần nhớ · cách nói khác · ví dụ mới · mốc thời gian trong video (nếu nguồn là phụ đề/transcript có mốc).
- Số câu AI chọn mỗi lượt đặt ở ô “Số câu hội thoại chọn mỗi lượt gửi AI”; nên để 1–2 trang/lượt. Có xem trước, sửa (✏️), xóa; câu trùng tự bỏ. Mỗi loại thẻ vào deck riêng khi một file `.apkg` chứa nhiều loại.

## Mẫu thẻ từ vựng nâng cấp (tương tác, giữ nguyên bản sắc Ban Học Tập)
- **Mặt trước:** nút tùy chọn "✍️ Luyện chủ động" (mặc định thu gọn): gợi ý chữ (chữ đầu → đầu/cuối → nửa từ), gợi ý nghĩa, ẩn/hiện từ, ô gõ thử + chấm chính tả (so từng chữ, báo "gần đúng" nếu chỉ sai dấu/chữ hoa). Phím tắt Alt+G / Alt+H / Alt+N.
- **Mặt sau:** tabs *Nghĩa & Ví dụ* · *Thesaurus & Sắc thái* · *Tự kiểm tra / Ghi chú* + nút "Xem tất cả"; JavaScript tự tô nổi từ mục tiêu trong EX 01/EX 02 (nhận cả dạng chia) và nghĩa trong câu dịch; chip thesaurus bấm được (giải nghĩa ngắn + so sánh sắc thái nhẹ/mạnh theo thang `Sắc độ`). Phím tắt Alt+1/2/3, Alt+0.
- Không có JavaScript (hoặc JS bị tắt) thì thẻ tự hiện đầy đủ như thiết kế cũ. Âm thanh: giữ nguyên nút mặc định của Anki.
- File: `assets/front.html`, `back.html`, `base.css`, `front.js`, `back.js` (web app tự nhúng JS khi xuất `.apkg`). Muốn dán vào bộ thẻ có sẵn: thư mục `anki-template/` (xem `CAI-DAT.md`); chạy `python make_template_pack.py` để tạo lại sau khi sửa.

## v7 · Tên file chuẩn `(BHT) 📚`, luyện dịch Việt→Anh, Thesaurus Check
- **Tên bộ thẻ & file `.apkg`**: luôn là `(BHT) 📚 <tên bài viết/tài liệu> - <tên chế độ tạo thẻ>.apkg` (Thẻ từ vựng · Thẻ đọc đoạn văn · Hỏi đáp tự luận · Trắc nghiệm · Câu hội thoại hay; xuất lẫn nhiều chế độ thì nối bằng " + "). Không lặp tiền tố/hậu tố nếu bạn đã gõ sẵn. Giữ emoji, ngoặc đơn, dấu cách, chữ Việt có dấu; chỉ bỏ ký tự cấm `\ / : * ? " < > |`. Header `Content-Disposition` có cả `filename=` (ASCII dự phòng) và `filename*=UTF-8''…`. Dán văn bản mà bỏ trống tiêu đề → máy chủ lấy **dòng đầu tiên có nghĩa** (bỏ #, mốc thời gian, WEBVTT, dòng tiêu đề cột…) làm tiêu đề.
- **Trường mới `Luyện tập`** (JSON, luôn là trường cuối; thẻ cũ để trống vẫn chạy bình thường): ngân hàng 5–6 câu Việt→Anh (Cơ bản 2 · Thực tế 2 · Học thuật 1–2, mỗi câu có đáp án mẫu, biến thể chấp nhận được, ghi chú), bảng Thesaurus (sắc thái / văn phong / collocation) và 2 câu Mini Nuance Quiz.
- **Tab 3 "Tự kiểm tra"**: gõ bản dịch → "Kiểm tra bản dịch" chấm offline trong Anki (30% từ mục tiêu đúng dạng · 45% bao phủ ý · 25% cấu trúc/cụm từ) và trả 4 phần: điểm %, phần đúng (tô xanh), phần thiếu/sai (chính tả, dạng từ, giới từ, từ vựng lệch), câu mẫu + gợi ý sửa. Chọn cấp độ hoặc "Câu tiếp theo →" để luyện tiếp; câu trùng EX 01/EX 02 tự bị loại. Bảng đối chiếu cũng hiện ở Tab 2.
- **Tiết kiệm API**: phần Luyện dịch + Thesaurus chỉ được sinh ở chế độ **Thẻ từ vựng đặc biệt**; chế độ **Tối giản** không tốn thêm token. Với Gemini 2.5 Flash/Flash-Lite, app tắt "thinking" (token suy nghĩ bị tính phí như output). Model mặc định ở giao diện là `gemini-3.5-flash-lite` (mặc định thinking mức "minimal" nên không cần tắt thêm). Lỗi mạng/timeout chỉ thử lại tối đa 2 lần. Mỗi lượt phân tích gửi kèm tối đa 400 từ đã có thẻ / đã biết để AI bỏ qua ngay (bộ lọc trùng phía sau vẫn giữ làm lưới an toàn).
- **Giới hạn AI mỗi lượt (khi bật luyện tập)**: vì mỗi thẻ nay dài hơn (~1.000 token), số mục tối đa mỗi lượt là 12 (biến `BHT_MAX_ITEMS`) và 8 chỗ tô/lượt cho file highlight (`BHT_HL_BATCH`). Model có output lớn (Gemini 2.5…) có thể tăng trong Render → Environment. JSON bị cắt cụt vẫn được cứu các thẻ đã hoàn chỉnh.
- Cập nhật Note Type: xem `anki-template/CAI-DAT.md`.


- **Giao diện Liquid Glass "Aurora" (cùng bảng màu add-on BAN HỌC TẬP · Study Hub)** cho cả 6 chế độ thẻ: nền xanh tím có quầng màu, kính tím trong suốt, viền sáng, vàng `#F3D56B`, nút vàng gradient, vạch vàng bên trái ô ví dụ. **Luôn ở chế độ tối** dù Anki đang để Sáng hay Tối và dù có cài add-on hay không (thẻ tự vẽ nền riêng). Không dùng `backdrop-filter` (nặng GPU, add-on cũng tắt mặc định). Toàn bộ nằm ở cuối `assets/base.css` và `assets/reading.css` (khối "v9 · LIQUID GLASS") — xoá khối này để quay lại giao diện cũ.
- **Hai chế độ thẻ từ vựng.** *Chế độ 1 · Tối giản*: nghĩa, ví dụ, Thesaurus (2 tab), prompt gọn, không tốn thêm token. *Chế độ 2 · Đặc biệt*: như tối giản, thêm tab **Tự kiểm tra & Ghi chú** (luyện dịch Việt→Anh có chấm điểm, Thesaurus Check, quiz sắc thái) — luôn bật mặc định, AI sinh **cùng lần gọi** khi phân tích (không có bước gọi AI lần 2), nên mỗi lượt gom ít thẻ hơn (`BHT_MAX_ITEMS`, mặc định 12; `BHT_HL_BATCH`, mặc định 8) và tốn thêm token. Tên file/deck có hậu tố "Thẻ từ vựng tối giản" hoặc "Thẻ từ vựng đặc biệt". Các chế độ còn lại đánh số 3–6.

- **Trang web xuất thẻ** (`static/index.html`) dùng cùng giao diện Liquid Glass "Aurora" như thẻ và add-on Study Hub: nền xanh tím có quầng màu, bảng kính tím, nút viên thuốc, nút chính vàng gradient; luôn tối.
