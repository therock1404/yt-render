# Cài trên PC mới

Repo chỉ chứa mã nguồn, workflow và cấu trúc Data Table. Phần nặng được cài lại bằng `setup.ps1`.

## Cần có trước
- Windows 64-bit, Git, Node.js 24 (`winget install OpenJS.NodeJS.LTS`)
- GPU NVIDIA nếu chạy Whisper bằng `cuda`
- Gemini/Claude CLI và trình duyệt: tự cài, đăng nhập

## Cài và chạy
```powershell
git clone <url-repo> Youtube
```
```powershell
cd Youtube
```
```powershell
powershell -ExecutionPolicy Bypass -File .\setup.ps1
```
```powershell
.\n8n-demo\Start-VideoWorkflow.ps1
```
Mở http://localhost:5678 và tạo tài khoản chủ n8n.

`setup.ps1` tải: gói npm của n8n, Python 3.11.9 (nuget.org), gói pip (PyPI), FFmpeg (gyan.dev), giọng piper và model Whisper (Hugging Face). Tổng vài GB.

## Cập nhật repo từ máy đang dùng
Nếu đã sửa workflow trong n8n, chạy trước khi commit:
```powershell
powershell -ExecutionPolicy Bypass -File .\setup\export_workflows.ps1
```
Thêm thư mục mới ở gốc thì phải thêm dòng `!` trong `.gitignore`, mặc định mọi thứ đều bị bỏ qua.

## Không có trong repo
Nội dung kênh, dữ liệu Data Table, credentials, tài khoản, state/log. Kênh tạo lại bằng workflow "Tạo kênh và nhận diện".
`config.json` của AutoTruyenTool không được đưa lên; tool cần cấu hình lại.
