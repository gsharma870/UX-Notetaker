"""
utils.py — Pure-logic helpers for UX Research Notetaker.
No Streamlit imports here; all functions are independently testable.
"""

import csv
import io
import re
from datetime import datetime
from pathlib import Path


# ---------------------------------------------------------------------------
# Guide text extraction
# ---------------------------------------------------------------------------

def extract_text_from_file(file_bytes: bytes, filename: str) -> list[str]:
    """
    Extract lines of text from a PDF, DOCX, or TXT moderator guide.
    Returns a list of non-empty stripped strings (one per logical line).
    """
    ext = Path(filename).suffix.lower()
    if ext == ".pdf":
        return _extract_from_pdf(file_bytes)
    elif ext == ".docx":
        return _extract_from_docx(file_bytes)
    else:
        # Treat as plain text
        text = file_bytes.decode("utf-8", errors="replace")
        return [line.strip() for line in text.splitlines() if line.strip()]


def _extract_from_pdf(file_bytes: bytes) -> list[str]:
    import fitz  # PyMuPDF
    doc = fitz.open(stream=file_bytes, filetype="pdf")
    lines = []
    for page in doc:
        lines.extend(page.get_text().splitlines())
    doc.close()
    return [line.strip() for line in lines if line.strip()]


def _extract_from_docx(file_bytes: bytes) -> list[str]:
    import docx
    document = docx.Document(io.BytesIO(file_bytes))
    return [p.text.strip() for p in document.paragraphs if p.text.strip()]


# ---------------------------------------------------------------------------
# Question parsing
# ---------------------------------------------------------------------------

_QUESTION_PATTERN = re.compile(
    r'^(?:Question\s+|Q\s*)?(\d+)[.):\s]\s*(.+)',
    re.IGNORECASE
)


def parse_questions(lines: list[str]) -> list[dict]:
    """
    Parse numbered questions from a list of text lines.
    Handles formats: '1. Text', '1) Text', '1: Text', 'Q1. Text', 'Question 1: Text'.
    Skips sub-questions like '1.1 Follow-up'.
    Returns sorted list of dicts: [{"num": int, "text": str}, ...].
    """
    results = []
    seen = set()

    for line in lines:
        # Skip sub-questions (e.g., "1.1", "2.3")
        if re.match(r'^\d+\.\d', line):
            continue
        m = _QUESTION_PATTERN.match(line)
        if not m:
            continue
        num = int(m.group(1))
        text = m.group(2).strip()
        # Minimum length guard to avoid accidental matches like "The answer is 3."
        if len(text) < 10:
            continue
        if num not in seen:
            seen.add(num)
            results.append({"num": num, "text": text})

    return sorted(results, key=lambda x: x["num"])


# ---------------------------------------------------------------------------
# Filename helpers
# ---------------------------------------------------------------------------

def sanitize_filename(text: str, max_len: int = 40) -> str:
    """Strip punctuation and replace spaces with underscores for safe filenames."""
    clean = re.sub(r"[^\w\s]", "", text)
    clean = re.sub(r"\s+", "_", clean.strip())
    return clean[:max_len]


def make_audio_filename(participant_id: str, q_num: int, q_text: str) -> str:
    """Build a descriptive WAV filename, e.g. 'P01_Q1_Tell_me_about_yourself.wav'."""
    slug = sanitize_filename(q_text, max_len=40)
    return f"{participant_id}_Q{q_num}_{slug}.wav"


# ---------------------------------------------------------------------------
# Audio saving
# ---------------------------------------------------------------------------

def save_audio_to_wav(audio_bytes: bytes, output_path: str) -> None:
    """
    Convert browser-recorded webm/ogg bytes to WAV and save to output_path.
    Requires ffmpeg on system PATH.
    Raises RuntimeError with a helpful message if ffmpeg is missing.
    """
    try:
        from pydub import AudioSegment
        audio = AudioSegment.from_file(io.BytesIO(audio_bytes))
        audio.export(output_path, format="wav")
    except Exception as e:
        msg = str(e)
        if "ffmpeg" in msg.lower() or "avconv" in msg.lower():
            raise RuntimeError(
                "ffmpeg not found. Install it with: winget install Gyan.FFmpeg  "
                "then restart your terminal before running the app."
            ) from e
        raise


# ---------------------------------------------------------------------------
# Transcription
# ---------------------------------------------------------------------------

