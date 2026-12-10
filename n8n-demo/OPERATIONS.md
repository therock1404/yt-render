# Vận hành YouTube qua n8n

## Các workflow đang dùng

- **YouTube — Tạo kênh và nhận diện**: chọn số kênh/nguồn, tạo hồ sơ và bộ nhận diện riêng, lưu bảng (`2AgHP9x3ydpHYHuC`).
- **YouTube — Sản xuất video kể chuyện**: chọn kênh/nguồn, xử lý video theo mức đồng thời (`EWFBQyzx4OKMoLPu`).
- **YouTube — Tác vụ sản xuất video (nội bộ)**: workflow chính tự gọi cho từng video (`cash2S0DEQE9n630`).
- **YouTube — Quản lý dữ liệu kênh (nội bộ)**: đọc, sửa cấu hình và thêm kênh qua Data Table (`jGsOZgXg4HJaVNZl`).

Tạo kênh: Execute workflow → nhập số kênh/nguồn mẫu (định hướng tùy chọn) → gửi form một lần
→ AI tự phân tích và chọn nguồn → tạo hồ sơ/nhận diện → QC → thêm bảng chung. Không có bước duyệt giữa chừng.
Ngưỡng tự tìm mặc định: 10 video từ 60 phút. Kênh mẫu vẫn được xác minh nhưng cho phép trùng nguồn.
Đây là gói hồ sơ/nhận diện cục bộ; trạng thái kết nối ghi rõ chưa tạo kênh thật trên YouTube.

## Danh sách kênh

Nguồn duy nhất là n8n Data Table **YouTube Channel Registry** (`RHj2YG2oJu2iIb18`).
Đã chuyển đủ tên, chủ đề, nguồn tham khảo, nhận diện và đường dẫn cho 10 kênh; giữ row ID và các giá trị tài khoản đã nhập.
Đường dẫn kênh 1 đã sửa về thư mục trực tiếp `List_channel/kênh 1`.

Quản lý cấu hình kênh tại http://127.0.0.1:9281/channels/manage; sửa tên/chủ đề/đường dẫn trực tiếp trong Data Table.
Giao diện và worker đọc/ghi cùng bảng qua workflow phụ trợ **YouTube — Quản lý dữ liệu kênh (nội bộ)** (`jGsOZgXg4HJaVNZl`).
JSON/CSV danh sách cũ là lịch sử, không phải nguồn vận hành hoặc fallback. Không sửa chúng để thay đổi cấu hình kênh.

## Workflow sản xuất

**YouTube — Sản xuất video kể chuyện** (`EWFBQyzx4OKMoLPu`) chỉ có một điểm chạy:
**Execute workflow ở dưới canvas → chọn các kênh và số video đồng thời → chọn nguồn → xác nhận đợt**.
Không dùng Execute step trên node đầu. Có thể chọn nhiều nguồn ở mỗi kênh.
Mặc định 1 video xử lý đồng thời; form cho chọn 2, 3 hoặc 4 khi bắt đầu.
Mã tập tăng theo thứ tự nguồn trong danh sách từ tập bắt đầu của từng kênh.
Form lấy danh sách kênh từ Data Table qua Registry API. Bảng quản lý chỉ dùng để sửa cấu hình kênh.
Nguồn đã render, đang chạy hoặc đã xếp hàng được loại khỏi lựa chọn và kiểm tra lại khi gửi form.
Nếu hết nguồn chưa dùng, nhánh bổ sung chờ máy rảnh rồi tải tối đa 3 video mới trên 60 phút,
360p, từ URL nguồn trong chính Data Table; giữ history/archive để chặn tải lại ID cũ.
Nếu nguồn chỉ đang giữ chỗ thì chờ, không tải thêm. Tải lỗi hoặc chưa có quyền cho handle mới thì dừng báo lỗi.
Mỗi video giữ một lượt xuyên suốt 4 bước; PC chạy tối đa theo mức 1–4 đã chọn, phần còn lại chờ FIFO.
Chỉ đổi mức đồng thời khi các đợt trước đã hết. Nguồn/tập trùng hoặc lựa chọn cũ làm từ chối cả đợt.
Workflow chính báo tiến độ cả đợt; tác vụ nội bộ tự chạy từng video và lưu execution riêng.
Một video lỗi không hủy video khác. Khi điều phối lỗi, chỉ nhả lượt sau khi worker bên ngoài đã dừng.
API Registry và đọc tiến độ vẫn chạy nhẹ song song; tải bổ sung chờ toàn bộ sản xuất rảnh.
Khởi động bằng `Start-VideoWorkflow.ps1`. Xem `CHANNEL-REGISTRY.md` và `skill-worker/OPERATING.txt`.

