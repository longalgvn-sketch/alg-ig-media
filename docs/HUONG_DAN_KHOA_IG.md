# Hướng dẫn anh: dán khoá 1 lần (≈10 phút), sau đó máy tự đăng

Nguồn (mở 16/12/2026): developers.facebook.com/docs/instagram-platform: "Create a Meta app for the Instagram API"
(bước 1–7), "Content Publishing", "Refresh Access Token". Khoá KHÔNG dán vào chat, chỉ dán vào GitHub Secrets.
Nơi dán (kho alg-ig-media): https://github.com/longalgvn-sketch/alg-ig-media/settings/secrets/actions → New repository secret.

0. Trước khi bắt đầu: @algsourcing phải là tài khoản **Business hoặc Creator** (Instagram → Cài đặt → Loại tài khoản)
   và để **công khai**. Đăng nhập Meta trước: mở https://developers.facebook.com và đăng nhập bằng Facebook của anh
   (lần đầu Meta hỏi đăng ký nhà phát triển → làm theo).
1. https://developers.facebook.com/apps → **Create App** → use case **Other** → loại **Business** → tên `ALG IG Auto` → Create.
2. Trong app: thẻ **Instagram** → **Set up** → **API setup with Instagram login** → mục **Generate access tokens**
   → **Add account** → đăng nhập @algsourcing → **Generate token** → Copy → dán vào secret `IG_ACCESS_TOKEN`.
3. Telegram: @BotFather → `/mybots` → ALG IG Preview → **API Token** → Copy → dán vào secret `TELEGRAM_BOT_TOKEN`.
4. Mã ghép đôi (để bot chỉ nghe HUY từ đúng anh): tự nghĩ 1 mã khó đoán ≥ 10 ký tự, có chữ + số (KHÔNG dùng kiểu `alg-1234`, vì tên bot công khai) → dán vào secret
   `TELEGRAM_PAIR_CODE` → nhắn đúng mã đó cho bot @alg_ig_preview_bot (sau 7h sáng, trước lần xem trước kế tiếp).
5. Khoá phụ để máy tự lưu: https://github.com/settings/personal-access-tokens/new → Repository access:
   **Only select repositories** → `alg-ig-media` → Permissions → Repository → **Secrets: Read and write** → hạn 1 năm
   → Generate → Copy → dán vào secret `GH_SECRETS_PAT`.
6. Nhắn em «đã dán khoá».

Sau đó: 7h bot gửi video xem trước (lần đầu tự ghép đôi bằng mã), trả lời `HUY` để huỷ; 9h tự đăng nếu không có HUY.
Máy KHÔNG đăng nếu: chưa gửi xem trước hôm đó, chưa ghép đôi, không đọc được Telegram, hoặc còn < 60 phút để anh huỷ.
Thứ Hai hằng tuần tự gia hạn khoá Instagram 60 ngày; lỗi → Telegram báo anh.
