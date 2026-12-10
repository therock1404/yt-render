# Video channel workspace layout

`List_channel` is the canonical home for channel folders. Each channel is directly in `List_channel\kênh N`; do not add a brand subfolder. Channel assets and episode deliverables stay with their channel.

```text
Youtube/
├── List_channel/
│   ├── installers/centbrowser_5.3.1184.31_x64_portable.rar  # single installer archive
│   └── kênh N/
│       ├── centbrowser_5.3.1184.31_x64_portable/ # preserve login/profile in place
│       ├── channel_profile.md
│       ├── brand/
│       ├── assets/
│       │   ├── source_library/<source_handle>/   # downloaded source episodes
│       │   └── reusable_backgrounds/             # user-approved reusable clips
│       └── projects/VideoNN/
│           ├── inputs/       # source reference/copy; originals stay unchanged
│           ├── footage/      # episode-specific licensed visual clips and source notes
│           ├── working/      # transcript, template, logs, cache, previews
│           └── (root)        # after QC: <prefix>_VideoNN.mp4, *_thumbnail_v2.png, upload_metadata.txt only
├── tools/
│   ├── AutoTruyenTool/
│   ├── Cắt Video/
│   └── VideoRemakerStudio/
└── skills/video-story-producer/
```

Do not move, rename, copy, merge, or clean files inside any channel's Cent Browser folder. Keep the single archived installer at `List_channel/installers`. For new episodes, increment `VideoNN`. Reusable background originals stay in the channel library; copy only selected clips into that episode's `footage` folder and retain a source/license record. Source-library story MP4s are deleted only after a final render passes QC; retain their ID/hash/status in the root source history and archive to prevent re-download. After QC the episode root contains only the final MP4, `*_thumbnail_v2.png`, and upload metadata text; `deliverables`, `inputs`, `working`, and `footage` are removed. During production keep subtitles/intermediates in `working`. Channel 1's established `projects/Video01` is its reference package.
