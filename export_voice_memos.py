#!/usr/bin/env python3
"""
Export Apple Voice Memos (metadata + transcripts) to JSON.

Sample output:
[
  {
    "name": "Power corrupts - a view on wars",  // user-visible name shown in Voice Memos app (ZENCRYPTEDTITLE)
    "filename": "20220303 093226-9DF84A87.m4a", // actual .m4a file on disk
    "folder": "All Recordings",                 // Voice Memos folder it lives in
    "recorded_at": "2022-03-03 15:32:26",       // creation date/time
    "duration_human": "13m 57s",                // human-readable duration
    "duration_seconds": 837.04,                 // raw duration in seconds
    "file_size_mb": 12.4,                       // size of the .m4a file on disk
    "file_found": true,                         // false if .m4a file is missing from disk
    "transcript": "Today I want to talk about..." // Apple on-device transcript, or null if not yet generated
  }
]

Usage:
    # Export selected recordings only:
    python3 export_voice_memos.py --names names.txt

    # Export all recordings:
    python3 export_voice_memos.py

    # Control output file location:
    python3 export_voice_memos.py --names names.txt --output ~/Desktop/my_memos.json

    names.txt format — one Voice Memos custom name per line, exactly as it appears in the app:
        Power corrupts - a view on wars
        My meeting notes Jan 2024
        Ideas for podcast episode 3

Requirements:
    - mp4extract (from bento4): brew install bento4
    - Python 3.7+

Locating CloudRecordings.db:
    On the author's Mac the database was found at:
        ~/Library/Group Containers/group.com.apple.VoiceMemos.shared/Recordings/CloudRecordings.db

    To find it on your Mac:
        1. Grant Terminal Full Disk Access:
           System Settings → Privacy & Security → Full Disk Access → add Terminal → toggle on
        2. Quit and reopen Terminal.
        3. Run: find ~/Library -name "CloudRecordings.db" 2>/dev/null
        4. Note the directory portion of the path and set RECORDINGS_DIR below accordingly.

    Common reason the DB can't be opened:
        - Terminal does not have Full Disk Access (see above)
        - RECORDINGS_DIR is set to the wrong path
"""

import sqlite3
import json
import os
import subprocess
import tempfile
import argparse
import logging
from datetime import datetime, timedelta

# ─────────────────────────────────────────────────────────────────────────────
# CONFIGURE THIS — directory containing CloudRecordings.db and all .m4a files
# ─────────────────────────────────────────────────────────────────────────────
RECORDINGS_DIR = os.path.expanduser(
    "~/Library/Group Containers/group.com.apple.VoiceMemos.shared/Recordings"
)
DB_PATH = os.path.join(RECORDINGS_DIR, "CloudRecordings.db")
LOG_FILE = "export_voice_memos.log"

# Apple Core Data timestamps are seconds since Jan 1 2001, not the Unix epoch
APPLE_EPOCH = datetime(2001, 1, 1)


# ─────────────────────────────────────────────────────────────────────────────
# Logging setup — writes to terminal AND log file simultaneously
# ─────────────────────────────────────────────────────────────────────────────
def setup_logging():
    logger = logging.getLogger()
    logger.setLevel(logging.INFO)
    fmt = logging.Formatter(
        "%(asctime)s  %(levelname)-8s  %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S"
    )
    console = logging.StreamHandler()
    console.setFormatter(fmt)
    logger.addHandler(console)

    file_handler = logging.FileHandler(LOG_FILE, encoding="utf-8")
    file_handler.setFormatter(fmt)
    logger.addHandler(file_handler)


# ─────────────────────────────────────────────────────────────────────────────
# Helpers
# ─────────────────────────────────────────────────────────────────────────────
def apple_ts_to_str(ts):
    """Convert Apple Core Data timestamp to a readable date string."""
    if ts is None:
        return None
    try:
        return (APPLE_EPOCH + timedelta(seconds=float(ts))).strftime("%Y-%m-%d %H:%M:%S")
    except Exception:
        return None


def seconds_to_human(seconds):
    """Convert float seconds to e.g. '1h 03m 17s' or '13m 57s'."""
    if seconds is None:
        return None
    try:
        total = int(float(seconds))
        hours = total // 3600
        mins  = (total % 3600) // 60
        secs  = total % 60
        if hours > 0:
            return f"{hours}h {mins:02d}m {secs:02d}s"
        return f"{mins}m {secs:02d}s"
    except Exception:
        return None


def get_file_size_mb(filepath):
    """Return file size in MB rounded to 2 decimal places, or None."""
    try:
        return round(os.path.getsize(filepath) / (1024 * 1024), 2)
    except Exception:
        return None


