---
name: yyh-gamebanana-publish
description: End-to-end battle-tested playbook to package, stage, upload via built-in browser subagent, and live-verify YYH-AI Stage Mods (.yyhstage), Character Mods (.yyhchar), and HD Packs (.yyhpack) on GameBanana (Yu Yu Hakusho: Makyo Toitsusen, Game ID 26581) without hitting upload/form/API pitfalls. Use whenever publishing, updating, or verifying a Mod on GameBanana.
---

# YYH-AI → GameBanana Mod Publishing Playbook

Use this skill whenever the user wants to publish or verify a **Stage Mod (`.yyhstage`)**, **Character Mod (`.yyhchar`)**, or **HD Pack (`.yyhpack`)** on **GameBanana** for *Yu Yu Hakusho: Makyo Toitsusen* (`https://gamebanana.com/games/26581`).

---

## 0. Hard Facts & Tool Choice (Do NOT Waste Time on Dead Ends)

1. **No Public Submission API**: GameBanana `apiv11` is **read-only** for Mods (`/apiv11/Game/26581/Subfeed`, `/apiv11/Mod/<id>/ProfilePage`). Creating/uploading a new Mod MUST go through the authenticated Web form: `https://gamebanana.com/mods/add?game=26581`.
2. **Use ONLY the built-in `browser` subagent (`Model: "flash"`)**:
   - **NEVER use `chrome-devtools` MCP `upload_file`** for GameBanana uploads — MCP security restrictions block local files outside its allowed roots and waste turns.
   - **NEVER probe or submit GameBanana via `curl` / Python HTTP scripts**.
   - **NEVER bypass login or CAPTCHA / Turnstile**: if login or human verification appears, pause and ask the user to complete it in the visible browser tab, then resume the **same** subagent via `send_message`.
