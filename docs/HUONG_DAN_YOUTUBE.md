# Nối YouTube Shorts — anh làm MỘT lần (~15 phút, không tốn tiền)

Sau bước này, Reel nào trong hàng đợi có khối `youtube` sẽ tự lên YouTube Shorts lúc 9h,
cùng cổng với Instagram: 7h xem trước trên Telegram, trả lời HUY là huỷ cả hai.
Khoá chỉ nằm trong GitHub Secrets, không bao giờ dán vào chat.

1. Có kênh YouTube cho ALG (youtube.com → ảnh đại diện → Tạo kênh). Đã có thì bỏ qua.
2. Mở console.cloud.google.com → tạo dự án mới, tên `alg-shorts`.
3. Thư viện API (APIs & Services → Library) → tìm **YouTube Data API v3** → **Enable**.
4. (16/12 đã làm) Nên chọn **Personal mode** khi tạo dự án mới: chỉ tài khoản chủ dùng, không cần Publish, khoá không hết hạn 7 ngày.
   Cách cũ: màn hình đồng ý OAuth (Google Auth Platform / OAuth consent screen): loại **External**, tên ứng dụng `alg-shorts`,
   email của anh. Mục Audience bấm **Publish app → In production**
   (để «Testing» thì khoá tự hết hạn sau 7 ngày).
5. Clients → **Create client** → loại **Desktop app** → Create → **Download JSON**.
6. Trên máy có Python, tải `tools/yt_login.py` của kho này rồi chạy:
   `py yt_login.py "<đường dẫn tệp JSON vừa tải>"`
   Trình duyệt mở → chọn tài khoản/kênh của ALG → nếu báo «chưa xác minh» bấm Nâng cao → Tiếp tục → Cho phép.
   - Máy có `gh` đã đăng nhập: script tự lưu 3 khoá, xong.
   - Không có: script ghi tệp `yt_secrets_PASTE_THEN_DELETE.txt`; dán 3 cặp tên/giá trị
     (YT_CLIENT_ID, YT_CLIENT_SECRET, YT_REFRESH_TOKEN) vào
     https://github.com/longalgvn-sketch/alg-ig-media/settings/secrets/actions/new rồi xoá tệp.
7. Client mới cần vài phút mới dùng được (16/12: lỗi `invalid_client` lúc đầu, 3 phút sau chạy được).
8. Kiểm: Actions → **ig-reel** → Run workflow → mode `ytcheck`. Telegram báo «YouTube đã nối: kênh …» là đúng.

Sau lần đăng đầu, máy đọc lại chế độ hiển thị thật của video và báo trên Telegram;
nếu YouTube để «private» thay vì «public», máy ghi CẢNH BÁO để anh đổi tay trong YouTube Studio.

Ghi chú kiểm: tên nút trên Google Cloud viết theo trí nhớ (trang developers.google.com bị chặn trong mạng cloud) — CHƯA KIỂM.
Số liệu API (100 video/ngày, mặc định public, dự án chưa kiểm định không bị khoá riêng tư) lấy từ tài liệu khám phá chính chủ
https://www.googleapis.com/discovery/v1/apis/youtube/v3/rest bản 20261215 — ĐÃ KIỂM 16/12/2026.
