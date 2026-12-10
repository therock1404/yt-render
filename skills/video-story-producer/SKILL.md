---
name: video-story-producer
description: Turn an existing narration and channel topic into a consistent long-form story-video package, including edit, licensed visuals, subtitles, thumbnail, and upload copy. Use when preparing a narrated episode; it does not publish to YouTube.
---

# Video Story Producer

Produce a finished, reviewable episode package that matches the selected channel profile. Supplied narration is the story source: preserve its meaning and voice; do not invent or rewrite plot unless requested.

## Fast pipeline (n8n worker and manual runs)

The goal is a faithful re-publish: same narration, intro/outro removed, new visuals, strong packaging.
Only two steps need AI; everything else is code in `n8n-demo/skill-worker`:

| Step | Who | What |
|---|---|---|
| analyze | AI, one tool-free answer | From `episode_brief.json` (head/tail cues, beat excerpts, stock tags): story start/end **cue indexes**, synopsis, beat summaries + visual keywords. Code (`episode_brief.py`) writes `content_plan.json`. |
| footage | code | `footage_select.py` ranks the channel stock library by tag match and adds clips until the render scheduler succeeds. Reports missing themes only if the library is truly short. |
| produce | AI, one tool-free answer + code | `packaging.py`: CTR/SEO titles, description with chapters, tags, pinned comment and a copy-paste Gemini-web thumbnail prompt that follows the source thumbnail's template (analysed by `thumbnail_pattern.py`; the source thumbnail is delivered as `<prefix>_VideoNN_source_thumbnail.jpg`) (see [references/packaging.md](references/packaging.md)); then the deterministic render. The workflow renders no thumbnail. |
| qc | code | `qc_checks.py`: cuts, last line, subtitles, licences, metadata, thumbnail prompt present, brand. No AI review. |

Do not re-read the whole transcript, the skill or other folders inside an AI step: the brief already holds
what the step needs. Use the full workflow below for new channels, first episodes or unusual sources.

## Workflow

