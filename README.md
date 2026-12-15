# MoneyStories AI

A free, local-first YouTube Shorts automation studio for **Hindi Business & Money Stories** (`9:16` vertical MP4, synchronized Devanagari captions, Piper Hindi TTS, local Ollama AI, SQLite persistence, manual review gate, and OAuth 2.0 YouTube upload).

---

## Key Features

- **100% Free & Local-First Stack**: No paid APIs or subscriptions required. Runs smoothly on **8 GB RAM** by unloading Ollama before Piper + FFmpeg rendering.
- **8-Category Business Story Research**: Rotates across *Billionaire stories*, *Company success stories*, *Business failures*, *Startup stories*, *Financial mysteries*, *Money lessons*, *Brand histories*, and *Business strategies* using Wikipedia & Google News RSS, while flagging unverified numeric claims.
- **Hindi AI Scriptwriting**: Generates 35–60s conversational Hindi scripts with hooks, scene breakdowns, visual queries, on-screen text cards, and source references.
- **Local Hindi Narration (Piper TTS)**: Scene-timed audio synthesis with exact millisecond alignment, speaking-speed control, and voice license verification (`hi_IN-rohan-medium`, `hi_IN-pratham-medium`, `hi_IN-priyamvada-medium`).
- **Professional 9:16 FFmpeg Production**: `1080×1920 @ 30 FPS` MP4 videos featuring stock clips/photos (Pexels/Pixabay/Wikimedia Commons) or animated dark-finance editorial motion graphics, Ken Burns motion, smooth `xfade` transitions, reading progress bar, ducked CC0 background music, transition SFX, and HarfBuzz-shaped ASS/SRT captions with keyword highlighting.
- **Mandatory Human Review Gate**: Every Short lands in `output/pending/` for preview, title/description/script editing, voice/video regeneration, and explicit **Approve / Reject / Delete** actions. Nothing is ever published automatically.
- **YouTube Data API v3 Integration**: OAuth 2.0 channel connection (never asks for passwords), Private upload default, optional `publishAt` scheduling, final confirmation check, plus a Manual YouTube Studio export fallback.

---

## Project Structure

```text
D:\MoneyStoriesAI\
├── app.py                  # Streamlit dashboard entrypoint
├── config.py               # Paths, executable discovery, voice catalog & defaults
├── start.bat               # One-click dashboard launcher
├── requirements.txt        # Python dependencies
├── .env.example            # Environment configuration template
├── database\
│   ├── db.py               # SQLite WAL persistence & duplicate prevention
│   └── models.py           # Typed data structures
├── engine\
│   ├── llm.py              # Memory-safe Ollama API client
│   ├── research.py         # Public web research & fact verification
│   ├── scriptwriter.py     # Hindi Shorts script generator
│   ├── voice.py            # Piper TTS synthesis & license checks
│   ├── subtitles.py        # Synchronized HarfBuzz ASS & SRT captions
│   ├── assets_manager.py   # Pexels/Pixabay/Wikimedia + editorial cards + CC0 BGM
│   ├── video_editor.py     # FFmpeg 1080x1920 compositor
│   ├── workflow.py         # Review, edit, regenerate, approve/reject/delete actions
│   ├── youtube.py          # YouTube OAuth 2.0 uploader & Studio export
│   └── scheduler.py        # Daily 3-Short pipeline & Windows Task Scheduler helper
├── dashboard\              # 10 Streamlit pages + dark/light theme
├── assets\                 # Fonts, CC0 music, SFX, backgrounds
├── models\piper\           # Downloaded Piper ONNX voice models
├── output\                 # research, scripts, audio, pending, approved, rejected, published
└── tests\                  # Automated pytest suite
```

---

## Windows Installation & Setup

### 1. Python Virtual Environment
```cmd
cd /d D:\MoneyStoriesAI
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
```

### 2. FFmpeg Setup
Install FFmpeg via WinGet (already includes `libass`, `libharfbuzz`, `libx264`):
```powershell
winget install -e --id Gyan.FFmpeg
```
Or download a static build from `https://www.gyan.dev/ffmpeg/builds/` and place `ffmpeg.exe` & `ffprobe.exe` in `D:\MoneyStoriesAI\bin\` or set `FFMPEG_PATH` in `.env`.

### 3. Local AI Model Setup (Ollama)
Install Ollama from `https://ollama.com/download/windows` or via WinGet:
```powershell
winget install -e --id Ollama.Ollama
```
Start Ollama and pull the lightweight Hindi-capable 8 GB RAM-friendly model (`gemma3:4b` is recommended for fluent Hindi, or `qwen2.5:3b` as a compact alternative):
```powershell
ollama pull gemma3:4b
```
*(Alternative: `ollama pull qwen2.5:3b` and update `OLLAMA_MODEL` in `.env` or Settings.)*

### 4. Piper Hindi Voice & License Verification
Piper TTS (`piper-tts`) is installed inside `.venv`. Models download automatically into `D:\MoneyStoriesAI\models\piper\` on first use or from **Settings → Hindi Voice**.

**Commercial License Notes:**
- `hi_IN-rohan-medium`: Derived from IIT Madras IndicTTS (*check `https://www.iitm.ac.in/donlab/indictts/downloads/license.pdf` before commercial monetization*).
- `hi_IN-pratham-medium` & `hi_IN-priyamvada-medium`: Trained on AI4Bharat IndicNLP under **CC BY-NC-SA 4.0 (Non-Commercial)**. Use for local testing/drafts only unless you obtain commercial clearance.

### 5. Optional Free Stock Media Keys
Get free API keys from [Pexels API](https://www.pexels.com/api/) and [Pixabay API](https://pixabay.com/api/docs/) and paste them in `.env` or **Settings**. Without keys, MoneyStories AI uses Wikimedia Commons + local editorial motion graphics automatically.

### 6. Connecting Your YouTube Channel (OAuth 2.0)
1. Open [Google Cloud Console](https://console.cloud.google.com/), create a project, and enable **YouTube Data API v3**.
2. Go to **OAuth consent screen** → External (add your Google account as a Test User while in testing mode).
3. Go to **Credentials → Create Credentials → OAuth client ID → Desktop app**.
4. Download the JSON file and save it as `D:\MoneyStoriesAI\config\client_secrets.json` (or upload it directly inside **Settings → YouTube Channel Connection**).
5. Click **Connect YouTube Channel** in Settings and approve permissions in your browser. **Never share or enter your password in the app.**

---

## Running MoneyStories AI

Double-click `D:\MoneyStoriesAI\start.bat`, or run in Command Prompt:
```cmd
cd /d D:\MoneyStoriesAI
.venv\Scripts\activate
streamlit run app.py
```

### Daily 3-Short Automation (CLI / Windows Task Scheduler)
Run manually:
```cmd
cd /d D:\MoneyStoriesAI
.venv\Scripts\python.exe -m engine.scheduler --run-daily --count 3
```
Or configure daily scheduling inside **Settings → Windows Task Scheduler**.
