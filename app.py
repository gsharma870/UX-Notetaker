"""
app.py — UX Research Notetaker
Streamlit app for recording, transcribing, and organizing UX study sessions.
"""

import shutil
from datetime import date, datetime
from pathlib import Path

import streamlit as st

from utils import (
    append_session_to_csv,
    build_csv_row,
    check_speechrecognition_available,
    check_whisper_available,
    extract_text_from_file,
    get_csv_download_bytes,
    make_audio_filename,
    parse_questions,
    sanitize_filename,
    save_audio_to_wav,
    transcribe_audio,
)

SESSIONS_DIR = Path("sessions")

# ---------------------------------------------------------------------------
# Page config
# ---------------------------------------------------------------------------

st.set_page_config(
    page_title="UX Research Notetaker",
    page_icon="🎙️",
    layout="wide",
)

# ---------------------------------------------------------------------------
# Session state initialisation
# ---------------------------------------------------------------------------

def init_session_state() -> None:
    defaults = {
        "study_name": "",
        "questions": [],
        "guide_uploaded": False,
        "participant_id": "P01",
        "current_q_index": 0,
        "session_active": False,
        "recordings": {},        # {q_num: bytes}
        "transcripts": {},       # {q_num: str}
        "notes": {},             # {q_num: str}
        "audio_filenames": {},   # {q_num: str filename}
        "transcription_done": {},# {q_num: bool}
        "session_saved": False,
        "whisper_available": False,
        "sr_available": False,
        "ffmpeg_ok": False,
        "csv_path": None,
        "model_size": "base",
        "model_locked": False,   # True after first transcription
    }
    for key, val in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = val


init_session_state()

# ---------------------------------------------------------------------------
# Environment checks (run once per session)
# ---------------------------------------------------------------------------

if "env_checked" not in st.session_state:
    st.session_state.whisper_available = check_whisper_available()
    st.session_state.sr_available = check_speechrecognition_available()
    st.session_state.ffmpeg_ok = shutil.which("ffmpeg") is not None
    st.session_state.env_checked = True

# ---------------------------------------------------------------------------
# Whisper model loader (cached across reruns at process level)
# ---------------------------------------------------------------------------

@st.cache_resource(show_spinner="Loading Whisper model (one-time setup)...")
def load_whisper_model(model_size: str):
    import whisper
    return whisper.load_model(model_size)


# ---------------------------------------------------------------------------
# Helper: reset per-participant data
# ---------------------------------------------------------------------------

def reset_participant_session() -> None:
    """Clear all per-question widgets and data for a fresh participant."""
    for q in st.session_state.questions:
        n = q["num"]
        for prefix in ("transcript_", "notes_", "audio_input_"):
            key = f"{prefix}{n}"
            if key in st.session_state:
                del st.session_state[key]
    st.session_state.recordings = {}
    st.session_state.transcripts = {}
    st.session_state.notes = {}
    st.session_state.audio_filenames = {}
    st.session_state.transcription_done = {}
    st.session_state.current_q_index = 0
    st.session_state.session_saved = False
    st.session_state.session_active = True


# ---------------------------------------------------------------------------
# Helper: save session to CSV
# ---------------------------------------------------------------------------

def save_session() -> None:
    study_slug = sanitize_filename(st.session_state.study_name or "Untitled_Study")
    study_dir = SESSIONS_DIR / study_slug
    study_dir.mkdir(parents=True, exist_ok=True)
    csv_path = study_dir / "transcripts.csv"

    # Sync text_area values from widget keys into session state dicts
    for q in st.session_state.questions:
        n = q["num"]
        tk = f"transcript_{n}"
        nk = f"notes_{n}"
        if tk in st.session_state:
            st.session_state.transcripts[n] = st.session_state[tk]
        if nk in st.session_state:
            st.session_state.notes[n] = st.session_state[nk]

    now = datetime.now()
    row = build_csv_row(
        participant_id=st.session_state.participant_id,
        session_date=str(date.today()),
        session_time=now.strftime("%H:%M:%S"),
        questions=st.session_state.questions,
        transcripts=st.session_state.transcripts,
        notes=st.session_state.notes,
        audio_filenames=st.session_state.audio_filenames,
    )
    actual_path = append_session_to_csv(csv_path, st.session_state.questions, row)
    st.session_state.csv_path = actual_path
    st.session_state.session_saved = True


