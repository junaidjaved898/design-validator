# Design Validator

Post a Figma link in your private `design-validator` Slack group and the bot checks the
design and replies in a thread:

- **Design system** - components not from your library, detached components, hardcoded colours, unstyled text
- **Flow** - missing screens and states, dead ends, broken prototype links
- **Known user pain points** - anything on your "UX memory" list
- **Competitor benchmark** - advisory comparison
- **Accessibility** - obvious contrast / tap target / text size problems

The bot reacts 👀 while working, then ❌ (blockers), ⚠️ (warnings) or ✅ (passed).

## Setup (about 20 minutes)

### 1. Slack app
1. Go to https://api.slack.com/apps -> **Create New App** -> **From a manifest** -> paste `slack_manifest.yaml`.
2. **Install to Workspace**. Copy the **Bot User OAuth Token** (`xoxb-...`) -> `SLACK_BOT_TOKEN`.
3. **Basic Information -> App-Level Tokens** -> generate one with scope `connections:write` -> `SLACK_APP_TOKEN` (`xapp-...`).
4. In your private group, type `/invite @Design Validator`. The bot only sees groups it is invited to.

### 2. Figma
1. Create a Figma account for the bot (or use yours) that can view the design files and the library.
2. **Settings -> Security -> Personal access tokens** -> create one with read access to file content and library content -> `FIGMA_TOKEN`.
3. Open your design system library file. Copy the key from its URL (`figma.com/design/<KEY>/...`) -> `FIGMA_LIBRARY_FILE_KEYS`.

### 3. Claude
Create an API key at https://console.anthropic.com -> `ANTHROPIC_API_KEY`.

### 4. Run
```bash
cp .env.example .env      # fill in the values
pip install -r requirements.txt
python app.py
```
It uses Slack Socket Mode, so no public URL is needed. It must stay running, so for the
team put it on any small always-on host (Railway, Render, Fly, a VM) using the `Dockerfile`.

## Make it yours: edit `rules/`
These plain-text files are what the bot checks against. They ship as templates, and
the bot skips a check while its file is still a template.

| File | What to put in it |
|---|---|
| `0-design-system.md` | Rules the automatic check can't know (one primary button per screen, ...) |
| `1-flow-specs.md` | Each flow's steps and required states |
| `2-ux-memory.md` | Things users disliked, with evidence |
| `3-competitors.md` | Notes on competitor flows |

Restart the bot after editing.

## How to use
- Link a **page, section or frame**. With a page or section, every frame inside is checked (first 12 by default; `MAX_SCREENS`).
- Add context in the same message, e.g. "Checkout v2, guest flow" so the bot picks the right flow spec.
- The bot ignores thread replies, so you can discuss the report in the thread.

## Tests
```bash
python -m pytest tests
```
