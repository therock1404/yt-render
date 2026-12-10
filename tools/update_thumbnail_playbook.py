from pathlib import Path
import shutil
workspace=Path(r"C:\Users\PC\Desktop\Youtube")
for a,b in [(workspace/"skills/video-story-producer/SKILL.md",Path(r"C:\Users\PC\.codex\skills\video-story-producer\SKILL.md"))]:
    if b.exists() and b.resolve()!=a.resolve(): shutil.copy2(a,b)
for f in [workspace/"skills/video-story-producer/SKILL.md",Path(r"C:\Users\PC\.codex\skills\video-story-producer\SKILL.md")]:
    s=f.read_text(encoding="utf-8-sig")
    s=s.replace(
      "Use a clean episode still or licensed/generated visual. Generate or select the background without text, then typeset exact Vietnamese copy with a font that supports Vietnamese.",
      "Use a clean episode still or licensed/generated visual. Follow \`List_channel/THUMBNAIL-PLAYBOOK.md\` and the selected channel profile for that channel's own visual voice. Use a curiosity hook with bold, mobile-readable type and strong contrast when appropriate; words such as “sốc”, “bí mật” or “chấn động” must be supported by the story. Generate or select the background without text, then typeset exact Vietnamese copy with a font that supports Vietnamese."
    )
    f.write_text(s,encoding="utf-8-sig")
standard=workspace/"List_channel/CHANNEL-CREATION-BRAND-STANDARD.md"
s=standard.read_text(encoding="utf-8-sig")
s=s.replace(
"Với mỗi tập, chọn một bố cục thumbnail theo hook và hình ảnh riêng của câu chuyện. Không chỉ thay màu hoặc tên trên mẫu cũ.",
"Với mỗi tập, chọn bố cục, cỡ chữ, font và hook tò mò theo hình ảnh/câu chuyện. Có thể dùng từ mạnh khi nội dung chứng minh được; không bịa tình tiết để câu lượt xem. Không chỉ thay màu hoặc tên trên mẫu cũ. Tham khảo \`THUMBNAIL-PLAYBOOK.md\`."
)
s=s.replace(
"Thumbnail có ngôn ngữ riêng nhưng vẫn phù hợp từng chủ đề video; không ép các tập vào một câu giật tít.",
"Thumbnail dùng hook tò mò có căn cứ, cỡ chữ lớn dễ đọc trên điện thoại và phong cách riêng của kênh; không áp một khuôn giật tít, màu sắc hoặc font chung lên mọi kênh."
)
standard.write_text(s,encoding="utf-8-sig")
profile=workspace/"List_channel/kenh 1/channel_profile.md"
if not profile.exists(): profile=workspace/"List_channel/kênh 1/channel_profile.md"
s=profile.read_text(encoding="utf-8-sig")
if "## Hướng thumbnail" not in s:
    s += """

## Hướng thumbnail

Dùng hook lớn, dễ đọc trên điện thoại, gợi tò mò bằng mâu thuẫn hoặc lựa chọn thật sự có trong câu chuyện. Tông chính vẫn ấm và đồng cảm; vàng/kem trên xanh sông nước là nhận diện, đỏ chỉ làm điểm nhấn khi cần. Từ “bất ngờ”, “bí mật”, “sốc” hoặc “chấn động” chỉ dùng khi nội dung hỗ trợ rõ ràng. Thay đổi bố cục và kiểu chữ theo từng tập; không sao chép mẫu của kênh khác.
"""
profile.write_text(s,encoding="utf-8-sig")
workflow=workspace/"skills/video-story-producer/references/production-workflow.md"
s=workflow.read_text(encoding="utf-8-sig")
s=s.replace(
"Keep text out of the generated image; typeset exact copy with a Vietnamese-capable font, fit it to safe margins, and visually inspect the saved PNG for missing-glyph boxes, clipping, and story/visual mismatch.",
"Follow \`List_channel/THUMBNAIL-PLAYBOOK.md\` plus the channel profile; adapt each channel's palette, font, composition and level of drama. Use a large curiosity hook and strong contrast where appropriate, while ensuring any claim or dramatic word is supported by the story. Keep text out of the generated image; typeset exact copy with a Vietnamese-capable font, fit it to safe margins, and visually inspect the saved PNG for missing-glyph boxes, clipping, and story/visual mismatch."
)
workflow.write_text(s,encoding="utf-8-sig")
pw=Path(r"C:\Users\PC\.codex\skills\video-story-producer\references\production-workflow.md")
if pw.parent.exists(): pw.write_text(s,encoding="utf-8-sig")
print("Updated brand standard, channel 1 profile, and both skill copies.")

