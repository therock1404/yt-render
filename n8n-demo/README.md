# YouTube workflows (local n8n)

## Tạo kênh và nhận diện

Mở [YouTube — Tạo kênh và nhận diện](http://localhost:5678/workflow/2AgHP9x3ydpHYHuC),
bấm **Execute workflow ở dưới canvas**. Form nhận chủ đề, số kênh mới (1–10) và cách chọn nguồn:

Chủ đề/khán giả/định hướng là thông tin bổ sung không bắt buộc. Với kênh mẫu, AI phân tích mô tả,
tiêu đề và video công khai để suy ra hướng nội dung; nếu bạn nhập định hướng thì ưu tiên yêu cầu đó.
Khán giả của nguồn là suy luận có bằng chứng, không phải dữ liệu YouTube Analytics.
Nếu tự tìm nguồn và để trống định hướng, AI tham khảo danh sách hiện có để đề xuất hướng phù hợp.

- Tự tìm: AI tìm bằng web, worker xác minh channel ID/video thật; chặn nguồn đã có hoặc chọn lặp
  trong đợt. Mặc định cần 10 video từ 60 phút; hai ngưỡng này có thể đổi trong form.
- Kênh mẫu: nhập URL/@handle; được phép dùng lại nguồn cũ và dùng chung nguồn cho nhiều kênh mới.

Sau khi gửi form đầu tiên, workflow tự dùng các nguồn đã xác minh và phân tích, không dừng để duyệt.
Nguồn tự tìm được chọn khác nhau; kênh mẫu được phân bổ theo số kênh yêu cầu, cho phép dùng chung.
AI áp dụng `video-story-producer`,
`CHANNEL-CREATION-BRAND-STANDARD.md` và thumbnail playbook để tạo tên, định vị, khán giả,
mô tả, trụ cột nội dung, ý tưởng video và hướng thumbnail riêng. Nguồn chung vẫn cần nội dung
và ít nhất bốn yếu tố nhận diện khác nhau. AI tạo minh họa vector/thiết kế gốc có nguồn chỉnh sửa được;
không phụ thuộc API tạo ảnh trả phí. AI kiểm tra ảnh thật trong một lượt độc lập và sửa lỗi.
Worker kiểm tra PNG, kích thước, nền trong suốt, tên trùng và ảnh sao chép trước khi chốt
logo 1024×1024, banner 2560×1440, watermark trong suốt 150×150 vào `brand/` và thêm Data Table.

Hồ sơ/mô tả/hướng thumbnail nằm tại `List_channel/kênh N/`; nguồn chỉnh sửa và license ở
`assets/brand_source_materials`; phần đang dựng/QC tại `projects/working/brand/<run_id>`.
Đây là gói hồ sơ và nhận diện tại máy. Bảng ghi `profile_ready_not_created_on_youtube`,
chưa có YouTube ID/OAuth; quyền tái sử dụng video nguồn cũng không tự được cấp.
Khảo sát/thiết kế chờ máy rảnh theo cổng điều phối chung; chờ người chọn nguồn không giữ cổng này.
Xem tiến độ và đường dẫn kết quả ở **Tổng quan các kênh mới** trong execution.
Trạng thái/log ở `skill-worker/channel-setup-state` và `channel-setup-work`, không phải Registry dự phòng.
Workflow xuất tại `workflows/01-channel-setup.json`, SDK ở cạnh.
AI chạy qua `skill-worker/ai_providers.json`: chọn một hoặc nhiều provider (Codex, Claude, Gemini), đăng nhập sẵn hoặc API key trong biến môi trường. Provider hết hạn mức/thiếu key được bỏ qua để chuyển sang provider kế tiếp; nếu tất cả đều không dùng được, worker báo đúng nguyên nhân và giữ các file đang dựng.
Có thể tiếp tục chính job qua POST `/channel-setup/jobs/<job_id>/produce` với lựa chọn nguồn cũ
(hoặc body rỗng để dùng lựa chọn đã lưu), khi chưa có hàng nào của job được đăng ký.
Việc tiếp tục giữ nguyên slot/thư mục đã cấp và script chỉnh sửa; không tạo một kênh thay thế.
Không tự thử liên tục khi hạn mức chưa được cấp lại.

## Video Story Producer — full production workflow

Open [YouTube — Sản xuất video kể chuyện](http://localhost:5678/workflow/EWFBQyzx4OKMoLPu).
Run `Start-VideoWorkflow.ps1` after restarting Windows to start n8n and the local production worker.
Use the **Execute workflow** button at the bottom of the n8n canvas, not Execute step on the trigger.
The native form reads live channel choices from the same Data Table. Tick one or more channels,
choose **Số video cần làm mỗi kênh** (1–10) and **Số video xử lý đồng thời**: 1 (default), 2, 3 or 4.
On the next page, leave the sources empty to auto-pick the oldest unused ones, or tick the ones you want
(any shortfall is auto-filled), then confirm. VideoNN is assigned automatically and never reused.
Selecting several sources does not automatically increase concurrency.
The form excludes sources already rendered, currently processing or reserved by queued requests.
It checks availability again on submission to reject stale selections and duplicate sources.
If a channel has fewer unused sources than the requested count, the refill branch waits for production to be idle, then downloads
exactly the shortfall of new videos longer than 60 minutes from that channel's Data Table source URL, at 360p.
It preserves download history/archive, excludes old IDs, and requires the source handle to have
the existing user-confirmed permission recorded in history. It then refreshes the source form.
When all remaining sources are merely reserved, it waits for availability instead of downloading.
Failed refill attempts stop with a concrete error; they never silently reuse a rendered source.
The main workflow processes the full source, with no preview/demo mode.
It executes the installed skill through the authenticated Codex CLI: full-source analysis, footage selection/download,
scene-aware VRS rendering, a distinct Vietnamese thumbnail, accurate metadata, and AI QC with corrections.
Only files passing the final checks are kept, directly in the episode root (no `deliverables` folder after QC); source-library cleanup follows the skill.
See `skill-worker/OPERATING.txt` for inputs, output paths, account sign-in and retry behavior.
The importable main workflow is `workflows/05-video-story-producer.json`.
Its internal child is `workflows/07-video-production-task.json` (cash2S0DEQE9n630), called automatically;
users start only the main workflow. SDK sources are alongside both exports.
The main execution reports the batch in **Tiến độ cả đợt** and **Kết quả từng video**.
Each video has an internal child execution with its own four stages, errors and saved progress.
Open the child and inspect **Tiến độ 1/2/3/4** under `progress`. A proxy on localhost:9282
adds real transcription chunk counts, available footage counts, render percentage and QC checks.
These settings apply to new executions; already-running executions keep their original snapshot.
The gateway on port 9282 also persists a FIFO queue in `skill-worker/production-queue.json`.
Each video holds one slot across all four stages, including the gaps between stages.
The global limit defaults to 1; the selected 1–4 limit applies to AI and render work on this PC.
Later requests wait FIFO until a slot is free. A different limit is accepted only when previous
batches have drained; concurrent batches must use the same limit.
Batch admission is atomic: a stale/duplicate source or episode rejects the whole batch before media work.
Previously failed runs can resume with their original channel, source, episode and revision;
completed analysis is reused. A fresh stage failure is still reported and stops that video.
HTTP polling retries transient failures. If an internal execution stops, its slot is released
only after the external worker exits; other videos keep their own slots.
Finalizers serialize shared source-history/archive writes to avoid concurrent lost updates.
Refill downloads hold the same exclusion gate while active. Data Table API and progress reads may run concurrently.
Queue state and raw submitted form data persist outside channel directories. Do not delete this operational state.
A production error releases the reservation only after the external worker becomes idle.
If n8n alone is stopped after intake, its external task is not cancelled; the reservation stays held.
Unstarted admissions expire after ten minutes. Never clear a reservation while the worker is busy.
`workflows/04-vrs-production.json` is the earlier renderer-only integration, retained as a reference.

## Shared channel registry

The n8n Data Table **YouTube Channel Registry** is the only authoritative channel store.
Its 10 rows contain channel names, strategy, paths, branding, source references and connection flags.
The form, channel settings page and worker read/write
that same table through **YouTube — Quản lý dữ liệu kênh (nội bộ)**, a localhost-only helper workflow.
See [CHANNEL-REGISTRY.md](CHANNEL-REGISTRY.md) for the API and field contract.
Old registry JSON/CSV files are historical snapshots and are never used as a runtime fallback.
Production has one entry point: Execute in n8n opens the channel/source form.
The channel manager only edits channel settings. Publishing this workflow does not publish any video.

## Original checklist demo

The original `youtube-production-demo.json` is intentionally read-only. It shows a channel-specific episode moving through a production checklist and produces a status item in n8n's execution view. It does not read media, call AI, upload to YouTube, or publish anything.

## Start

Run `Start-n8n.ps1` from this folder. After n8n starts, open http://localhost:5678, create the local owner account on first run, then import `youtube-production-demo.json` from the Workflows page. Open the workflow and select **Test workflow** to see the demo execution.

The workflow runs on this computer. Keep the UI bound to localhost and do not expose the instance to the public internet without proper authentication and security configuration.

## Demo workflow

Manual trigger → sample episode data → status/checklist output. The next iteration can replace sample data with a watched intake folder, local rendering scripts, a review queue, and (only after YouTube OAuth is configured) upload and analytics steps.