# ---------------------------------------------------------------------------
# SIDEBAR
# ---------------------------------------------------------------------------

with st.sidebar:
    st.title("Study Setup")

    # --- Environment warnings ---
    if not st.session_state.ffmpeg_ok:
        st.error(
            "**ffmpeg not found.**  \n"
            "Audio saving and transcription require ffmpeg.  \n"
            "Install it:  \n"
            "`winget install Gyan.FFmpeg`  \n"
            "then restart your terminal."
        )

    if not st.session_state.whisper_available:
        if st.session_state.sr_available:
            st.warning(
                "openai-whisper not installed. Using Google Speech API (free, "
                "requires internet). For offline transcription run:  \n"
                "`pip install openai-whisper torch`"
            )
        else:
            st.warning(
                "No transcription engine found. Run:  \n"
                "`pip install openai-whisper torch`"
            )

    st.divider()

    # --- Study info ---
    st.subheader("Study Info")
    study_name_input = st.text_input(
        "Study Name",
        value=st.session_state.study_name,
        placeholder="e.g. Onboarding Flow V2",
    )
    st.session_state.study_name = study_name_input

    participant_id_input = st.text_input(
        "Participant ID",
        value=st.session_state.participant_id,
        placeholder="e.g. P01",
    )
    st.session_state.participant_id = participant_id_input

    st.divider()

    # --- Moderator guide upload ---
    st.subheader("Moderator Guide")
    uploaded_file = st.file_uploader(
        "Upload guide (PDF, DOCX, or TXT)",
        type=["pdf", "docx", "txt"],
        help="The app will extract numbered questions from the file.",
    )

    if uploaded_file is not None:
        file_bytes = uploaded_file.read()
        questions = parse_questions(
            extract_text_from_file(file_bytes, uploaded_file.name)
        )
        if questions:
            if questions != st.session_state.questions:
                # New or changed guide — reset everything
                st.session_state.questions = questions
                st.session_state.guide_uploaded = True
                st.session_state.session_active = False
                reset_participant_session()
                st.session_state.session_active = False  # reset_participant sets True
            st.success(f"Found **{len(questions)}** questions")
        else:
            st.error(
                "No numbered questions found. Make sure questions start with "
                "a number (e.g. '1.', '1)', 'Q1:', 'Question 1:')."
            )

    st.divider()

    # --- Transcription model ---
    if st.session_state.whisper_available:
        st.subheader("Whisper Model")
        if st.session_state.model_locked:
            st.caption(f"Model in use: **{st.session_state.model_size}**")
            if st.button("Change model (clears cache)"):
                st.cache_resource.clear()
                st.session_state.model_locked = False
                st.rerun()
        else:
            chosen_model = st.selectbox(
                "Select model",
                options=["base", "tiny", "small"],
                index=["base", "tiny", "small"].index(st.session_state.model_size),
                help="'base' is recommended (74MB, good accuracy). "
                     "'tiny' is faster but less accurate. 'small' is more accurate but slower.",
            )
            st.session_state.model_size = chosen_model

    st.divider()

    # --- Participant session controls ---
    st.subheader("Session Controls")

    if st.session_state.guide_uploaded:
        if st.button("Start New Participant Session", type="primary"):
            reset_participant_session()
            st.rerun()

        if st.session_state.session_active:
            save_label = "Session Saved!" if st.session_state.session_saved else "Save Session to CSV"
            if st.button(save_label, disabled=st.session_state.session_saved):
                with st.spinner("Saving session..."):
                    save_session()
                st.success(
                    f"Saved session for **{st.session_state.participant_id}**"
                )

            # CSV download
            if st.session_state.csv_path:
                csv_bytes = get_csv_download_bytes(st.session_state.csv_path)
                if csv_bytes:
                    st.download_button(
                        label="Download CSV",
                        data=csv_bytes,
                        file_name=Path(st.session_state.csv_path).name,
                        mime="text/csv",
                    )
    else:
        st.info("Upload a moderator guide above to begin.")


