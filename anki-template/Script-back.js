/* BAN HỌC TẬP — mặt sau: khởi động tabs, tô nổi từ mục tiêu, chip thesaurus, tự kiểm tra.
   (Phần logic nằm trong front.js vì FrontSide luôn được nạp trước; nếu vì lý do nào đó chưa nạp,
   thẻ vẫn hiển thị đầy đủ nội dung — không có tabs.) */
(function () {
  "use strict";
  try { if (window.__bht && window.__bht.initBack) window.__bht.initBack(); } catch (e) {}
})();
