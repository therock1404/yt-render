# Sản xuất video trên Windows 64-bit

Từ thư mục gốc repo, chạy một lệnh trong CMD hoặc PowerShell.

```powershell
.\produce.cmd
```

Nhập số kênh và URL thư mục Google Drive. Để trống URL nếu muốn giữ ZIP tại máy. Lần đầu dùng Drive, chương trình cài rclone nếu thiếu và mở trình duyệt để kết nối tài khoản Google với tên `gdrive`. Tài khoản cần quyền ghi vào thư mục đích.

Mỗi kênh nhận 100 video từ [Chuyện đêm khuya](https://www.youtube.com/@Chuyendemkhuya-g6h). Ví dụ nhập 2 sẽ xếp 200 video khác nhau cho kênh 1 và 2. Nếu không đủ nguồn chưa dùng, chương trình báo số lượng và dừng trước khi xếp hàng. Hai hằng số `SOURCE` và `PER_CHANNEL` nằm trong `n8n-demo/skill-worker/produce_cli.py`.

Lệnh khởi động các worker Python cục bộ và điều phối tối đa 5 tác vụ. Giữ cửa sổ lệnh mở. Nếu bị ngắt, dùng `.\produce.cmd --resume <mã-đợt>` với mã đã in trên màn hình. Mỗi tập có một ZIP trong `List_channel/kênh N/projects/VideoNN`. Khi chọn Drive, worker chỉ xóa ZIP local sau khi kiểm tra bản trên Drive. Nếu tải lên lỗi, giữ ZIP để xử lý tiếp.

## Chuẩn bị trên máy mới

- Sao chép kho nền đã duyệt gồm clip, `stock_catalog.json` và bằng chứng license vào `List_channel/kênh 1/assets/reusable_backgrounds/stock`. Tất cả kênh dùng chung kho này.
- Cài và xác thực ít nhất một CLI AI theo `n8n-demo/skill-worker/ai_providers.example.json`. Cấu hình riêng trong `ai_providers.json`.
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