# ---------------------------------------------------------------------------
# MAIN AREA
# ---------------------------------------------------------------------------

st.title("UX Research Notetaker")

if not st.session_state.guide_uploaded:
    st.info("Upload a moderator guide in the sidebar to get started.")
    st.stop()

if not st.session_state.session_active:
    st.info(
        f"Guide loaded — **{len(st.session_state.questions)} questions** found.  \n"
        "Enter a Participant ID in the sidebar and click **Start New Participant Session**."
    )
    # Preview questions
    with st.expander("Preview questions from guide"):
        for q in st.session_state.questions:
            st.write(f"**Q{q['num']}:** {q['text']}")
    st.stop()

questions = st.session_state.questions
total_q = len(questions)
current_idx = st.session_state.current_q_index
current_q = questions[current_idx]
q_num = current_q["num"]

# ---------------------------------------------------------------------------
# Navigation bar
# ---------------------------------------------------------------------------

st.progress((current_idx + 1) / total_q, text=f"Question {current_idx + 1} of {total_q}")

col_prev, col_info, col_next = st.columns([1, 5, 1])

with col_prev:
    if st.button("← Prev", disabled=(current_idx == 0), use_container_width=True):
        st.session_state.current_q_index -= 1
        st.rerun()

with col_info:
    st.markdown(
        f"<p style='text-align:center; color:gray; margin:6px 0'>Participant: "
        f"<strong>{st.session_state.participant_id}</strong> &nbsp;|&nbsp; "
        f"Study: <strong>{st.session_state.study_name or 'Untitled'}</strong></p>",
        unsafe_allow_html=True,
    )

with col_next:
    if st.button("Next →", disabled=(current_idx == total_q - 1), use_container_width=True):
        st.session_state.current_q_index += 1
        st.rerun()

st.divider()

# ---------------------------------------------------------------------------
# Current question panel
# ---------------------------------------------------------------------------

st.subheader(f"Q{q_num}. {current_q['text']}")

col_rec, col_notes = st.columns([3, 2], gap="large")

with col_rec:
    st.markdown("**Audio Recording**")

    audio_data = st.audio_input(
        "Record answer for this question",
        key=f"audio_input_{q_num}",
    )

    if audio_data is not None:
        raw_bytes = audio_data.read()

        # Only process if this is a new recording
        if raw_bytes and raw_bytes != st.session_state.recordings.get(q_num):
            st.session_state.recordings[q_num] = raw_bytes
            st.session_state.transcription_done[q_num] = False

            # Build save path
            study_slug = sanitize_filename(st.session_state.study_name or "Untitled_Study")
            audio_dir = SESSIONS_DIR / study_slug / "audio"
            audio_dir.mkdir(parents=True, exist_ok=True)
            fname = make_audio_filename(
                st.session_state.participant_id, q_num, current_q["text"]
            )
            fpath = audio_dir / fname

            if st.session_state.ffmpeg_ok:
                with st.spinner("Saving audio file..."):
                    try:
                        save_audio_to_wav(raw_bytes, str(fpath))
                        st.session_state.audio_filenames[q_num] = fname
                    except RuntimeError as e:
                        st.error(str(e))

                # Auto-transcribe
                if not st.session_state.transcription_done.get(q_num):
                    transcription_spinner = (
                        "Transcribing with Whisper (may take 10–30s)..."
                        if st.session_state.whisper_available
                        else "Transcribing with Google Speech API..."
                    )
                    with st.spinner(transcription_spinner):
                        try:
                            # Pre-load model so cache_resource handles it
                            if st.session_state.whisper_available:
                                load_whisper_model(st.session_state.model_size)
                                st.session_state.model_locked = True

                            transcript = transcribe_audio(
                                str(fpath),
                                model_size=st.session_state.model_size,
                            )
                        except Exception as e:
                            transcript = f"[Transcription error: {e}]"

                    st.session_state.transcripts[q_num] = transcript
                    st.session_state.transcription_done[q_num] = True

                    # Sync to widget key so text_area reflects new value
                    st.session_state[f"transcript_{q_num}"] = transcript
                    st.rerun()
            else:
                st.warning(
                    "ffmpeg is required to save audio. Install it and restart "
                    "the app. The recording is still shown below for playback."
                )

    # Audio playback (from saved file if available, else from in-memory bytes)
    study_slug = sanitize_filename(st.session_state.study_name or "Untitled_Study")
    audio_dir = SESSIONS_DIR / study_slug / "audio"

    if q_num in st.session_state.audio_filenames:
        saved_path = audio_dir / st.session_state.audio_filenames[q_num]
        if saved_path.exists():
            st.audio(str(saved_path))
            st.caption(f"Saved: `{st.session_state.audio_filenames[q_num]}`")
    elif q_num in st.session_state.recordings:
        # Fallback: play back raw bytes if save failed
        st.audio(st.session_state.recordings[q_num])

    st.markdown("**Transcript** *(auto-generated — edit as needed)*")
    transcript_val = st.session_state.transcripts.get(q_num, "")
    # Use widget key so Streamlit persists value; we also sync back on save
    st.text_area(
        "Transcript",
        value=transcript_val,
        height=220,
        key=f"transcript_{q_num}",
        label_visibility="collapsed",
        placeholder="Transcript will appear here after recording. You can also type manually.",
    )

