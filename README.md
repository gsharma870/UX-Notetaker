# UX Research Notetaker

A Streamlit web app that assists UX research moderators by turning a moderator guide into a guided, step-by-step session. It records audio per question, auto-transcribes using free local AI, and exports a structured CSV ready for analysis.

---

## Features

- **Upload a moderator guide** — PDF, DOCX, or plain text with numbered questions
- **Click-through navigator** — questions are parsed automatically and presented one at a time with Prev / Next controls
- **Per-question audio recording** — browser-based recording tied to each question; audio saved locally as a descriptive WAV file (e.g. `P01_Q3_How_do_you_currently_manage.wav`)
- **Auto-transcription** — uses [OpenAI Whisper](https://github.com/openai/whisper) locally (free, no API key); falls back to Google's free Web Speech API if Whisper is not installed
- **Editable transcripts** — auto-generated transcripts can be corrected directly in the app
- **Moderator notes** — freeform text field per question for live observations
- **CSV export** — one file per study; participants as rows, questions as columns (`Q1_transcript`, `Q1_notes`, `Q1_audio_file`, ...)
- **Multi-participant sessions** — start a fresh session per participant; all data appends to the same CSV

---

## Prerequisites

### 1. Python
Python 3.9 or later is required. Download from [python.org](https://www.python.org/downloads/).

### 2. ffmpeg (required for audio saving and transcription)

ffmpeg must be installed and available on your system PATH before running the app.

**Windows:**
```bash
winget install Gyan.FFmpeg
```
Then **restart your terminal** so the PATH change takes effect. Verify with:
```bash
ffmpeg -version
```

**macOS:**
```bash
brew install ffmpeg
```

**Linux (Debian/Ubuntu):**
```bash
sudo apt install ffmpeg
```

---

## Installation

```bash
# 1. Clone the repository
git clone https://github.com/your-username/ux-notetaker.git
cd ux-notetaker

# 2. (Recommended) Create a virtual environment
python -m venv .venv

# Windows
.venv\Scripts\activate

# macOS / Linux
source .venv/bin/activate

# 3. Install dependencies
pip install -r requirements.txt
```

> **Note:** `requirements.txt` includes PyTorch and OpenAI Whisper, which total around 800 MB. If you only want the lightweight Google Speech API fallback, you can omit `openai-whisper` and `torch` from the install — the app will detect this and switch automatically.

---

## Running the App

```bash
streamlit run app.py
```

The app opens in your browser at `http://localhost:8501`.

---

## Usage

### Step 1 — Set up the study
1. Enter a **Study Name** in the sidebar (used as the output folder name)
2. Enter a **Participant ID** (e.g. `P01`)

### Step 2 — Upload a moderator guide
Upload a PDF, DOCX, or TXT file. The app extracts all numbered questions automatically.

Supported question formats:
```
1. Tell me about yourself.
1) How do you currently manage tasks?
Q1: Walk me through a typical day.
Question 1: What frustrates you most about this process?
```

### Step 3 — Start a session
Click **Start New Participant Session** in the sidebar. This clears any previous recordings and activates the question navigator.

### Step 4 — Record and take notes
- Navigate through questions with the **Prev / Next** buttons or the **All Questions Overview** panel
- Click the microphone widget to record audio for the current question; recording stops when you click again
- The audio is saved automatically and transcription starts immediately
- Edit the transcript if needed and add typed notes in the **Moderator Notes** field

### Step 5 — Save and export
- Click **Save Session to CSV** when finished with a participant
- Repeat Steps 2–5 for each participant (each session appends a new row)
- Click **Download CSV** to export the full dataset

---

## Output Structure

```
sessions/
└── My_Study_Name/
    ├── transcripts.csv          ← one row per participant, one column group per question
    └── audio/
        ├── P01_Q1_Tell_me_about_yourself.wav
        ├── P01_Q2_How_do_you_manage_tasks.wav
        ├── P02_Q1_Tell_me_about_yourself.wav
        └── ...
```

### CSV format

| participant_id | session_date | session_time | Q1_transcript | Q1_notes | Q1_audio_file | Q2_transcript | ... |
|---|---|---|---|---|---|---|---|
| P01 | 2026-03-13 | 10:32:00 | "I usually start by..." | "Hesitated here" | P01_Q1_Tell_me.wav | ... | ... |
| P02 | 2026-03-13 | 14:05:00 | "Honestly I don't..." | "" | P02_Q1_Tell_me.wav | ... | ... |

---

## Transcription Options

| Engine | Quality | Internet required | Install size |
|---|---|---|---|
| OpenAI Whisper `base` (default) | High | No (runs locally) | ~800 MB (PyTorch + model) |
| OpenAI Whisper `tiny` | Medium | No | ~800 MB (PyTorch + smaller model) |
| OpenAI Whisper `small` | Higher | No | ~800 MB (PyTorch + larger model) |
| Google Web Speech API (fallback) | Medium | Yes | Minimal |

The Whisper model is downloaded once (~74 MB for `base`) to `~/.cache/whisper/` on first use, then loaded from disk on subsequent runs.

---

## Project Structure

```
ux-notetaker/
├── app.py              # Main Streamlit application
├── utils.py            # Helper functions (parsing, audio, transcription, CSV)
├── requirements.txt    # Python dependencies
├── README.md           # This file
└── sessions/           # Created automatically at runtime
```

---

## Troubleshooting

**"ffmpeg not found" error**
Install ffmpeg and restart your terminal. See the Prerequisites section above.

**No questions found after uploading guide**
Make sure questions are numbered (e.g. `1.`, `1)`, `Q1:`). The parser requires at least 10 characters after the number to avoid false matches.

**Transcription is slow**
Whisper runs on CPU by default. The `base` model takes roughly 10–30 seconds per recording on a typical laptop. Switch to `tiny` in the sidebar for faster (less accurate) transcription, or install CUDA-enabled PyTorch if you have a compatible GPU.

**Whisper not installed / transcription falls back to Google**
Run `pip install openai-whisper torch`. If you are on a slow connection or disk-constrained, the Google fallback works well enough for note-taking purposes.

**CSV column mismatch (guide was re-uploaded with different questions)**
The app detects this and automatically saves to a new timestamped CSV (e.g. `transcripts_20260313_143200.csv`) to avoid corrupting existing data.

---

## License

MIT
