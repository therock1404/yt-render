# Thư viện video nguồn

## Vị trí và lịch sử

- Video nguồn hoàn chỉnh nằm trong `kênh N/assets/source_library/<source_handle>/`.
- Kênh 1 có thư mục riêng bên trong `kênh 1/assets/source_library/`.
- `source-download-history.csv` là lịch sử chuẩn: video ID, tiêu đề, đường dẫn, dung lượng, SHA-256, trạng thái quyền và xử lý. Giữ lại dòng lịch sử kể cả sau khi xóa file nguồn.
- `source-download-batch.csv` là manifest của batch gần nhất; `source-download-archive.txt` là danh sách ID để chặn tải trùng, kể cả nguồn đã render và xóa khỏi thư viện.
- `source-download-plan.csv` ghi số file còn trong thư viện và trạng thái quyền sử dụng theo từng kênh.

Tên file bắt đầu bằng YouTube video ID. Batch đã hoàn tất hiện có tối đa 10 mục trên mỗi kênh; video mẫu `LKcBVWylaxA` được tính vào giới hạn 10 của kênh 4.

## Quy trình tải tiếp

Chạy `python tools/download_source_batch.py`. Script đọc lịch sử, bỏ qua ID đã tải còn tồn tại trên đĩa và ID đã render rồi xóa, chỉ chọn video dài hơn 60 phút, và giữ trần 10 nguồn duy nhất cho mỗi kênh. Sau khi batch dừng bất thường, chạy `python tools/reconcile_source_downloads.py` để đồng bộ file MP4 còn trong thư viện mà vẫn giữ lịch sử các nguồn đã tiêu thụ.

## Dùng rồi dọn source

Trong VideoRemakerStudio, nhập file MP4 từ thư viện hoặc dùng chức năng import folder nếu phiên bản đang cài hỗ trợ. Mỗi file nguồn là một đầu vào riêng. Video được tải ở tối đa 360p để nhẹ hơn; không xem đây là bản đầu ra cuối cùng. Sau khi MP4 đầu ra tồn tại và qua QC, xóa đúng file đã dùng khỏi `source_library`, cập nhật lịch sử thành `rendered_source_removed` / `rendered_and_qc_passed`, và giữ video ID cùng SHA-256 trong history/archive để không tải trùng. Không xóa trước khi render và QC hoàn tất.

## Trạng thái quyền sử dụng

Bạn đã xác nhận có giấy phép sử dụng cho các nguồn và giữ giấy tờ riêng tư; quy trình không yêu cầu bạn gửi giấy tờ. `source-download-plan.csv` và lịch sử tải phản ánh xác nhận này. Có thể dùng VideoRemakerStudio để dựng; YouTube có thể hiển thị kiểm tra bản quyền khi upload. Việc giữ nguyên cốt truyện/giọng đọc rồi chỉ thay nền vẫn có thể ảnh hưởng đánh giá reused content khi xét kiếm tiền.