def transcribe_audio(wav_path: str, model_size: str = "base") -> str:
    """
    Transcribe a WAV file.
    Primary: openai-whisper (local, free, no API key).
    Fallback: SpeechRecognition + Google free Web Speech API (requires internet).
    Returns the transcript string, or an error message prefixed with '['.
    """
    try:
        import whisper
        model = _load_whisper(model_size)
        result = model.transcribe(wav_path)
        return result["text"].strip()
    except ImportError:
        return _transcribe_with_speechrecognition(wav_path)
    except Exception as e:
        return f"[Transcription error: {e}]"


# Module-level cache for the Whisper model (avoids reloading on each call).
# Streamlit's @st.cache_resource handles the app-level cache in app.py;
# this dict is a safeguard when transcribe_audio is called outside Streamlit.
_whisper_cache: dict = {}


def _load_whisper(model_size: str):
    import whisper
    if model_size not in _whisper_cache:
        _whisper_cache[model_size] = whisper.load_model(model_size)
    return _whisper_cache[model_size]


def _transcribe_with_speechrecognition(wav_path: str) -> str:
    try:
        import speech_recognition as sr
        r = sr.Recognizer()
        with sr.AudioFile(wav_path) as source:
            audio = r.record(source)
        return r.recognize_google(audio)
    except ImportError:
        return "[Transcription unavailable: install openai-whisper or SpeechRecognition]"
    except Exception as e:
        error_name = type(e).__name__
        if "UnknownValue" in error_name:
            return "[Could not understand audio]"
        return f"[Google Speech API error: {e}]"


def check_whisper_available() -> bool:
    """Return True if openai-whisper is importable."""
    try:
        import whisper  # noqa: F401
        return True
    except ImportError:
        return False


def check_speechrecognition_available() -> bool:
    """Return True if SpeechRecognition is importable."""
    try:
        import speech_recognition  # noqa: F401
        return True
    except ImportError:
        return False


# ---------------------------------------------------------------------------
# CSV management
# ---------------------------------------------------------------------------

def build_csv_headers(questions: list[dict]) -> list[str]:
    """
    Build the full list of CSV column names for a given question set.
    Format: participant_id, session_date, session_time, Q1_transcript,
            Q1_notes, Q1_audio_file, Q2_transcript, ...
    """
    base = ["participant_id", "session_date", "session_time"]
    for q in questions:
        n = q["num"]
        base += [f"Q{n}_transcript", f"Q{n}_notes", f"Q{n}_audio_file"]
    return base


def build_csv_row(
    participant_id: str,
    session_date: str,
    session_time: str,
    questions: list[dict],
    transcripts: dict,
    notes: dict,
    audio_filenames: dict,
) -> dict:
    """Assemble a dict suitable for csv.DictWriter from session data."""
    row = {
        "participant_id": participant_id,
        "session_date": session_date,
        "session_time": session_time,
    }
    for q in questions:
        n = q["num"]
        row[f"Q{n}_transcript"] = transcripts.get(n, "")
        row[f"Q{n}_notes"] = notes.get(n, "")
        row[f"Q{n}_audio_file"] = audio_filenames.get(n, "")
    return row


def append_session_to_csv(
    csv_path: Path,
    questions: list[dict],
    row: dict,
) -> Path:
    """
    Append a participant row to the study CSV.
    Creates the file with headers if it doesn't exist.
    If the file exists but has different headers (guide changed),
    saves to a new versioned file rather than overwriting.
    Returns the Path actually written to.
    """
    new_headers = build_csv_headers(questions)

    if csv_path.exists():
        with open(csv_path, "r", encoding="utf-8", newline="") as f:
            reader = csv.reader(f)
            existing_headers = next(reader, [])
        if existing_headers and existing_headers != new_headers:
            # Guide changed — version the file
            stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            csv_path = csv_path.with_stem(csv_path.stem + f"_{stamp}")
            # Write fresh with new headers
            with open(csv_path, "w", newline="", encoding="utf-8") as f:
                writer = csv.DictWriter(f, fieldnames=new_headers, extrasaction="ignore")
                writer.writeheader()
                writer.writerow(row)
            return csv_path

    file_exists = csv_path.exists()
    with open(csv_path, "a", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=new_headers, extrasaction="ignore")
        if not file_exists:
            writer.writeheader()
        writer.writerow(row)
    return csv_path


def get_csv_download_bytes(csv_path: Path) -> bytes:
    """Return the raw bytes of the CSV file, or empty bytes if it doesn't exist."""
    if csv_path and csv_path.exists():
        return csv_path.read_bytes()
    return b""
