# Nối YouTube Shorts — anh làm MỘT lần (~15 phút, không tốn tiền)

Sau bước này, Reel nào trong hàng đợi có khối `youtube` sẽ tự lên YouTube Shorts lúc 9h,
cùng cổng với Instagram: 7h xem trước trên Telegram, trả lời HUY là huỷ cả hai.
Khoá chỉ nằm trong GitHub Secrets, không bao giờ dán vào chat.

1. Có kênh YouTube cho ALG (youtube.com → ảnh đại diện → Tạo kênh). Đã có thì bỏ qua.
2. Mở https://console.cloud.google.com/auth/overview/personal → tạo dự án mới ở **Personal mode**
   (chỉ tài khoản tạo ra nó, long.algvn, được đăng nhập; không cần Publish, khoá KHÔNG hết hạn sau 7 ngày).
   Không dùng loại External: 16/12 nút «Publish app» bị khoá (Google đòi trang chủ + trang chính sách riêng tư),
   còn để «Testing» thì khoá hết hạn sau 7 ngày.
3. Clients → **Create client** → loại **Desktop app** → Create → **Download JSON**.
4. Thư viện API (APIs & Services → Library) của ĐÚNG dự án này → **YouTube Data API v3** → **Enable**.
5. Chỉ dùng tệp JSON của dự án mới (16/12: tệp JSON của dự án cũ gây lỗi 403 «API chưa bật»).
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

Ghi chú kiểm: các bước 2–5 làm thật ngày 16/12 (trợ lý Chrome trên tài khoản anh), ytcheck «YouTube OK: channel ALG» — ĐÃ KIỂM.
Số liệu API (100 video/ngày, mặc định public, dự án chưa kiểm định không bị khoá riêng tư) lấy từ tài liệu khám phá chính chủ
https://www.googleapis.com/discovery/v1/apis/youtube/v3/rest bản 20261215 — ĐÃ KIỂM 16/12/2026.

## Kênh thứ 2: kênh AI tiếng Việt (khoá `ai_vi`)
1. Trên long.algvn tạo thêm kênh (YouTube → Cài đặt → Thêm hoặc quản lý kênh → Tạo kênh). Không dùng chữ «Claude»/logo Anthropic trong tên.
2. Chạy lại `py yt_login.py "<ĐÚNG tệp JSON đã dùng cho kênh ALG>" --channel ai_vi` (tệp khác thì khoá không chạy), ở màn hình Google chọn ĐÚNG kênh mới.
   Chỉ lưu 1 khoá `YT_REFRESH_TOKEN_AI_VI` (client dùng chung).
3. Chạy `ytcheck`: log in ra cả 2 kênh. Rồi đổi `approved` của mục hàng đợi kênh này thành true.
Mục hàng đợi chỉ cho kênh này: `"instagram": false` + `"youtube": {..., "channel": "ai_vi"}`.

## Mất tệp JSON / đổi mật khẩu client
Google Cloud → dự án Personal mode → Clients → client Desktop → **Add secret** → tải JSON mới (cùng client id).
Chạy `yt_login.py <JSON mới> --channel ai_vi`: lưu khoá kênh AI + mật khẩu client mới cho cả 2 kênh. Chạy `ytcheck` đạt cả 2 kênh
rồi mới **Disable** mật khẩu cũ.
