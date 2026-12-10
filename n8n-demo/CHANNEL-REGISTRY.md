# Danh sách kênh dùng chung

## Nguồn duy nhất

- n8n Data Table **YouTube Channel Registry**, ID `RHj2YG2oJu2iIb18`.
- Khóa nối duy nhất: `channel_key`; mỗi hàng là một kênh.
- Dữ liệu đã chuyển đủ 10 kênh, giữ row ID và thông tin tài khoản đã có.
- Sửa tên, chủ đề, đường dẫn, nguồn tham khảo và nhận diện trực tiếp trong Data Table.
- `channel_slot` có dạng “kênh N”. `channel_name`, `folder_path`, `profile_path` phải đầy đủ.
- `active` là trường cũ được giữ lại; điều khiển sản xuất bằng `production_enabled`.

JSON/CSV danh sách cũ chỉ còn giá trị lịch sử, không được worker, giao diện hoặc workflow dùng làm nguồn dự phòng.
Hồ sơ, media, manifest và lịch sử nguồn của từng tập vẫn được lưu ở thư mục dự án; chúng không phải bản sao danh sách kênh.

## Giao diện và workflow

- Quản lý/chọn kênh: http://127.0.0.1:9281/channels/manage.
- Workflow sản xuất: **YouTube — Sản xuất video kể chuyện**, `EWFBQyzx4OKMoLPu`.
- Workflow phụ trợ: **YouTube — Quản lý dữ liệu kênh (nội bộ)**, `jGsOZgXg4HJaVNZl`.
- Khởi động bằng `Start-VideoWorkflow.ps1`; cả hai workflow phải được publish trong n8n.
- Node “Đọc kênh từ Data Table” tra trực tiếp bằng `channel_key`; node HTTP đọc JSON cũ đã bỏ.
- Worker và giao diện gọi API nội bộ do native Data Table nodes cung cấp, không ghi trực tiếp SQLite và không cần API key riêng.
- Trang quản lý chỉ sửa cấu hình kênh. Chạy sản xuất bằng Execute trong workflow n8n.

## API

Worker localhost `http://127.0.0.1:9281` giữ các route:
- GET `/channels`: danh sách từ Data Table, version và storage.
- GET `/channels/{channel_key}`: một kênh.
- POST `/channels/resolve`: kiểm tra lựa chọn; không mở run.
- POST `/channels/{channel_key}/update`: lưu các trường tài khoản và cờ workflow vào Data Table.
- Điểm chạy sản xuất cũ đã bỏ; chỉ dùng form từ Execute trong n8n.

API nội bộ n8n:
- GET `http://127.0.0.1:5678/webhook/youtube-channel-registry`.
- POST `http://127.0.0.1:5678/webhook/youtube-channel-registry-update`.
Hai webhook chỉ nhận loopback; chúng không chạy sản xuất video.

POST `youtube-channel-registry-brand-update` phục vụ sửa nhận diện đã QC của kênh hiện có. Body gồm `row_id`, `channel_key`, `expected_updated_at`, `values`; chỉ nhận đủ các trường tên, chủ đề, khán giả, giọng kể, mô tả, tagline, hai màu, concept logo/banner, pilot và hai trạng thái QC. Tuyến này giữ khóa/slot, nguồn, đường dẫn, tài khoản và cờ vận hành; chặn tên trùng và cập nhật bằng điều kiện `id + updatedAt`. Có bốn tuyến API độc lập, mỗi tuyến một trigger không được đưa vào nhóm; bốn nhóm xử lý đã gom tối đa có thể.

Cập nhật từ giao diện dùng version của danh sách và điều kiện `id + updatedAt` của hàng để từ chối ghi đè thay đổi mới.
Nếu n8n/Data Table không khả dụng, API báo lỗi; không tự chuyển sang đọc JSON.
Cờ upload/monitor không xác minh OAuth. Không lưu token, mật khẩu hay API key vào bảng.
`handle`/`url` là nguồn tham khảo; `youtube_handle`/`youtube_channel_id` là kênh xuất bản của bạn.

## Thêm kênh mới

Workflow **YouTube — Tạo kênh và nhận diện** thêm hàng sau khi hồ sơ và logo/banner/watermark đạt QC.
Không tạo Registry JSON/CSV mới. Các trường theo dõi bổ sung:
`source_channel_id`, `source_selection_mode`, `setup_run_id`, `brand_status`.
`auto_unique` chặn nguồn cũ và nguồn trùng trong đợt; `user_template` cho phép dùng chung kênh mẫu.
POST `youtube-channel-registry-create` chỉ nhận loopback, kiểm tra loại dữ liệu, khóa/slot/tên,
nguồn và đường dẫn trước native Data Table insert; không ghi đè hàng cũ.
Worker đối chiếu `setup_run_id + channel_key` khi mất phản hồi để tránh thêm hàng hai lần.
Kênh mới ghi `connection_status=profile_ready_not_created_on_youtube`, chưa có YouTube ID/OAuth.
