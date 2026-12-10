from pathlib import Path
root=Path(r"C:\Users\PC\Desktop\Youtube\List_channel\kênh 1\projects")
data={
3:("# Thumbnail — Video03","- Hook: 30 NĂM XA XỨ / CHA NGỦ TRONG XE?","- Bố cục serif lệch phải; vàng/kem trên navy, dấu gạch vàng.","- Nền AI tạo riêng: người đàn ông Việt ở Mỹ trong xe, ảnh gia đình cạnh ghế; minh họa, không phải người thật.","- Tệp cuối: deliverables/NhaMinhHaiNoi_Video03_thumbnail_v2.png (1280×720)."),
4:("# Thumbnail — Video04","- Hook: MẸ GÓA / CÙNG 2 CON VƯỢT BIỂN","- Mốc 1979 trong nhãn đỏ; chữ sans đậm trên vùng tối bên trái.","- Nền AI tạo riêng: mẹ và con trên thuyền lúc hoàng hôn; minh họa, không phải người thật.","- Tệp cuối: deliverables/NhaMinhHaiNoi_Video04_thumbnail_v2.png (1280×720)."),
5:("# Thumbnail — Video05","- Hook: 35 USD / THẺ BỊ TỪ CHỐI?","- Bố cục lệch phải, serif lớn; burgundy, vàng và kem.","- Nền tiệm nail minh họa từ ảnh AI sạch trong working; chữ được dàn riêng.","- Tệp cuối: deliverables/NhaMinhHaiNoi_Video05_thumbnail_v2.png (1280×720)."),
6:("# Thumbnail — Video06","- Hook: NGUY CƠ / TRỤC XUẤT?","- Kicker chuyến thăm Úc; bố cục lệch phải, vạch đỏ, chữ sans vàng/kem.","- Nền sân bay minh họa từ ảnh AI sạch trong working; không đại diện nhân vật thật.","- Tệp cuối: deliverables/NhaMinhHaiNoi_Video06_thumbnail_v2.png (1280×720)."),
7:("# Thumbnail — Video07","- Hook: 82 NGƯỜI RA ĐI / 18 SỐNG SÓT?","- Nền biển chàm; nhãn vàng; câu số có dấu hỏi và chú thích đây là con số theo lời kể nguồn.","- Nền AI tạo riêng: thuyền vượt biển lúc bình minh; minh họa, không phải tư liệu lịch sử.","- Tệp cuối: deliverables/NhaMinhHaiNoi_Video07_thumbnail_v2.png (1280×720)."),
8:("# Thumbnail — Video08","- Hook: ANH EM RẠN NỨT / VÌ TIỆM NAIL?","- Bố cục chia lệch trái; fuchsia/turquoise trên nền teal, chữ sans đậm.","- Nền AI tạo riêng: hai anh em trong tiệm sau giờ làm, không có bạo lực; minh họa, không phải người thật.","- Tệp cuối: deliverables/NhaMinhHaiNoi_Video08_thumbnail_v2.png (1280×720)."),
9:("# Thumbnail — Video09","- Hook: CHIẾC GHẾ CÒN TRỐNG / AI ĐÃ RỜI ĐI MÃI MÃI?","- Bố cục chữ serif trên bảng kem/amber lệch trái; không dùng lối hồ sơ/giật gân.","- Nền AI tạo riêng: bữa cơm gia đình với một ghế trống; minh họa, không phải người thật.","- Tệp cuối: deliverables/NhaMinhHaiNoi_Video09_thumbnail_v2.png (1280×720)."),
10:("# Thumbnail — Video10","- Hook: 1975 / MẸ BẦU + 4 CON / CÙNG VƯỢT BIỂN","- Nền tối bên phải; năm lớn màu vàng và vạch đỏ; chữ sans đậm.","- Nền AI tạo riêng: gia đình trên thuyền, mẹ đang mang thai; minh họa, không phải người thật.","- Tệp cuối: deliverables/NhaMinhHaiNoi_Video10_thumbnail_v2.png (1280×720)."),
11:("# Thumbnail — Video11","- Hook: CHỦ 3 TIỆM NAIL / BỊ BẮT?","- Nhãn đỏ “ANH QUỐC”; chữ sans đậm vàng/kem lệch trái.","- Nền AI tạo riêng: chủ tiệm nail Việt tại London; minh họa, không phải người thật.","- Tệp cuối: deliverables/NhaMinhHaiNoi_Video11_thumbnail_v2.png (1280×720).")
}
for n,lines in data.items():
    p=root/f"Video{n:02d}"/"working"/"thumbnail_layout_notes.md"
    p.write_text("\n".join(lines)+"\n",encoding="utf-8")
print("Updated layout notes for Video03–Video11.")