def extract_transcript(m4a_path):
    """
    Pull Apple's on-device transcript out of the 'tsrp' atom embedded in an
    .m4a file. Returns plain text or None if no transcript is present.

    Apple stores the transcript as JSON at moov/trak/udta/tsrp inside the
    .m4a container. The JSON has an 'attributedString.runs' array that
    alternates between plain strings (the words) and attribute dicts
    (timing / confidence metadata). We extract only the string elements.

    Transcripts were added in iOS 17 / macOS Sonoma — older recordings
    will return None.
    """
    if not os.path.exists(m4a_path):
        return None

    with tempfile.NamedTemporaryFile(suffix=".bin", delete=False) as tmp:
        tmp_path = tmp.name

    try:
        result = subprocess.run(
            ["mp4extract", "--payload-only", "moov/trak/udta/tsrp", m4a_path, tmp_path],
            capture_output=True,
            timeout=30
        )

        if result.returncode != 0 or not os.path.exists(tmp_path):
            return None

        with open(tmp_path, "rb") as f:
            raw = f.read()

        if not raw:
            return None

        # Skip any binary header bytes before the JSON object
        json_start = raw.find(b'{')
        if json_start == -1:
            return None

        data = json.loads(raw[json_start:].decode("utf-8", errors="replace"))

        # tsrp JSON varies across iOS versions:
        # Case 1 (most common): {"attributedString": {"runs": [...]}}
        # Case 2: {"attributedString": [...]}  — attributedString is the runs list directly
        # Case 3: top-level list               — the whole payload is the runs list
        attr = data.get("attributedString", {}) if isinstance(data, dict) else data
        if isinstance(attr, list):
            runs = attr
        elif isinstance(attr, dict):
            runs = attr.get("runs", [])
        else:
            return None

        text_parts = [r for r in runs if isinstance(r, str)]
        transcript = "".join(text_parts).strip()
        return transcript if transcript else None

    except subprocess.TimeoutExpired:
        logging.getLogger(__name__).warning(f"mp4extract timed out on: {m4a_path}")
        return None
    except json.JSONDecodeError as e:
        logging.getLogger(__name__).warning(f"JSON parse error in transcript for {m4a_path}: {e}")
        return None
    except Exception as e:
        logging.getLogger(__name__).warning(f"Unexpected error extracting transcript from {m4a_path}: {e}")
        return None
    finally:
        try:
            if os.path.exists(tmp_path):
                os.unlink(tmp_path)
        except Exception:
            pass


def load_names(names_file):
    """Read recording names from a text file, one name per line.
    Strips .m4a extension if present so both formats work:
        My recording
        My recording.m4a  ← also accepted
    """
    with open(names_file, "r", encoding="utf-8") as f:
        return [line.strip().removesuffix(".m4a") for line in f if line.strip()]