3. **Avoid Stuck / Duplicate Tabs**:
   - Use **one single `browser` subagent** to upload Mods **sequentially in the same tab** (`send_message` for Mod #2, #3...). Do NOT spawn parallel browser subagents for multiple uploads on the same site.
   - If the built-in webview hangs with `OP_TIMEOUT` on an old tab, ask the user to reload the tab (or open a fresh logged-in GameBanana tab) before continuing.

---

## 1. Packaging & Naming Rules (100% Compatible with YYH-AI 1-Click Install)

GameBanana rejects unknown custom extensions (`.yyhstage`, `.yyhchar`, `.yyhpack`), whereas YYH-AI's [`scripts/mod_subscriptions.py`](../../../scripts/mod_subscriptions.py) inspects `.zip` contents automatically and enforces strict security allowlists.

### Archive Rules
- **Wrap / copy as `.zip`**:
  - `.yyhstage` and `.yyhchar` are already valid ZIP archives (containing `stage.json` / `character.json` at root). Copy/rename to `.zip` (or wrap a single `.yyhstage`/`.yyhchar` inside a `.zip`).
  - HD Packs: standard `.zip` containing `stages/`, `portraits/`, or `fighters/*_l4_meta.bin` (plus `pack.json`).
- **Zero Forbidden Files**: NEVER include executables/scripts (`.exe`, `.dll`, `.bat`, `.py`, `.js`, `.sh`) or copyrighted ROM images (`.gen`, `.smd`, `.rom`, `.iso`, `.bin` ROM dumps). Verify locally before uploading:
  ```powershell
  C:\Python312\python.exe -c "from pathlib import Path; from scripts.mod_subscriptions import inspect_local_mod_archive; print(inspect_local_mod_archive(Path(r'<zip_path>'))[0])"
  ```
  Must return `'stage_mod'`, `'char_mod'`, or `'hd_pack'` with zero errors.

### Naming Rules (Guarantees Accurate Card Badge & "Installed" Matching)
Because GameBanana Game `26581` currently lists **`Texture Packs`** as its Mod Category, `scripts/mod_subscriptions.py`'s `_infer_kind_from_text()` inspects `f"{title} {category}"` + `filename`:
- **Stage Mod**:
  - Title: `[Stage Mod] <English Name>` (<= 65 chars)
  - Zip filename: `yyh-stage-<stage_id>-v1.zip` (e.g. `yyh-stage-cyber-rooftop-v1.zip`)
- **Character Mod**:
  - Title: `[Char Mod] <English Name>`
  - Zip filename: **include `yyhchar` in filename**, e.g. `yyh-char-<char_id>-yyhchar-v1.zip` (critical so `kind` resolves to `char_mod` even when GameBanana Category is `Texture Packs`!)
- **HD Pack**:
  - Title: `HD-2D Pack ...`
  - Zip filename: `yyh-hd-<pack_id>-v<ver>.zip`

### Screenshots & Copy Preparation (CRITICAL — Prevents R.37 & R.34 Softhold!)
- **R.37 Mandatory Real In-Game Screenshots**:
  - **NEVER upload standalone background art, panoramas, or sprite sheets alone** — GameBanana Super Moderators will immediately `softhold` the Mod under `R.37: Submission Section Violation` (`provide in-game screenshots showcasing the mod`).
  - Prepare **2 real in-game combat PNGs** showing fighters + HP/Spirit HUD + active mod visuals (saved under `release_build/external_mods/gamebanana_<batch>/`, which is `.gitignore`d):
    1. Primary screenshot: in-game 1v1 combat with L4 HD-2D fighters + HUD + weather/VFX.
    2. Secondary screenshot: in-game 1v1 combat with original 1994 Mega Drive sprites + HUD (proves standalone compatibility).
  - **Stage Mod Headless Capture Tip (Windows C-Path Gotcha)**: Use `stage_studio.project_io.launch_stage_playtest(pid, inspector=False, stack_hd_packs=True/False, headless=True, headless_frames=415, headless_shot_out=tmp_ascii_path)`. **ALWAYS pass a pure-ASCII temp path (`tempfile.gettempdir()`) to `headless_shot_out`**, then copy the PNG into the Chinese workspace directory — `yyh_hd.dll`'s C `fopen()` silently fails on non-ASCII Windows paths!
- **R.34 Mandatory AI Tool Disclosure & Links**:
  - Whenever ANY AI Usage radio button is selected under Development, GameBanana's `R.34: AI Generated Content Policy` (`https://gamebanana.com/wikis/2175`) strictly requires **naming the specific AI tool(s) used AND providing clickable links** (checking AI Usage radios alone triggers an automatic `softhold`!).
  - Prepare **Subtitle** (`<= 100` chars) and **HTML Body** (`<h3>`, `<p>`, `<ul>`, `<li>`, `<b>`, `<i>`, `<a href="...">` — no raw Markdown, no unescaped `&`) including an explicit **`<h3>AI Tools &amp; Software Credits (R.34 Disclosure)</h3>`** section with links to every AI tool/service used (e.g. `https://gemini.google.com`, `https://github.com/hellojiaru/yyh-ai`).

---

## 2. File Staging Rule (CRITICAL — Prevents Empty Uploads!)

The built-in `browser` subagent is sandboxed and can **ONLY** attach files placed in:
```text
<Artifact Directory Path>/browser_sandbox/uploads/<single_segment_filename>
```
**CRITICAL GOTCHAS**:
1. `browser_sandbox/uploads/` is **automatically wiped** after every subagent turn exit or cross-domain navigation!
2. Therefore:
   - Copy **Mod #1's** PNGs + ZIP into `browser_sandbox/uploads/` right before `invoke_subagent`.
   - When uploading **Mod #2** via `send_message`, **re-copy Mod #2's** PNGs + ZIP into `browser_sandbox/uploads/` immediately BEFORE calling `send_message`!
3. Pass ONLY bare filenames (e.g. `'cyber_rooftop_preview_1280x720.png'`, `'yyh-stage-neo-tokyo-cyberpunk-rooftop-v1.zip'`) in the subagent prompt — never absolute Windows paths.

---

## 3. Exact GameBanana `/mods/add` Form Walkthrough (All 5 Gotchas)

Include these exact instructions verbatim in the `browser` subagent prompt so it succeeds on the first pass:

1. **Open Form**: Navigate to `https://gamebanana.com/mods/add?game=26581`. If redirected to login or not signed in, stop immediately and ask the user to log in.
2. **Main Tab**:
   - Fill **Mod Title** and **Subtitle**.
   - **GOTCHA #1 — `?game=26581` does NOT pre-select the game!**
     - Click the **Game** `"Select..."` dropdown.
     - Click the `Find game` search input, clear it with `Control+a` + `Backspace`, and type via **real keyboard events** (`page.keyboard.type('Yu Yu', { delay: 50 })` — do NOT rely solely on `.fill()`, which may not trigger GameBanana's live filter!).
     - Click the exact item **`Yu Yu Hakusho: Makyo Toitsusen`**.
   - **GOTCHA #2 — Mod Category appears dynamically after selecting Game**:
     - Wait for **Mod Category** dropdown to appear, open it, and select **`Texture Packs`** (or a dedicated Stages/Characters category if GameBanana adds one later).
   - **GOTCHA #3 — Body Rich-Text Editor**:
     - Click the editor toolbar **`Source`** button to switch to HTML mode, fill the clean HTML into the visible source `<textarea>`, then click **`WYSIWYG`** to confirm rendered preview.
3. **Ownership Tab** (all required — **R.34 Credit Gotcha**):
   - `Is this a port?` → select **`No, this Mod is original...`**
   - `Did you create this Mod?` → select **`Yes`**
   - **Key Authors**: fill Author name (e.g. `hellojiaru`) and Role (e.g. `Stage Direction, VDP Alignment, Shaders & BGM` / `Character Design & Scripting`).
   - **AI Tools Used Credit Group (MANDATORY if any AI Usage is checked)**: Add a second Credit Group named **`AI Tools Used`** containing the exact AI software/service (e.g., Author: `Google Gemini / Imagen`, Role: `AI-assisted base art & shader/script assistance (https://gemini.google.com)`, **Offsite Author URL**: `https://gemini.google.com`). Without this credit + link, moderators immediately apply `R.34` softhold!
4. **Media Tab** (**GOTCHA #4 — Separate File Choosers + In-Game Captions + Wait for `Upload complete`**):
   - **Screenshots** (`Select files` button #1): trigger `Promise.all([page.waitForEvent('filechooser'), btn.click()])` → `fc.setFiles(['<ingame_1.png>', '<ingame_2.png>'])`. Do NOT trigger the Files chooser in the same script turn (user permission dialog may pause on first upload). Wait for `Upload complete` inside the `Screenshots` group and set concise captions explaining what each real in-game screenshot shows.
   - **Files** (`Select files` button #2): trigger `waitForEvent('filechooser')` + click → `fc.setFiles(['<mod.zip>'])`.
   - **MANDATORY WAIT**: Poll/wait until the `Files` group visibly displays **`Upload complete`** AND the `.zip` filename before switching tabs (11–50 MB uploads can take 15–45 s).
5. **Development Tab** (**GOTCHA #5 — All 5 AI Usage Radios Required**):
   - Explicitly `.check()` **all 5 AI Usage** radio groups truthfully (none may remain unchecked, or Submit fails silently).
   - Fill **Version** (e.g. `1.0`) and double-check the input value persisted.
6. **Submit**:
   - Scroll to and click **`Submit`**.
   - Wait for redirect off `/mods/add` to `https://gamebanana.com/mods/<NEW_ID>`.
   - If validation errors appear, read the exact error banner and fix; if CAPTCHA/Turnstile appears, pause and ask the user to click it in the visible tab.
   - On the live published page, verify Title, Category, Screenshots, and Download filename are visible, and return the final URL `https://gamebanana.com/mods/<NEW_ID>`.

---

## 4. Mandatory Post-Publish CLI Verification (5 Seconds)

Immediately after the browser subagent reports `https://gamebanana.com/mods/<NEW_ID>`, verify the ENTIRE live YYH-AI subscription + download + MD5 + security pipeline locally:

```powershell
C:\Python312\python.exe -c "
from scripts.mod_subscriptions import fetch_subscription_feed, download_and_inspect_mod_archive
feed = fetch_subscription_feed('https://gamebanana.com/games/26581')
print('Total live items:', len(feed['items']))
for it in feed['items']:
    print(it['uid'], '|', it['kind'], '|', it['version'], '|', it['filename'], '|', it['download_url'], '| md5:', it['md5'])
target = next(it for it in feed['items'] if it['uid'] == 'gb_mod_<NEW_ID>')
tmp, kind, _ = download_and_inspect_mod_archive(target['download_url'], expected_md5=target['md5'])
print('LIVE DOWNLOAD & INSPECT OK -> kind =', kind, 'bytes =', tmp.stat().st_size)
tmp.unlink(missing_ok=True)
"
```

### Verification Pass Criteria
- [ ] `gb_mod_<NEW_ID>` appears in `fetch_subscription_feed('https://gamebanana.com/games/26581')`.
- [ ] `kind` matches expected (`stage_mod` / `char_mod` / `hd_pack`).
- [ ] Live download from `https://gamebanana.com/dl/<file_id>` succeeds with **exact MD5 match** and passes archive security scan (`FORBIDDEN_EXTS` / `ROM_FORBIDDEN_EXTS` / Zip-Slip).
- [ ] If the same Mod is already installed locally, confirm the Launcher's **社区订阅 (GameBanana)** tab recognizes it as **`✓ 已安装`** (via `sub_installed` record or slug/token fallback in `electron_client/renderer/app.js`).

---

## 5. Diagnosing & Recovering from a GameBanana `softhold` (Withheld Mod)

If a previously live Mod suddenly vanishes from `fetch_subscription_feed('https://gamebanana.com/games/26581')`, check its withhold notice immediately with a cache-busted API query (`?_cb=<unix_ts>` — GameBanana CDN caches `ProfilePage` otherwise!):

```powershell
C:\Python312\python.exe -c "import json, time; from scripts.mod_subscriptions import _http_get_json; d=_http_get_json(f'https://gamebanana.com/apiv11/Mod/<MOD_ID>/ProfilePage?_cb={int(time.time())}'); print('withheld:', d.get('_bIsWithheld'), 'trashed:', d.get('_bIsTrashed')); print(json.dumps(d.get('_aWithholdNotice'), ensure_ascii=False, indent=2))"
```

### Recovery Steps (No Need to Re-Upload the `.zip` File!)
1. Read `_aWithholdNotice._sNotes` and `_aWithholdNotice._aRulesViolated` for the moderator's exact requirements.
2. Edit the existing submission at `https://gamebanana.com/mods/edit/<MOD_ID>` via the built-in `browser` subagent and save fixes (do NOT touch the existing `.zip` under Files unless the archive itself was flagged).
3. Navigate directly to **`https://gamebanana.com/mods/admin/withhold/<MOD_ID>`** and click **`Request Review`** (submits `POST /apiv13/Mod/<MOD_ID>/WithholdReview` and logs `Review requested by <user>.`).
4. Confirm `_aWithholdNotice._bIsInReview == True` via cache-busted `apiv11` query. Once the moderator approves the review, `_bIsWithheld` flips back to `False` and the Mod automatically reappears in YYH-AI's Community Subscriptions feed.
