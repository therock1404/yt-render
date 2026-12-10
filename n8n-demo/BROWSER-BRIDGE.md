# Local browser bridge for YouTube Studio

## Purpose

n8n does not have an installed Playwright, Puppeteer, or Browserless node on this instance. A local browser worker is the bridge: n8n sends an allowlisted request to a localhost-only service, and the service drives a dedicated browser profile. Use the Cent Browser profile under `List_channel/kênh 2/cent/User Data` only after the owner confirms that this is the intended signed-in account.

## Current status

- Channel 2 profile and description are drafts in `List_channel/kênh 2/channel_profile.md`.
- `YouTube Channel Registry` has the matching `kenh-2` row; `connection_status=profile_draft_browser_session_not_verified` and `active=false`.
- Cent Browser is installed and running, but Codex could not attach its browser-control session. No Studio changes were made.
- Do not run the existing signed-in profile with remote debugging enabled unless the owner explicitly chooses that setup. Chrome DevTools Protocol grants control of the logged-in session.

## Intended design

1. A small local Playwright worker binds only to `127.0.0.1` and authenticates requests with a randomly generated bearer token stored outside workflow JSON.
2. Expose named actions only: `health`, `open_channel_customization`, `read_channel_profile`, and (after explicit owner review) `save_channel_profile`. Reject arbitrary URLs, JavaScript, shell commands, uploads, and publish actions.
3. n8n calls the worker through HTTP Request. The channel is selected from `YouTube Channel Registry`; the worker resolves `channel_key` to that slot's browser profile.
4. A save action fills only the channel name and description. Require a review gate before submitting; never change visibility, upload, or publish.
5. Log action, channel key, timestamp, and result without logging cookies, page storage, or authorization headers.

## Remaining setup

- Choose a browser-control method: a dedicated automation profile with one-time login, or attach to the existing Cent session after reviewing the session-control implications.
- Install/use Playwright for the selected browser, add the worker and bearer secret, then add a test-only n8n workflow calling `health` and opening Studio.
- Verify the selected Google/YouTube account visibly in the browser before any write. Channel creation or saving real settings requires owner confirmation at the time of the action.