1. Resolve the channel folder directly as `List_channel\kênh N` (channel slots are canonical; there is no brand subfolder). This workspace contains multiple channel slots: never assume Nhà Mình Hai Nơi is the only channel or apply its profile to another one. Match an explicitly named channel; if only a channel number is given, inspect its subfolders and ask which brand when ambiguous. Read that channel's `channel_profile.md`, brand assets, prior episode outputs, and `assets\reusable_backgrounds`. Preserve its profile, palette, naming, and tone. For a new channel, create a separate profile rather than copying another channel's identity.
2. Use `projects\<Episode>\inputs` for source references/copies, `working` for transcripts, templates, logs and intermediates, and `footage` for selected episode stock and source notes while producing. The user may add reusable clips to `assets\reusable_backgrounds`; inspect their contents and rights notes. Never move, rename, overwrite, or edit reusable originals. After final render and QC, place all retained upload files directly in the episode root: `<channel-prefix>_VideoNN.mp4`, `<channel-prefix>_VideoNN_thumbnail_v2.png`, and upload metadata text. Do not keep a `deliverables` subfolder after cleanup. Keep channel-wide assets and source-download history outside the episode project untouched.
3. Treat supplied narration as authoritative. Do not write new plot or replace the voice unless requested. Inspect the full audio/transcript, locate source-channel intro/outro, unrelated promotions, silence, and likely transcription errors. Preserve story lines; remove unrelated promotions from video/audio and working subtitles together. Do not edit the source media. After final render and QC, follow the source-library cleanup rule below. Prefer a verified subtitle/phrase boundary. Use `scripts/trim_video.py` for a timestamped final cut.
4. First select from the channel stock library by tag match (`footage_select.py`); tag new library clips in `stock_catalog.json` so they become selectable. Search for free-to-use stock footage only when the episode needs many distinct scenes, the channel library lacks enough relevant clips for its runtime without obvious repetition, or the channel is new/this is its first episode and no approved library exists. Search Pexels first, then other stock sources only if their current license and download terms can be verified. Prefer the official direct-download endpoint/CLI over browser interaction when permitted; do not open a browser just to download stock. If the prepared library is sufficient and relevant, reuse it without unnecessary searching.
5. For every downloaded clip, record creator, direct source-page URL, license/terms checked, access date, and local filename in `footage/SOURCES.md`. Check attribution requirements, commercial-use limits, and relevant model/property-release terms. Use permitted direct download methods (for Pexels, official `/download/video/<id>/` endpoint with redirects), keep reusable originals unchanged, and save selected episode clips in `projects\<Episode>\footage`. Do not spend time on a browser UI when a permitted direct download works. Do not call licensed stock public-domain or copyright-free unless its actual license says so. Never imply stock models are the story's actual people, or use imagery that contradicts the narration.
6. Build varied visuals around story beats; favor a sufficiently broad pool and clips long enough to avoid obvious repetition. If the pool remains inadequate, find suitable clips from other verified free-stock sources or generated visuals when available, and tell the user what coverage is still missing. Do not silently pass repetitive footage off as a complete visual treatment.
7. Render with the available toolchain. In this workspace, apps live under `tools\VideoRemakerStudio`; use its FFmpeg/FFprobe and per-episode settings. Feed a source-library item to VRS as an input; set the episode template to the episode `footage` directory. Keep pitch shift at 0 and speed at 1.0 unless requested. If CUDA is unavailable, choose CPU/INT8 or a locally available smaller Whisper model; choose 1080p instead of 4K on CPU. Never rewrite the global VRS config for a one-off episode. Keep narration speed and pitch natural, subtitles readable, and aspect ratio/resolution as requested. Do not modify global tool settings for one episode.
8. Follow [references/packaging.md](references/packaging.md) for titles, description and thumbnail. Create a distinct 1280x720 thumbnail for each episode, with one accurate story hook, short readable copy and mobile-safe contrast. Use a clean episode still or licensed/generated visual. Follow `List_channel/THUMBNAIL-PLAYBOOK.md` and the selected channel profile for that channel's own visual voice. Use a curiosity hook with bold, mobile-readable type and strong contrast when appropriate; words such as “sốc”, “bí mật” or “chấn động” must be supported by the story. Generate or select the background without text, then typeset exact Vietnamese copy with a font that supports Vietnamese. Do not rely on image generation to render final lettering. Fit every line within safe margins and visually inspect the saved PNG at full size for missing-glyph boxes, clipped text, contrast, and whether the image matches the story. Use the channel profile as brand guardrails, then choose composition, typography and image placement for this story; do not reuse a fixed layout across videos. Keep any episode-specific layout notes in `projects\<Episode>\working`; the final thumbnail PNG is the only thumbnail deliverable. `scripts/make_thumbnail.py` is optional when its layout fits the episode; do not let it make every channel or episode look the same.
9. Prepare upload metadata: a specific title and an episode-specific description that summarizes the actual story in 2–4 sentences, followed by context/disclosure and a channel-appropriate CTA, a few relevant hashtags, and comma-separated tags. Never use the title itself as the description. Check descriptions against the transcript and thumbnail; do not invent story details or present unverified events as fact. Keep channel description in the channel folder and episode copy with deliverables. Disclose fiction/dramatization/AI assistance when supported.
10. Quality-check duration, resolution, audio, final spoken words, outro removal, subtitle timing/tail, and representative frames near the beginning/middle/end. Confirm profile, title, thumbnail, description, and video agree. After the final MP4 exists and passes QC, put it at the episode project root as `<channel-prefix>_VideoNN.mp4`. Delete the consumed source MP4 from that channel's `assets\source_library` as requested. Update `List_channel\source-download-history.csv` with `download_status=rendered_source_removed`, `processing_status=rendered_and_qc_passed`, and a note linking the episode output; preserve the video ID/hash in history and archive so it is not downloaded again or counted as a new source. Only after QC and history update, put the final thumbnail v2 and upload metadata text at the episode root, remove extra deliverable files such as SRT, README, draft thumbnail, or full render, then remove the empty `deliverables` folder and episode-level `inputs`, `working`, and `footage` folders. Final episode layout: `<Episode>\<channel-prefix>_VideoNN.mp4`, `<Episode>\<channel-prefix>_VideoNN_thumbnail_v2.png`, and `<Episode>\upload_metadata.txt` (metadata may retain an existing `draft` suffix). Do not delete channel-wide assets, source history, or reusable backgrounds. Do not upload or schedule externally unless explicitly asked.

## Browser profiles

Every channel folder may contain `centbrowser_5.3.1184.31_x64_portable`; this is that channel’s login/profile data. Keep it exactly where it is and never reorganize, rename, copy, merge, or delete its contents. The one archived `.rar` installer belongs in `List_channel\installers`; do not make per-channel installer copies.

## Production steps

Follow [references/production-workflow.md](references/production-workflow.md) for source-library intake, narration transcript, intro/outro handling, licensed footage, VRS, thumbnail, upload copy, and final review. Treat user-confirmed written source permission as recorded privately; do not request paperwork. Leave YouTube’s upload copyright check to the user’s normal upload flow.

## Free-stock search

Search by story beat, location, mood, and shot type. Prefer official clip pages and save source/license evidence, not only search-result URLs. Search until there is enough varied material for the planned runtime, avoid near-duplicates, and stop once coverage is adequate. Skip clips with unclear rights and report the specific gap instead of assuming they are free to use.

## Channel profile and layout

Use the selected channel's own profile as the source of truth. For this workspace, use [references/nha-minh-hai-noi.md](references/nha-minh-hai-noi.md) only as a backup style reference and follow [references/workspace-layout.md](references/workspace-layout.md) for the canonical folder roles. Do not force this brand onto another channel.

For new channel identity or a brand refresh, also follow `List_channel\CHANNEL-CREATION-BRAND-STANDARD.md` and compare the design against every existing channel. For episode thumbnails, use the selected channel's profile and colors as guardrails, then build a new story-specific composition. A shared per-channel `thumbnail_template.svg` is not required.

## Helpers

- `scripts/trim_video.py`: cut a finished MP4 at a supplied end time and optionally trim/reindex the matching SRT, preserving the source.
- `scripts/make_thumbnail.py`: optional utility to render a 1280x720 thumbnail from a clean still using PySide6; vary layout by episode.


