from pathlib import Path
from tempfile import gettempdir
from PIL import Image, ImageDraw

root = Path(r"C:\Users\PC\Desktop\Youtube\List_channel")
items = []
for slot in range(2, 11):
    deliver = root / f"kênh {slot}" / "projects" / "Video01" / "deliverables"
    thumb = deliver / f"Kenh{slot}_Video01_thumbnail.png"
    if thumb.exists():
        image = Image.open(thumb).convert("RGB")
        image.thumbnail((480, 270))
        items.append((slot, image))

cell_w, cell_h = 500, 310
sheet = Image.new("RGB", (cell_w * 3, cell_h * 3), "#edf1f5")
draw = ImageDraw.Draw(sheet)
for index, (slot, image) in enumerate(items):
    x, y = (index % 3) * cell_w + 10, (index // 3) * cell_h + 10
    sheet.paste(image, (x, y + 25))
    draw.text((x, y), f"Kênh {slot}", fill="#172532")

output = Path(gettempdir()) / "youtube-pilot-contact-sheet.jpg"
sheet.save(output, quality=88)
print(output)
