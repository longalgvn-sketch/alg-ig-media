# Nối Buffer (miễn phí) để máy tự đăng Reels — anh làm 1 lần, ~10 phút

Vì sao: tài khoản Meta developer không tạo được (18/12). Buffer nối IG/FB bằng đăng nhập thường; máy (GitHub Actions) đưa video cho Buffer, Buffer đăng.
Luồng giữ nguyên: 7h Telegram gửi xem trước → anh trả lời HUY để huỷ → im lặng thì 9h máy gửi sang Buffer, Buffer đăng ngay.
Trạng thái: tên nút trong Buffer là CHƯA KIỂM (trang Buffer bị chặn trên máy chủ, đọc qua đoạn trích). Không thấy đúng nút thì chụp màn hình gửi em.

## Anh làm (chỉ anh: đăng ký, chấp nhận điều khoản, dán khoá)
1. Vào buffer.com → đăng ký gói Free (không nhập thẻ). Gói Free: 3 kênh, 10 bài chờ mỗi kênh.
2. Nối kênh: Instagram @algsourcing (chọn cách đăng nhập bằng Instagram, tài khoản Business), Page Facebook giường sắt, Page dịch vụ AI.
3. Settings → API → tạo khoá (API key). Copy.
4. GitHub → kho alg-ig-media → Settings → Secrets and variables → Actions → New repository secret → tên `BUFFER_API_KEY`, dán khoá → Add secret. Không dán khoá vào chat.
5. Nhắn em «đã dán khoá Buffer».

## Em làm sau đó
- Chạy ig-reel mode `buffercheck` (không đăng gì): kiểm khoá đúng + cấu trúc API khớp code; sai thì em sửa trước.
- Lấy mã kênh, thêm khối `"buffer": {"channel_id": "...", "service": "instagram"|"facebook"}` vào bài trong hàng đợi (bài IG kèm `"instagram": false` để không đăng 2 lần).
- Bài đầu tiên: em xem lại trên IG/Page sau 9h, báo anh.

✅ Đúng khi: Telegram báo «Buffer đã nối (khoá đúng).» sau khi em chạy buffercheck.
