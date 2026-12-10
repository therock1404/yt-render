"""Replace the former nested channel-1 path with the canonical slot path."""
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
EXTENSIONS = {".csv", ".json", ".html", ".md", ".txt", ".py", ".ps1"}
SKIP = (
    "tools/VideoRemakerStudio/python/",
    "tools/VideoRemakerStudio/node_modules/",
    "tools/yt-dlp-meta-venv/",
)
PATTERN = re.compile(r"(List_channel[\\/]+kênh 1)[\\/]+NhaMinhHaiNoi")

changed = []
for path in ROOT.rglob("*"):
    if not path.is_file() or path.suffix.lower() not in EXTENSIONS:
        continue
    relative = path.relative_to(ROOT).as_posix()
    if any(relative.startswith(prefix) for prefix in SKIP):
        continue
    try:
        content = path.read_text(encoding="utf-8-sig")
    except (UnicodeDecodeError, OSError):
        continue
    updated, count = PATTERN.subn(r"\1", content)
    if count:
        path.write_text(updated, encoding="utf-8")
        changed.append((relative, count))

for relative, count in changed:
    print(f"{relative}: {count}")
print(f"Updated {sum(count for _, count in changed)} references in {len(changed)} files.")