Các công đoạn AI, VRS, QC và dọn nguồn theo skill được giữ nguyên. Video11 vẫn dừng; thay đổi nguồn danh sách không tự chạy lại tác vụ.
Upload/OAuth/Analytics là các tích hợp riêng chưa triển khai trong workflow sản xuất này.

## Các loại dữ liệu khác

- Data Table **YouTube Channel Monitor** giữ dữ liệu thống kê, không phải danh sách kênh thứ hai.
- `channel_profile.md`, brand, inputs, footage, working thuộc thư mục từng kênh/tập; bản cuối nằm ở gốc `projects/VideoNN`, không giữ `deliverables` sau QC.
- `source-download-history.csv` và archive quản lý vòng đời nguồn media; không thay thế Registry.
- Không dọn media hoặc xóa nguồn trong quá trình chuyển danh sách kênh.
## Kiểm tra nhận diện sau sửa chất lượng 04/12/2026

Điều chỉnh sau execution 102 theo người dùng: kết quả CLI đã báo `turn.completed` được chấp nhận trước mọi đánh giá trần; usage vượt mức chỉ ghi `usage_warning`, không gây fail và không chặn QC. Deadline/tool count chỉ ngắt agent chưa hoàn tất. File vẫn phải qua kiểm tra tính hợp lệ và QC chất lượng. Khi tiếp tục job lỗi chỉ vì kiểm tra usage cuối lượt, dùng lại thiết kế có response completed và artifact hợp lệ, không chạy thiết kế lần nữa. Execution cũ giữ nguyên lịch sử; worker tiếp tục trên cùng job/slot. Quy tắc này thay thế phần “chặn tiếp nếu usage vượt” trong cấu hình thử ban đầu bên dưới.

Thử ngân sách tạo kênh 14: worker ghim `gpt-6-sol`, thinking low cho phân tích/thiết kế, medium cho QC. Deadline mỗi lượt: phân tích/research 120s, thiết kế 360s, QC 240s; số tool event bắt đầu tương ứng 6/20/12. Mỗi stage tối đa hai lần gọi CLI (kể cả người dùng retry), không tự retry; lời nhắc chỉ cho một vòng sửa, còn số vòng sửa ngữ nghĩa không thể cưỡng chế chính xác bằng việc đếm command. Prompt tối đa 30.000 ký tự. Usage đã báo: chặn tiếp nếu input không cache vượt 30.000 (thiết kế 50.000) hoặc output vượt 4.000 (thiết kế 7.000). CLI thường báo usage cuối lượt, nên đây không phải trần token trả trước/chính xác trong từng request; deadline và tool count mới là giới hạn cưỡng chế trong lúc chạy. Mỗi stage giữ `*-budget.json`, lỗi vượt trần giữ artifact và không đăng ký kênh chưa QC. Các giới hạn này hiện áp dụng workflow tạo kênh; worker sản xuất video chưa dùng bộ giới hạn này.

Worker tạo kênh yêu cầu `visual_sources.json` trỏ ảnh raster gốc được giữ trong `assets/brand_source_materials`, hash khớp và có công cụ/run hoặc nguồn/license thực tế. QC thêm độ sát nguồn, khả năng kể chuyện bằng hình, độ hoàn thiện và xuất xứ tài sản. Không chấp nhận icon ứng dụng vẽ bằng code làm nhận diện. Execution 90 ngày 04/12/2026 đã tạo ba ảnh mới bằng ImageGen trong runtime Codex CLI, có file gốc và metadata C2PA ghi ChatGPT/gpt-image cùng thời điểm chạy. Vì vậy nhận định trước rằng headless CLI không có công cụ tạo ảnh tích hợp là không đúng với runtime đã thử. Phải kiểm tra capability thực tế của mỗi runtime, không mặc định có hoặc không. JSONL CLI không ghi đủ sự kiện sinh ảnh; đối chiếu file gốc, hash, metadata và thời điểm. Không tự chuyển sang API/CLI fallback trả phí hoặc cấu hình chi phí mới. Nếu thực sự thiếu công cụ và artwork phù hợp thì trả blocked.

Kênh 12 đã làm lại thành Bên Kia Nỗi Nhớ; giữ khóa, thư mục, bằng chứng nguồn và lịch sử execution 76. Bộ hiện hành có master raster và `export_brand_v2.py`; script lịch cũ giữ để truy vết. Chi tiết QC bản sửa ở `projects/working/brand/2026-12-04-quality-revision/` trong kênh 12.