# ─────────────────────────────────────────────────────────────────────────────
# Main
# ─────────────────────────────────────────────────────────────────────────────
def main():
    setup_logging()
    log = logging.getLogger(__name__)

    parser = argparse.ArgumentParser(description="Export Voice Memos to JSON.")
    parser.add_argument(
        "--names", default=None,
        help="Optional path to text file with one recording name per line. "
             "If omitted, all recordings are exported."
    )
    parser.add_argument(
        "--output", default="voice_memos_export.json",
        help="Output JSON file path (default: voice_memos_export.json)"
    )
    args = parser.parse_args()

    log.info("=" * 55)
    log.info("Voice Memos export started")
    log.info("=" * 55)

    # ── Validate paths ────────────────────────────────────────
    if not os.path.isdir(RECORDINGS_DIR):
        log.error(f"RECORDINGS_DIR does not exist: {RECORDINGS_DIR}")
        log.error("Update RECORDINGS_DIR at the top of this script.")
        log.error("Run: find ~/Library -name 'CloudRecordings.db' 2>/dev/null")
        return

    if not os.path.exists(DB_PATH):
        log.error(f"Database not found: {DB_PATH}")
        log.error("Possible causes:")
        log.error("  1. Terminal lacks Full Disk Access — grant it in System Settings → Privacy & Security → Full Disk Access")
        log.error("  2. RECORDINGS_DIR path is wrong — run: find ~/Library -name 'CloudRecordings.db' 2>/dev/null")
        return

    output_path    = args.output
    unmatched_path     = os.path.splitext(output_path)[0] + "_unmatched.txt"
    no_transcript_path = os.path.splitext(output_path)[0] + "_no_transcript.txt"

    # ── Load filter names (optional) ─────────────────────────
    requested_names = None
    if args.names:
        if not os.path.exists(args.names):
            log.error(f"Names file not found: {args.names}")
            return
        try:
            requested_names = load_names(args.names)
            log.info(f"Loaded {len(requested_names)} names from {args.names}")
        except Exception as e:
            log.error(f"Failed to read names file: {e}")
            return
    else:
        log.info("No --names file provided — exporting all recordings.")

    # ── Query database ────────────────────────────────────────
    log.info(f"Opening database: {DB_PATH}")
    try:
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()

        if requested_names:
            placeholders = ",".join("?" * len(requested_names))
            cursor.execute(f"""
                SELECT
                    r.ZCUSTOMLABEL,
                    r.ZENCRYPTEDTITLE,
                    r.ZPATH,
                    r.ZDURATION,
                    r.ZDATE,
                    f.ZENCRYPTEDNAME
                FROM ZCLOUDRECORDING r
                LEFT JOIN ZFOLDER f ON r.ZFOLDER = f.Z_PK
                WHERE TRIM(r.ZENCRYPTEDTITLE) IN ({placeholders})
                ORDER BY r.ZDATE ASC
            """, requested_names)
        else:
            cursor.execute("""
                SELECT
                    r.ZCUSTOMLABEL,
                    r.ZENCRYPTEDTITLE,
                    r.ZPATH,
                    r.ZDURATION,
                    r.ZDATE,
                    f.ZENCRYPTEDNAME
                FROM ZCLOUDRECORDING r
                LEFT JOIN ZFOLDER f ON r.ZFOLDER = f.Z_PK
                ORDER BY r.ZDATE ASC
            """)

        rows = cursor.fetchall()
        conn.close()
        log.info(f"Database query returned {len(rows)} rows.")

    except sqlite3.OperationalError as e:
        log.error(f"Could not open or query database: {e}")
        log.error("Most likely cause: Terminal does not have Full Disk Access.")
        log.error("Fix: System Settings → Privacy & Security → Full Disk Access → add Terminal → toggle on → quit and reopen Terminal.")
        return
    except Exception as e:
        log.error(f"Unexpected database error: {e}")
        return

    # ── Report unmatched names ────────────────────────────────
    unmatched = []
    if requested_names:
        found_names = {row[1].strip() for row in rows if row[1]}  # row[1] = ZENCRYPTEDTITLE, strip trailing spaces
        unmatched   = [n for n in requested_names if n not in found_names]
        if unmatched:
            log.warning(f"{len(unmatched)} names from your list were not found in the database:")
            for name in unmatched:
                log.warning(f"  - {name}")
            try:
                with open(unmatched_path, "w", encoding="utf-8") as f:
                    f.write("\n".join(unmatched))
                log.warning(f"Unmatched names saved to: {unmatched_path}")
            except Exception as e:
                log.error(f"Could not write unmatched file: {e}")
        else:
            log.info("All requested names matched successfully.")

    # ── Process recordings ────────────────────────────────────
    total               = len(rows)
    results             = []
    transcript_count    = 0
    missing_file_count  = 0
    no_transcript_names = []

    log.info(f"Processing {total} recordings...")

    for i, row in enumerate(rows, 1):
        custom_label, enc_title, path, duration, date, folder_name = row

        m4a_path   = os.path.join(RECORDINGS_DIR, path) if path else None
        file_exists = m4a_path and os.path.exists(m4a_path)

        if not file_exists:
            missing_file_count += 1
            log.warning(f"File not found on disk: {path}")

        transcript = None
        if file_exists:
            try:
                transcript = extract_transcript(m4a_path)
                if transcript:
                    transcript_count += 1
            except Exception as e:
                log.warning(f"Failed to extract transcript from {path}: {e}")

        if file_exists and not transcript:
            no_transcript_names.append(enc_title if enc_title else custom_label)

        results.append({
            "name":             enc_title.strip() if enc_title else (custom_label.strip() if custom_label else None),
            "filename":         path,
            "folder":           folder_name if folder_name else "All Recordings",
            "recorded_at":      apple_ts_to_str(date),
            "duration_human":   seconds_to_human(duration),
            "duration_seconds": round(float(duration), 2) if duration else None,
            "file_size_mb":     get_file_size_mb(m4a_path) if file_exists else None,
            "file_found":       file_exists,
            "transcript":       transcript,
        })

        if i % 10 == 0 or i == total:
            log.info(f"[{i}/{total}] {i/total*100:.0f}% complete — transcripts found: {transcript_count}")

    # ── Write no-transcript list ─────────────────────────────
    if no_transcript_names:
        try:
            with open(no_transcript_path, "w", encoding="utf-8") as f:
                f.write("\n".join(no_transcript_names))
            log.info(f"Recordings with no transcript saved to: {no_transcript_path}")
        except Exception as e:
            log.error(f"Could not write no-transcript file: {e}")

    # ── Write JSON output ─────────────────────────────────────
    try:
        with open(output_path, "w", encoding="utf-8") as f:
            json.dump(results, f, ensure_ascii=False, indent=2)
        log.info(f"JSON written to: {output_path}")
    except Exception as e:
        log.error(f"Failed to write output file: {e}")
        return

    # ── Summary ───────────────────────────────────────────────
    log.info("=" * 55)
    log.info("Export complete")
    log.info(f"  Requested     : {len(requested_names) if requested_names else 'all'}")
    log.info(f"  Matched in DB : {total}")
    log.info(f"  Not in DB     : {len(unmatched)}")
    log.info(f"  Transcripts   : {transcript_count}")
    log.info(f"  No transcript : {total - transcript_count - missing_file_count}")
    log.info(f"  File missing  : {missing_file_count}")
    log.info(f"  Output        : {output_path}")
    log.info(f"  No transcript : {no_transcript_path if no_transcript_names else 'none'}")
    log.info(f"  Log           : {LOG_FILE}")
    log.info("=" * 55)


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        logging.getLogger(__name__).error(f"Unhandled exception: {e}", exc_info=True)