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

