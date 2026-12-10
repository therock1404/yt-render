# Quy tắc giữ file và dọn thư mục

- Nguồn dữ liệu kênh ưu tiên nhất là n8n Data Table **YouTube Channel Registry** (`RHj2YG2oJu2iIb18`). Khi file JSON/CSV/HTML trong List_channel hoặc n8n-demo khác với Data Table, theo Data Table; các file đó chỉ là lịch sử, không sửa để đổi cấu hình kênh.

- Chỉ lưu file phục vụ vận hành, chỉnh sửa hoặc xuất bản. Tuân theo cấu trúc trong README.md và List_channel/CHANNEL-CREATION-BRAND-STANDARD.md.
- Không lưu contact sheet, ảnh ghép so sánh, screenshot kiểm tra và preview dùng một lần trong thư mục kênh. Nếu cần để kiểm tra, tạo trong thư mục tạm hệ điều hành rồi dọn sau khi dùng.
- Bản xuất cuối của tập (MP4 `<prefix>_VideoNN.mp4`, `upload_metadata.txt` kèm prompt thumbnail bám mẫu thumbnail nguồn cho Gemini web, và ảnh mẫu `<prefix>_VideoNN_source_thumbnail.jpg` để đính kèm; workflow không dựng thumbnail, người dùng tự tạo ảnh từ prompt và có thể lưu thành `<prefix>_VideoNN_thumbnail_v2.png`) nằm trực tiếp ở gốc projects/VideoNN; sau QC không giữ thư mục deliverables (theo skills/video-story-producer/SKILL.md). Bộ nhận diện đã chốt trong brand; tài sản dùng lại trong assets; đầu vào trong inputs; phần dựng đang dùng trong working. Không tự đổi đường dẫn đang được tool hoặc dự án tham chiếu.
- Giữ file nguồn chỉnh sửa, script, cấu hình, profile kênh, dữ liệu tài khoản/trình duyệt, license, registry và lịch sử tải. Không xóa chỉ vì tên có old, backup, preview, temp hoặc vì file đã lâu.
- Khi dọn định kỳ: chỉ xóa file trung gian xác định được là có thể tái tạo và không được dự án đang chạy sử dụng. Contact sheet cũ hơn 7 ngày có thể dọn sau khi kiểm tra tham chiếu. File chưa rõ vai trò thì giữ và báo ngắn gọn.
- Không tự dọn runtime ứng dụng, môi trường Python, n8n-data, cơ sở dữ liệu hay đi qua junction/symlink. Không xóa nguồn video trong đợt dọn chung; quy trình xóa nguồn sau render/QC phải theo README-source-library.md.
- Với bản trùng: chỉ dọn khi đã xác minh cùng nội dung và bản giữ lại có vai trò rõ ràng; không phá tham chiếu dự án. Không tạo thêm contact sheet, bản sao lưu hoặc báo cáo tồn trên đĩa chỉ để ghi lại việc dọn.
