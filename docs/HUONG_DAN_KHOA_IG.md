# Hướng dẫn anh: dán khoá 1 lần (≈10 phút), sau đó máy tự đăng

Nguồn (mở 16/12/2026): developers.facebook.com/docs/instagram-platform: "Create a Meta app for the Instagram API"
(bước 1–7), "Content Publishing", "Refresh Access Token". Khoá KHÔNG dán vào chat, chỉ dán vào GitHub Secrets.
Nơi dán (kho alg-ig-media): https://github.com/longalgvn-sketch/alg-ig-media/settings/secrets/actions → New repository secret.

1. Mở https://developers.facebook.com/apps → **Create App** → use case **Other** → loại **Business** → tên `ALG IG Auto` → Create.
2. Trong app: thẻ **Instagram** → **Set up** → **API setup with Instagram login** → mục **Generate access tokens**
   → **Add account** → đăng nhập @algsourcing (tài khoản phải để công khai) → **Generate token** → Copy
   → dán vào secret tên `IG_ACCESS_TOKEN`.
3. Khoá bot Telegram: trong Telegram mở @BotFather → `/mybots` → ALG IG Preview → **API Token** → Copy
   → dán vào secret tên `TELEGRAM_BOT_TOKEN`. Rồi nhắn bot @alg_ig_preview_bot 1 tin bất kỳ (vd «hi»).
4. Khoá phụ để máy tự gia hạn: https://github.com/settings/personal-access-tokens/new → Repository access:
   **Only select repositories** → `alg-ig-media` → Permissions → Repository → **Secrets: Read and write** → hạn 1 năm
   → Generate → Copy → dán vào secret tên `GH_SECRETS_PAT`.
5. Nhắn em «đã dán khoá». Em chạy thử: Telegram gửi video xem trước → 9h sáng hôm sau tự đăng.

Sau đó: 7h Telegram xem trước (trả lời `HUY` để huỷ), 9h tự đăng, thứ Hai hằng tuần tự gia hạn khoá 60 ngày;
gia hạn lỗi → Telegram báo anh. Thêm video mới = thêm 1 tệp `reels/queue/<id>.json` (máy làm).
