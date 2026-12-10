from pathlib import Path
files=[Path(r"C:\Users\PC\Desktop\Youtube\skills\video-story-producer\SKILL.md"),Path(r"C:\Users\PC\.codex\skills\video-story-producer\SKILL.md"),Path(r"C:\Users\PC\Desktop\Youtube\skills\video-story-producer\references\production-workflow.md"),Path(r"C:\Users\PC\.codex\skills\video-story-producer\references\production-workflow.md"),Path(r"C:\Users\PC\Desktop\Youtube\List_channel\CHANNEL-CREATION-BRAND-STANDARD.md")]
for f in files:
 if f.exists():
  s=f.read_text(encoding="utf-8-sig").replace("\\`","`")
  f.write_text(s,encoding="utf-8-sig")
