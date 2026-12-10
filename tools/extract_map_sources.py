import json
from pathlib import Path
import sys

sys.stdout.reconfigure(encoding="utf-8")

p = Path(r"C:\Users\PC\Downloads\Ban-Do-Kenh-Viet-Kieu_2026-11-26.html")
s = p.read_text(encoding="utf-8")
data = json.loads(s.split('<script type="application/json" id="data">', 1)[1].split('</script>', 1)[0])
rows = sorted(data["kenh"], key=lambda x: (x.get("view_cao_nhat") or 0, x.get("dang_ky") or 0), reverse=True)
targets = {"@LifeStoriesRadio", "@ChuyenXuCoHoa247", "@Radiotuổi_vàngson", "@Radiotuổivàngson",
           "@PhanDoiXaXuOfficial", "@vietkieunguocdong", "@SửKý1975", "@HoiUcSaiGon",
           "@VIỆTKIỀUTÂMSỰ-j9y", "@noilongvietkieu", "@PhíaSauGiấcMơMỹ"}
for c in rows:
    if c.get("handle") in targets:
        print("\t".join(str(c.get(k, "")) for k in ("kenh", "handle", "the_loai", "nhanh", "dang_ky", "view_cao_nhat", "dang_gan_nhat", "ai_ty_le")))
