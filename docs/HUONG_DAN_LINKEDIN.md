# LinkedIn: đăng Reel lên hồ sơ cá nhân của anh (anh 16/12/2026)

Máy làm gì: Reel nào trong `reels/queue/*.json` có khối `"linkedin": {"visibility": "PUBLIC"}` sẽ được
xem trước 7h trên Telegram cùng Instagram, rồi 9h tự đăng lên hồ sơ LinkedIn của anh (trả lời HUY = huỷ cả).
Code: `tools/li_post.py` (gọi từ `tools/ig_reel.py`), test: `tests/test_li_post.py`.

## Anh chỉ làm (một lần, rồi ~55 ngày một lần)
1. Đăng nhập LinkedIn trong trình duyệt Claude (em không gõ mật khẩu).
2. Lần đầu: em tạo app trên linkedin.com/developers, anh tự tích «I have read and agree to these terms».
   Em thêm 2 sản phẩm: **Share on LinkedIn** và **Sign In with LinkedIn using OpenID Connect**.
3. Tạo khoá: Developer Portal → Docs and tools → OAuth Token Tools → Create token → chọn app,
   tích `openid`, `profile`, `w_member_social` → anh bấm **Allow** → **Copy token**.
4. Dán khoá vào GitHub: repo alg-ig-media → Settings → Secrets and variables → Actions:
   - `LI_ACCESS_TOKEN` = khoá vừa copy (bắt buộc)
   - `LI_CLIENT_ID`, `LI_CLIENT_SECRET` = ở tab Auth của app (để máy đọc hạn khoá và nhắc anh trước 7 ngày)
5. Em chạy `ig-reel` mode `licheck` (không đăng gì): Telegram báo tên hồ sơ + số ngày còn lại.

## Vì sao phải làm lại mỗi ~55 ngày
Tài liệu LinkedIn (learn.microsoft.com, đọc 16/12/2026): khoá truy cập sống 60 ngày; refresh token tự động chỉ dành cho
đối tác Marketing Developer Platform đã duyệt → app tự phục vụ của mình không gia hạn tự động được.
Máy gọi `introspectToken` mỗi sáng 7h và nhắn Telegram khi còn ≤ 7 ngày.

## Giới hạn
- Hồ sơ cá nhân, không phải Trang công ty (Trang công ty cần pháp nhân + email công ty + LinkedIn duyệt).
- 150 lượt gọi API/ngày/thành viên (mỗi bài ~4 lượt).
- Chưa đăng thử thật lần nào: lần đầu em xem kết quả và báo anh (CHƯA KIỂM: tải video bằng PUT như ví dụ curl chính chủ,
  nếu LinkedIn trả 405 thì thử POST như chữ trong trang).