with col_notes:
    st.markdown("**Moderator Notes**")
    notes_val = st.session_state.notes.get(q_num, "")
    st.text_area(
        "Notes",
        value=notes_val,
        height=400,
        key=f"notes_{q_num}",
        label_visibility="collapsed",
        placeholder="Type observations, follow-up cues, or behaviour notes here...",
    )

    # Completion status for this question
    has_transcript = bool(
        st.session_state.get(f"transcript_{q_num}", "").strip()
        or st.session_state.transcripts.get(q_num, "").strip()
    )
    has_notes = bool(
        st.session_state.get(f"notes_{q_num}", "").strip()
        or st.session_state.notes.get(q_num, "").strip()
    )
    has_audio = q_num in st.session_state.audio_filenames

    status_parts = []
    if has_audio:
        status_parts.append("Audio saved")
    if has_transcript:
        status_parts.append("Transcript ready")
    if has_notes:
        status_parts.append("Notes added")

    if status_parts:
        st.success("  ·  ".join(status_parts))
    else:
        st.caption("No data recorded for this question yet.")

st.divider()

# ---------------------------------------------------------------------------
# All questions overview
# ---------------------------------------------------------------------------

with st.expander("All Questions Overview", expanded=False):
    for i, q in enumerate(questions):
        n = q["num"]
        has_a = n in st.session_state.audio_filenames
        has_t = bool(
            st.session_state.get(f"transcript_{n}", "").strip()
            or st.session_state.transcripts.get(n, "").strip()
        )
        has_n = bool(
            st.session_state.get(f"notes_{n}", "").strip()
            or st.session_state.notes.get(n, "").strip()
        )

        indicators = []
        if has_a:
            indicators.append("🎙 audio")
        if has_t:
            indicators.append("📝 transcript")
        if has_n:
            indicators.append("✏️ notes")
        status_str = "  |  ".join(indicators) if indicators else "pending"

        col_q, col_s, col_go = st.columns([5, 3, 1])
        with col_q:
            q_preview = q["text"][:70] + ("..." if len(q["text"]) > 70 else "")
            marker = "→ " if i == current_idx else ""
            st.write(f"{marker}**Q{n}.** {q_preview}")
        with col_s:
            st.caption(status_str)
        with col_go:
            if st.button("Go", key=f"go_q_{n}"):
                st.session_state.current_q_index = i
                st.rerun()
