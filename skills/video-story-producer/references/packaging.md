# Packaging: title, description, chapters, thumbnail prompt

Goal: the re-told story gets clicked (CTR), found (SEO) and watched to the end (retention), without inventing
facts. The worker runs this as one short AI answer (`packaging.py prompt`) followed by code; follow the same
rules when packaging by hand. The workflow does not render a thumbnail.

## Titles

- 6 options, 2 per style: **curiosity** (open a gap; hint at the reveal, never give it away), **drama** (sudden
  reversal, harsh timing, concrete number, the price paid), **emotion** (family bond, sacrifice, regret).
- 55–75 characters; the hook and the primary keyword in the first ~45 characters (mobile cuts at ~60).
- A concrete detail (age, years, place, amount) when the story has one; strong verb; no ALL CAPS, no emoji,
  no "| channel name". Strong words only when the story really has that turn.
- The 5 others are A/B alternatives for YouTube "Test & Compare" in `upload_metadata.txt`.

## Description (SEO + retention)

- Hook (≤150 characters, shown in search): primary keyword + central conflict, ending on tension.
- Body (2 short paragraphs, 450–800 characters): who/where/how long/what happened, stakes and turning points;
  keep the ending open. Weave in 2–3 related search phrases naturally. End with one specific question.
- Chapters ("Nội dung chính"): one short curiosity label per beat, no ending spoilers; code adds timestamps from
  the beat timeline (first 00:00, ≥3 chapters, each ≥10 s).
- Then CTA, one-line disclosure, 3–5 hashtags with the channel hashtag first. Tags: 12–18 phrases.
- A pinned-comment question to start replies.

## Thumbnail prompt (Gemini web)

- `upload_metadata.txt` ends with a copy-paste prompt for gemini.google.com that asks for the full image
  including the exact Vietnamese text (headline in capitals, subline, optional badge).
- The prompt follows the SOURCE video's thumbnail (high-CTR template): `thumbnail_pattern.py` analyses it once per
  episode (cached in `working/thumbnail_pattern.json`) into composition, palette, text layout and graphics; the AI only
  supplies the scene, the text and word counts matching the template. Attach `<prefix>_VideoNN_source_thumbnail.jpg`
  (delivered next to `upload_metadata.txt`) to Gemini together with the prompt. If analysis fails, a generic prompt is used.
- After generating: check every Vietnamese diacritic, readability at phone size, faces not covered, bottom-right
  corner free (YouTube duration label), no logos/watermarks/official seals. Regenerate if text is wrong.
