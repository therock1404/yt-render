# Chuẩn tạo kênh và nhận diện thương hiệu

Tài liệu này là quy trình chuẩn cho mọi kênh mới. Mỗi kênh cần có một ý tưởng hình ảnh riêng; thay tên, đổi màu trên cùng một mẫu không được xem là thiết kế riêng.

## Bộ file cuối trong từng `brand/`

Chỉ giữ các file đã chọn để dùng:

- `logo.png`: avatar minh họa vuông; hình ảnh phải gắn trực tiếp với chủ đề và tên kênh.
- `banner.png`: banner YouTube 2560 × 1440 px.
- `watermark.png`: hình mờ video PNG trong suốt, 150 × 150 px, tối đa 1 MB; dùng phiên bản giản lược riêng của avatar, không chữ nhỏ.
- Không bắt buộc có logo ngang; tên kênh có thể được đặt trong từng ấn phẩm khi cần.

Hình mờ đặt trong `brand/watermark.png`; trước khi dùng phải kiểm tra đúng 150 × 150 px, PNG tĩnh, nền ngoài biểu tượng trong suốt và dung lượng dưới 1 MB. Chọn biểu tượng hoặc cảnh cận giản lược để nhận diện khi thu nhỏ; không dùng tên dài hoặc chi tiết khó đọc.

Thumbnail được thiết kế riêng theo từng tập. Không cần một `thumbnail_template.svg` dùng chung trong `brand/`; ảnh thumbnail cuối nằm trực tiếp ở gốc `projects/VideoNN/` (không giữ thư mục `deliverables` sau QC).

Đưa bản nháp, ảnh nguồn, README, nhật ký license và phiên bản cũ ra khỏi `brand/`. Đặt trong `assets/brand_source_materials/` hoặc `projects/working/brand/`; không xóa ghi chú quyền sử dụng. `brand/` là thư mục lấy file để dùng, không phải kho lịch sử dựng.

## Quy trình thiết kế bắt buộc

1. Đọc `channel_profile.md`, xem logo/banner/thumbnail của các kênh hiện có và tra bảng nhận diện bên dưới.
2. Viết một câu định vị hình ảnh cho kênh mới: chủ đề, cảm xúc, biểu tượng chính, điều cần tránh.
3. Chọn bảng màu riêng, kiểu chữ có đủ dấu tiếng Việt, biểu tượng logo và cách đặt tên trên banner. Với mỗi tập, chọn bố cục, cỡ chữ, font và hook tò mò theo hình ảnh/câu chuyện. Có thể dùng từ mạnh khi nội dung chứng minh được; không bịa tình tiết để câu lượt xem. Không chỉ thay màu hoặc tên trên mẫu cũ. Tham khảo `THUMBNAIL-PLAYBOOK.md`.
4. Tạo hình nền riêng theo chủ đề. Không dùng chung một ảnh giữa các kênh; giữ URL/license nếu dùng stock. Hình AI hoặc stock chỉ làm bối cảnh minh họa, không giả làm nhân vật thật.
5. Giữ chữ banner trong vùng an toàn trung tâm YouTube (xấp xỉ 1546 × 423 px ở giữa canvas 2560 × 1440). Thumbnail tập dùng canvas 1280 × 720; xuất thử và xem ở kích thước nhỏ để kiểm tra độ đọc.
6. So sánh trực tiếp với banner/thumbnail hiện có. Nếu cần contact sheet để kiểm tra, chỉ tạo trong thư mục tạm hệ điều hành và dọn sau khi dùng; không lưu trong thư mục kênh. Nếu lặp cùng khung chữ giữa ảnh, hộp chữ tối giữa banner, màu chủ đạo hoặc hình tượng của kênh khác, đổi bố cục trước khi chốt.
7. Lưu bản cuối vào `brand/`; nguồn, license và bản nháp đặt ở thư mục hỗ trợ. Cập nhật `channel_profile.md` và bảng nhận diện sau khi duyệt nội bộ.

Mỗi bộ nhận diện mới phải khác rõ ít nhất ở bốn yếu tố: bảng màu, biểu tượng/hình ảnh chủ đạo, vị trí chữ, kiểu chữ, cấu trúc thumbnail. Không lấy banner mẫu kênh 1 hay một kênh khác làm khuôn chung.

Chất lượng không được đánh đồng với khác biệt hoặc đúng kích thước. Với kênh truyện đời sống, minh họa phải truyền đạt con người, quan hệ và cảm xúc bằng bố cục, ánh sáng và chất liệu phù hợp. Không thay minh họa bằng icon lịch, điện thoại, checkmark hoặc hình học vẽ bằng code. Code chỉ hỗ trợ dàn trang, chữ và xuất kích thước từ artwork thật. Dùng công cụ tạo ảnh thực sự có sẵn hoặc ảnh/minh họa chuyên nghiệp có nguồn/license kiểm chứng; nếu thiếu khả năng này thì báo thiếu và dừng, không tự hạ chất lượng. Giữ ảnh nguồn raster, công cụ/run tạo hoặc URL/license và hash trong manifest `visual_sources.json` của lượt dựng. Không ghi nhận ảnh code là ảnh AI.

