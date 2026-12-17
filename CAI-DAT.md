# Sản xuất video trên Windows 64-bit

Từ thư mục gốc repo, chạy một lệnh trong CMD hoặc PowerShell.

```powershell
.\produce.cmd
```

Nhập số kênh và URL thư mục Google Drive. Để trống URL nếu muốn giữ ZIP tại máy. Lần đầu dùng Drive, chương trình cài rclone nếu thiếu và mở trình duyệt để kết nối tài khoản Google với tên `gdrive`. Tài khoản cần quyền ghi vào thư mục đích.

Mỗi kênh chọn 20 video có lượt xem cao nhất từ [Chuyện đêm khuya](https://www.youtube.com/@Chuyendemkhuya-g6h), bỏ qua video thiếu số lượt xem và ID đã render hoặc đang xếp hàng của chính kênh đó. Nếu một kênh thiếu nguồn, chương trình báo số lượng và dừng trước khi xếp hàng. Hai hằng số `SOURCE` và `PER_CHANNEL` nằm trong `n8n-demo/skill-worker/produce_cli.py`.

Đặt các thư viện trên cùng ổ NTFS. Worker tải một lần cho các tác vụ cùng ID, tạo hard link cho cả kênh đang chờ và gỡ đường dẫn của từng kênh sau QC. Khi mọi đường dẫn đã được gỡ, kênh mới ở đợt sau có thể cần tải lại nguồn.

Video thành phẩm trong ZIP là MP4 1080p, ví dụ `Kenh1_Video01.mp4`. ZIP có thêm MP3 192 kbps, phụ đề SRT, `*_title.txt`, `*_description.txt` kèm hashtag, `*_tags.txt`, `*_thumbnail.jpg` 3840 × 2160 và hai file gốc `*_source_info.txt`, `*_source_thumbnail.jpg`. Khi cùng dùng một nguồn trong đợt, các kênh có thể dùng lại kết quả phân tích, âm thanh và phụ đề đã xử lý.

Codex CLI cần có công cụ tạo ảnh tích hợp để chỉnh biểu cảm từ ảnh gốc. Worker đặt nhân vật bên phải và chữ bên trái. Nếu thiếu công cụ hoặc không xác minh được ảnh mới, tác vụ báo lỗi trước khi đóng gói.

Lệnh khởi động các worker Python cục bộ và điều phối tối đa 5 tác vụ. Giữ cửa sổ lệnh mở. Nếu bị ngắt, dùng `.\produce.cmd --resume <mã-đợt>` với mã đã in trên màn hình. Mỗi tập có một ZIP trong `List_channel/kênh N/projects/VideoNN`. Khi chọn Drive, worker chỉ xóa ZIP local sau khi kiểm tra bản trên Drive. Nếu tải lên lỗi, giữ ZIP để xử lý tiếp.

## Kết nối Drive trên máy mới

Để mở `setup/drive-client.json.enc`, setup đọc `drive-client.key` cạnh `produce.cmd` trước. Nếu file thiếu, trống hoặc bắt đầu bằng `#`, setup tìm `%LOCALAPPDATA%\yt-render\drive-client.key` rồi mới yêu cầu nhập khóa. Khóa là một dòng Base64 gồm 44 ký tự. Khi đã có JSON cục bộ, setup dùng thẳng JSON đó.

Ai có cả khóa và bản mã đều đọc được JSON OAuth. Với tài khoản riêng, đặt `drive-client.json` ở gốc repo trên máy và giữ file này ngoài Git. Không đưa token đăng nhập Google vào repo.

Chạy `.\produce.cmd` và nhập URL Drive. Setup cài thư viện Python `cryptography` nếu cần, giải mã vào `%LOCALAPPDATA%\yt-render\drive-client.json` rồi mở trình duyệt để bạn đăng nhập Google. Mỗi máy cần cấp quyền riêng. Nếu chỉ muốn lưu ZIP tại máy, để trống URL.

## Google Drive báo 403 rate_limit_exceeded khi đăng nhập

Nếu ứng dụng chung của rclone bị giới hạn đăng nhập mới, dùng OAuth riêng cho máy này.

1. Tạo hoặc chọn một dự án trong [Google Cloud Console](https://console.cloud.google.com/) và bật [Google Drive API](https://console.cloud.google.com/apis/library/drive.googleapis.com).
2. Trong Google Auth Platform, cấu hình Branding và Audience. Với Gmail cá nhân chọn External. Khi ở trạng thái Testing, thêm email Drive của bạn vào Test users. Trong Data Access, thêm phạm vi `https://www.googleapis.com/auth/drive`. Quyền này bao gồm cả đọc và ghi trên Drive.
3. Vào [Clients](https://console.cloud.google.com/auth/clients), chọn Create client → Desktop app. Lưu JSON dưới tên `drive-client.json` cạnh `produce.cmd` ở gốc repo. Nếu đã có file của bạn, bỏ qua bước tạo mới.
4. Từ thư mục repo, chạy riêng lệnh bên dưới rồi đăng nhập Google. Lệnh này không sản xuất video.

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\setup\drive.ps1
```

Setup và worker ưu tiên `drive-client.json` ở gốc repo, tiếp đến `%LOCALAPPDATA%\yt-render\drive-client.json`. Khi cả hai đều thiếu, setup mở khóa bản mã. Token đăng nhập nằm ngoài repo trong `%LOCALAPPDATA%\yt-render`. Giữ kín file cấu hình và token.

## Chuẩn bị trên máy mới

- Sao chép kho nền đã duyệt gồm clip, `stock_catalog.json` và bằng chứng license vào `List_channel/kênh 1/assets/reusable_backgrounds/stock`. Tất cả kênh dùng chung kho này.
- Cài và đăng nhập Codex CLI. Luồng này dùng cố định Codex cho phân tích và bộ xuất bản, kể cả khi thứ tự mặc định trong `ai_providers.json` chọn dịch vụ khác.
- Nếu chuyển máy, mang theo lịch sử nguồn, archive, trạng thái và thư mục kênh để tránh dùng lại tập cũ.
- Khi thiếu môi trường, lệnh tự gọi `setup.ps1` để cài Python, thư viện Studio, yt-dlp, FFmpeg và model Whisper. Chạy riêng `powershell -ExecutionPolicy Bypass -File .\setup.ps1` nếu chỉ muốn cài.

## Tùy chọn n8n

Nếu cần các workflow n8n khác, cài Node.js 24 rồi chạy `powershell -ExecutionPolicy Bypass -File .\setup.ps1 -WithN8n`. Tùy chọn này cài thêm n8n và Piper. Khởi động bằng `.\n8n-demo\Start-VideoWorkflow.ps1` và mở http://localhost:5678.

## Cập nhật repo từ máy đang dùng
Nếu đã sửa workflow trong n8n, chạy trước khi commit:
```powershell
powershell -ExecutionPolicy Bypass -File .\setup\export_workflows.ps1
```
Thêm thư mục mới ở gốc thì phải thêm dòng `!` trong `.gitignore`, mặc định mọi thứ đều bị bỏ qua.

## Không có trong repo
Nội dung kênh, dữ liệu Data Table, credentials, tài khoản, state/log. Kênh tạo lại bằng workflow "Tạo kênh và nhận diện".
`config.json` của AutoTruyenTool không được đưa lên; tool cần cấu hình lại.

