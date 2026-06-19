# apple-voice-memo-exporter

Most Voice Memos are recorded on an iPhone: walks, ideas, meeting notes, journal entries, years of them. Apple gives you no way to get that data out in bulk, no export button, no API, just one recording at a time through the Share sheet.

This script solves that. If your iPhone recordings sync to a Mac through iCloud, this pulls every recording's metadata and Apple's on-device transcript into a single structured JSON file: ready for search, analysis, or feeding into any tool you want.

---

## What it does

Apple stores Voice Memos in a SQLite database on your Mac alongside the `.m4a`
audio files. Since iOS 17, Apple also embeds on-device transcripts directly
inside each `.m4a` file in a hidden `tsrp` atom. This script reads both sources
and produces a clean JSON file per recording:

```json
[
  {
    "name": "My morning walk thoughts 2023-06-15",
    "filename": "20230615 073201-A1B2C3D4.m4a",
    "folder": "All Recordings",
    "recorded_at": "2023-06-15 07:32:01",
    "duration_human": "18m 42s",
    "duration_seconds": 1122.4,
    "file_size_mb": 8.63,
    "file_found": true,
    "transcript": "So I've been thinking about this a lot lately..."
  }
]
```

Recordings that predate iOS 17 (released September 18, 2023) will have
`"transcript": null` unless you manually trigger transcription first
(see [Older recordings with no transcript](#older-recordings-with-no-transcript)).

---

## Requirements

| Requirement | Notes |
|---|---|
| **macOS** | Required, since the Voice Memos database only exists on Mac |
| **iCloud sync enabled** | Settings → [Your name] → iCloud → Voice Memos must be on, so recordings sync from iPhone to Mac |
| **Python 3.7+** | Check with `python3 --version` |
| **bento4** | Provides `mp4extract`, used to pull transcripts from `.m4a` files |
| **Terminal Full Disk Access** | Required to read `~/Library/Group Containers/` |

> **Windows / Linux:** This script does not work on Windows or Linux.
> The Voice Memos database is a macOS-only artifact.
> Running it directly on an iPhone is also not possible. iCloud sync to Mac
> is the bridge.

---

## Installation

### 1. Install bento4

```bash
brew install bento4
```

If you don't have Homebrew:
```bash
/bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)"
```

Verify `mp4extract` is available:
```bash
which mp4extract
# Expected: /opt/homebrew/bin/mp4extract
```

### 2. Grant Terminal Full Disk Access

The Voice Memos database lives inside `~/Library/Group Containers/`, which
macOS restricts by default.

1. Open **System Settings → Privacy & Security → Full Disk Access**
2. Click **+** and add your terminal app:
   - **Terminal.app** if you use the built-in terminal
   - **Visual Studio Code.app** if you run commands inside VS Code
     (VS Code needs its own entry. Terminal.app's permission does not carry over)
3. Toggle it **on**
4. **Quit and fully reopen** the terminal (⌘+Q, not just close the window)

### 3. Find your Recordings directory

```bash
find ~/Library -name "CloudRecordings.db" 2>/dev/null
```

You should see something like:
```
/Users/yourname/Library/Group Containers/group.com.apple.VoiceMemos.shared/Recordings/CloudRecordings.db
```

The script defaults to this standard path. If yours differs, update
`RECORDINGS_DIR` at the top of `export_voice_memos.py`.

### 4. Clone this repo

```bash
git clone https://github.com/YOUR_USERNAME/apple-voice-memo-exporter.git
cd apple-voice-memo-exporter
```

---

## Usage

### Export all recordings

```bash
python3 export_voice_memos.py
```

### Export selected recordings only

Create a `names.txt` file with one recording name per line, exactly as it
appears in the Voice Memos app. See `names.txt.example` for the format.

```bash
python3 export_voice_memos.py --names names.txt
```

The `.m4a` extension is optional in names.txt. Both formats are accepted:
```
My recording
My recording.m4a
```

### Specify output location

```bash
python3 export_voice_memos.py --names names.txt --output ~/Desktop/my_memos.json
```

---

## Output files

| File | Description |
|---|---|
| `voice_memos_export.json` | Main output, all matched recordings with metadata and transcripts |
| `voice_memos_export_unmatched.txt` | Names from your `names.txt` that were not found in the database |
| `voice_memos_export_no_transcript.txt` | Recordings that were found but had no transcript |
| `export_voice_memos.log` | Full run log with timestamps (appends across runs) |

---

## Older recordings with no transcript

Apple's on-device transcription was introduced in **iOS 17 (September 18, 2023)**.
Recordings made before this date were not automatically transcribed.

To generate a transcript for an older recording:

1. Open **Voice Memos** on iPhone or Mac
2. Find the recording
3. Tap/click the **transcript icon** (lines icon below the waveform)
4. Apple transcribes it on-device (a 10-minute recording takes about 10 seconds)
5. Wait about a minute for iCloud to sync the updated file to your Mac
6. Rerun the script. The transcript will now be extracted

For bulk transcription of many older files without going through the app,
[OpenAI Whisper](https://github.com/openai/whisper) is a free, fully local
alternative:

```bash
pip install openai-whisper
whisper "path/to/recording.m4a" --model small
```

---

## How it works

### Step 1: Read metadata from SQLite

Apple's Voice Memos app stores recording metadata in:
```
~/Library/Group Containers/group.com.apple.VoiceMemos.shared/Recordings/CloudRecordings.db
```

This is a standard SQLite database with a `ZCLOUDRECORDING` table. Key columns:

| Column | Contains |
|---|---|
| `ZENCRYPTEDTITLE` | User-visible recording name |
| `ZPATH` | Filename of the `.m4a` on disk |
| `ZDURATION` | Duration in seconds (float) |
| `ZDATE` | Creation timestamp (Apple Core Data format: seconds since Jan 1 2001) |
| `ZFOLDER` | Foreign key to `ZFOLDER` table |

> **Note:** Despite its name, `ZCUSTOMLABEL` stores a creation timestamp string,
> not a user-editable label. The actual recording name is in `ZENCRYPTEDTITLE`.

### Step 2: Extract transcripts from `.m4a` files

Since iOS 17, Apple embeds transcripts as JSON inside a `tsrp` atom at
`moov/trak/udta/tsrp` in the `.m4a` container. The script uses `mp4extract`
from the bento4 toolkit to pull this atom out, then parses the
`attributedString.runs` array to extract plain text.

The JSON structure of the `tsrp` atom varies slightly across iOS versions.
The script handles all known variants.

### Step 3: Write JSON

Metadata and transcript are combined per recording and written to a single
JSON file, sorted by recording date ascending.

---

## Troubleshooting

See [TROUBLESHOOTING.md](TROUBLESHOOTING.md) for detailed solutions to every
issue encountered during development, including:

- `sqlite3.OperationalError: unable to open database file`
- All names returning 0 matches
- Transcript extraction errors across iOS versions
- VS Code terminal vs Terminal.app permission differences
- Duplicate recordings in output

---

## Privacy & Personal Data

This script processes personal data: recording names, dates, and transcripts. Your own export output and names.txt file should never be committed to a public repo.

The `.gitignore` in this repo excludes:

- `names.txt`
- `*.json` (your export output)
- `*.log`

Only `export_voice_memos.py`, `names.txt.example`, and documentation belong in version control.

---

## License

MIT. See [LICENSE](LICENSE).