Định vị mới phải giữ thể loại và độ rộng chủ đề có bằng chứng từ kênh mẫu, trừ khi người dùng yêu cầu khác. Không tự ép vào một chủ đề cực hẹp hoặc mặc định tất cả là hư cấu. Ý tưởng tập đầu chỉ là đề tài chờ đối chiếu transcript; không bịa nhân vật, sự kiện và kết cục. QC xem avatar ở 98 px và crop banner 1546 × 423, kiểm tra cả chữ lẫn gương mặt chính.

## Bản sắc hình ảnh hiện tại

| Kênh | Bảng màu | Hình minh họa avatar | Bố cục banner |
|---|---|---|---|
| 1 — Nhà Mình Hai Nơi | Xanh sông nước, vàng ấm | Gia đình nhiều thế hệ bên mâm cơm, hai khung cảnh Việt Nam và Hoa Kỳ | Ảnh đời sống toàn khung; tiêu đề lớn lệch trái |
| 2 — Nghề Việt Bốn Phương | Teal đậm, đồng, kem | Người thợ Việt đang làm nghề giữa xưởng thủ công và khung cảnh nhiều nơi | Hai dòng chữ trái, vạch đồng dọc, không dùng thẻ chữ giữa ảnh |
| 3 — Tuổi Vàng Xa Xứ | Sage, kem, vàng dịu | Cặp vợ chồng cao tuổi cầm ảnh gia đình bên cửa sổ | Chân dung bên phải, tiêu đề serif trái trên nền thoáng |
| 4 — Trở Về Mái Nhà | Đất nung, xanh lá, kem | Người hồi hương được gia đình đón ở sân nhà | Hai dòng lệch trái, vạch đất nung, cảnh sân nhà mở |
| 5 — Hồ Sơ Việt Kiều | Burgundy, giấy kem, đỏ hồng | Bàn hồ sơ và ghi chép điều tra pháp lý | Tiêu đề lệch phải như bìa hồ sơ, nhãn tư liệu nhỏ |
| 6 — Trang Sử Story | Giấy bản đồ, xanh mực, đỏ son | Nhà nghiên cứu mở album tư liệu trong kho lưu trữ | Tiêu đề cân giữa trên giấy tư liệu, dấu son nhỏ |
| 7 — Ký Ức Thuyền Nhân | Chàm biển, hổ phách bình minh | Gia đình Việt trên thuyền giữa biển lúc bình minh | Tiêu đề giữa khoảng trời, không có hộp nền |
| 8 — Nghề Nail Bốn Phương | Fuchsia, turquoise, kem | Thợ nail Việt đang làm việc trong tiệm | Chữ xếp trái, đường chéo turquoise, ảnh tiệm ở phải |
| 9 — Tìm Lại Người Xưa | Hổ phách, hồng đất, nâu | Người thân Việt đoàn tụ sau nhiều năm xa cách | Người ở trái, tiêu đề căn phải trên nền sáng |
| 10 — Xứ Cờ Hoa: Hồ Sơ Di Trú | Navy, trắng, đỏ tiết chế | Gia đình Việt cùng xem hồ sơ di trú tại bàn | Bố cục newsroom có đường đỏ dọc, chữ trái trên vùng sáng |
| 12 — Bên Kia Nỗi Nhớ | Tím mận sâu, hồng đất, ngà, vàng ấm | Chân dung người phụ nữ Việt giữ ảnh mẹ, ánh sáng giàu chất liệu | Hai dòng serif bên trái, chân dung bên phải trong dải an toàn, cảnh quê Việt và thành phố xa xứ mở rộng |

## Danh sách kiểm tra trước khi tạo kênh mới

- Tên, chủ đề, khán giả, giọng kể và tagline đã được ghi trong profile.
- Không trùng kênh nguồn; hình ảnh thương hiệu cũng đã được so với kênh đang có.
- Avatar ưu tiên huy hiệu minh họa có cảnh cụ thể gắn với chủ đề; người/vật chính phải nhận ra được và tên kênh đọc rõ khi thu nhỏ. Mỗi kênh có cảnh, nhân vật, đạo cụ và màu riêng; không chỉ đổi tên trên một mẫu. Tránh biểu tượng hình học trừu tượng và con dấu giả cơ quan. Ảnh AI là minh họa tổng hợp, không đại diện cho người thật hoặc sự kiện có thật nếu không có xác minh.
- Banner đúng kích thước, chữ nằm vùng an toàn và không dùng lại bố cục chung.
- Thumbnail dùng hook tò mò có căn cứ, cỡ chữ lớn dễ đọc trên điện thoại và phong cách riêng của kênh; không áp một khuôn giật tít, màu sắc hoặc font chung lên mọi kênh.
- Tài sản cuối, nguồn ảnh và file hỗ trợ được lưu đúng thư mục; `brand/` chỉ có file đã chốt.
