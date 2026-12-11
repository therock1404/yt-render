# Báo cáo sản xuất và hiệu năng render Video01

**Kênh Chuyện Nhà Tuổi Xế** (`kenh-1`). Số liệu ghi nhận lúc **18:28 ngày 11/12/2026 (UTC+7)**. Video nguồn dài 2 giờ 40 phút 25 giây. Sau khi bỏ các đoạn chen ngang, phần nội dung giữ lại dài **2 giờ 39 phút 18 giây**.

## Kết luận

Dựng nền mất **2 giờ 27 phút 45 giây**, trong đó bước nối file chỉ mất khoảng **46 giây**. Phần lớn thời gian nằm ở vòng lặp dựng từng đoạn nền qua FFmpeg: đọc clip gốc, áp bộ lọc, ghi MP4 trung gian và kiểm tra thời lượng. Sau đó, pipeline đọc lại nền đã dựng để đắp lớp hình và phụ đề rồi mã hóa thành phẩm.

Ở thời điểm ghi nhận, phần render thành phẩm đã lưu **8/32 phần**. Phần 9 đang chạy, bộ đếm tiến độ báo khoảng **27%**. Chưa có MP4 cuối và bước kiểm tra chất lượng (QC) chưa bắt đầu.

## Quá trình thực hiện

| Mốc | Kết quả |
|---|---|
| Execution #12 | Workflow dừng ở bước lập hàng đợi vì thiếu `List_channel/source-download-history.csv`. File được tạo lại theo lược đồ 20 cột. |
| Execution #24 | API retry xếp hàng hai video với mức đồng thời bằng 1. Node thông báo của form chờ yêu cầu tiếp tục. Gửi yêu cầu qua URL tiếp tục có chữ ký đã mở lại chính execution này. |
| Execution con #28 và #29 | Cả hai tập đã tải xong nguồn và thumbnail. Bước mở hồ sơ trả HTTP 400 vì worker chỉ tìm skill sản xuất trong thư mục cài cá nhân. Các lần gọi lại trả 409 sau khi hàng đợi đã giải phóng lượt, khiến thông báo lỗi gốc bị che. |
| Khôi phục cùng batch | Worker được sửa để dùng bản skill có sẵn trong repo khi thiếu bản cài cá nhân và giữ lỗi gốc qua các lần gọi lại. Hai tác vụ dùng lại file nguồn, giữ ticket và mức đồng thời ban đầu. Execution #24 giữ lịch sử lỗi của lượt chạy n8n cũ. |
| 14:31:59–14:41:38 | Phiên âm và phân tích Video01 hoàn tất sau **9 phút 39 giây**. Phiên âm chia 33 phần. |
| 14:41:44–15:15:55 | Chọn cảnh và bổ sung footage hoàn tất sau **34 phút 11 giây**. Worker ghi nhận 15 cảnh, tải bổ sung 120 clip Pexels và thực hiện 129 vòng xếp lịch. |
| Từ 15:15:56 | Bắt đầu dựng. Chuẩn bị metadata, audio và phụ đề đầu vào trước khi FFmpeg dựng nền. |
| Khoảng 17:49 | Nối xong nền trung gian dung lượng khoảng **8,36 GB**. Kế hoạch có 594 đoạn; 593 đoạn dựng mới thành công. Đoạn 95 chỉ ra khoảng 0,6 giây nên bị loại sau các lần thử. Một đoạn đã dựng được dùng lại để nền đủ thời lượng. |
| 18:28 | Video01 đang render lớp hình và phụ đề qua NVIDIA NVENC. Video02 còn chờ ở vị trí 1. |

## Các điểm chậm trong code

| Khu vực | Điều quan sát được | Hướng kiểm chứng hoặc tối ưu |
|---|---|---|
| Dựng nền tuần tự | Vòng lặp chạy một lệnh FFmpeg cho mỗi đoạn, áp bộ lọc bằng `-vf`, mã hóa file trung gian, đo lại thời lượng rồi lưu trạng thái cache. Tổng chi phí tương đương khoảng 15 giây cho mỗi mục trong kế hoạch. NVENC tăng tốc mã hóa khi khả dụng. Đường chạy này vẫn dùng bộ lọc phần mềm cho các hiệu ứng. | Đo thời gian giải mã, lọc, mã hóa, đo thời lượng và lưu cache trên cùng một nhóm đoạn. Sau đó thử song song có giới hạn và so sánh tốc độ, RAM, GPU và tính đúng thứ tự. [VideoMixer](../tools/VideoRemakerStudio/core/video_mixer.py#L624) |
| Mã hóa hình qua hai lượt | Worker bật `bg_random_segments=True`. Mixer dựng nền thành MP4 trước, rồi đọc lại nền để render lớp hình và phụ đề thành 32 phần khoảng 5 phút. File nền của tập này khoảng 8,36 GB. | Kiểm tra khả năng đưa hiệu ứng nền vào luồng render thành phẩm. Chạy A/B với cùng kế hoạch cảnh và kiểm tra khung hình, thời lượng, phụ đề, khả năng tiếp tục từ cache và dung lượng tạm. Đường render theo timeline hiện có là một điểm để khảo sát. [Cấu hình worker](skill-worker/media.py#L288) · [Chọn cách dựng nền](../tools/VideoRemakerStudio/core/video_mixer.py#L965) · [Render theo phần](../tools/VideoRemakerStudio/core/video_mixer.py#L1572) |
| Tìm footage và xếp lịch | Bước này mất 34 phút 11 giây cho cả lượt tìm, tải và xếp lịch. Bộ lập kế hoạch có nhiều lượt thử và đo thời lượng clip. Chưa có số đo riêng để kết luận tải hay xếp lịch mất nhiều thời gian hơn. | Ghi thời gian từng bước và tỷ lệ dùng lại clip từ kho. Đo số lần probe và thời gian thử lịch trước khi thay đổi thuật toán. [Tìm footage](skill-worker/stock_search.py#L63) · [Xếp lịch](skill-worker/footage_coverage.py#L48) |
| Hiển thị tiến độ | Log có tiến độ từng đoạn nền. API tiến độ chưa có phần trăm cho giai đoạn này và chỉ hiển thị phần trăm khi bắt đầu render thành phẩm. Khoảng thời gian dài ở bước dựng nền và xuất audio dễ bị hiểu nhầm là treo. | Ghi rõ từng giai đoạn `dựng nền`, `xuất âm thanh`, `render hình`, `ghép file` và `QC`. Dùng số đoạn hoàn tất cho nền và thời lượng hình đã mã hóa cho render. [Đọc tiến độ](skill-worker/progress.py#L60) · [Ghi tiến độ](skill-worker/media.py#L68) |

Bước nối nền dùng `-c:v copy`, nên tối ưu ghép file sẽ ít tác động đến tổng thời gian của tập này. Ưu tiên đo và giảm chi phí dựng từng đoạn trước, rồi đánh giá việc bỏ một lượt mã hóa toàn bộ hình.

Số đo lấy từ lịch sử execution n8n, hàng đợi worker, trạng thái từng công đoạn, `produce.log` và cache render của Video01. Mốc ghép khoảng 46 giây được tính từ thời gian ghi log ghép và thời gian file nền được ghi xong. Đây là số liệu của một tập, chưa có benchmark A/B.
