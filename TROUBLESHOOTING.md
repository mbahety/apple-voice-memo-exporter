# Troubleshooting

This document captures real issues encountered while building and running this script, along with their root causes and fixes. If you're stuck, start here.

---

## 1. `sqlite3.OperationalError: unable to open database file`

**Symptom:** The script errors out immediately after "Opening database..." even though `find ~/Library -name "CloudRecordings.db"` shows the file exists.

**Root cause:** macOS sandboxes access to `~/Library/Group Containers/`. Terminal (or VS Code's integrated terminal) needs explicit Full Disk Access permission, otherwise the OS silently blocks the open even though the path is correct.

**Fix:**
1. Open **System Settings → Privacy & Security → Full Disk Access**
2. Click **+** and add your terminal app:
   - If you use the built-in Terminal app, add **Terminal.app**
   - If you run terminal inside VS Code, add **Visual Studio Code.app**. The built-in Terminal.app having access is not enough; VS Code has its own process and needs its own entry
3. Toggle it **on**
4. **Quit and fully reopen** the terminal app (Cmd+Q, not just close the window)
5. Rerun the script

---

## 2. `cd: no such file or directory` when navigating to the Recordings folder

**Symptom:** Running `cd "~/Library/Group Containers/..."` fails even though the path is correct.

**Root cause:** The tilde (`~`) does not expand inside quoted strings in most shells. `"~/Library/..."` is treated as a literal path starting with `~`.

**Fix:** Use the full absolute path instead:
```bash
cd "/Users/YOUR_USERNAME/Library/Group Containers/group.com.apple.VoiceMemos.shared/Recordings/"
```
Or escape the space without quotes:
```bash
cd ~/Library/Group\ Containers/group.com.apple.VoiceMemos.shared/Recordings/
```

---

## 3. All names return 0 matches, or "not found in database"

**Symptom:** You pass a `names.txt` with correct-looking names but the script reports every name as unmatched and exports 0 recordings.

**Two known causes:**

### Cause A: Names include the `.m4a` extension
The Voice Memos database stores names without the `.m4a` extension. If your names.txt was built from file listings it may include the extension.

**Fix:** The script strips `.m4a` automatically on load. Both formats work:
```
My recording
My recording.m4a   (also accepted)
```

### Cause B: Trailing spaces in the database
Some recordings have a trailing space in their stored name (for example, `"ABC Partners call "` rather than `"ABC Partners call"`). An exact string match fails silently in this case.

**Fix:** The script uses `TRIM()` in the SQL query and `.strip()` on all DB values, so trailing and leading spaces are handled automatically. If you are running an older version of the script without this fix, upgrade to the latest version.

---

## 4. Matching against the wrong database column

**Symptom:** You query `ZCUSTOMLABEL` expecting recording names but get timestamps like `2022-03-03T15:32:26Z` instead.

**Root cause:** Despite its name, `ZCUSTOMLABEL` in `ZCLOUDRECORDING` stores a creation timestamp string, not the user-visible recording name. The actual name is stored in `ZENCRYPTEDTITLE`.

**Column reference:**

| Column | Contains |
|---|---|
| `ZENCRYPTEDTITLE` | User-visible recording name (what you see in the app) |
| `ZCUSTOMLABEL` | Creation timestamp string (not the name) |
| `ZDATE` | Creation timestamp as Apple Core Data float |
| `ZPATH` | Filename of the `.m4a` file on disk |

The script queries and matches against `ZENCRYPTEDTITLE` correctly. This note is here in case you write your own queries against the database.

---

## 5. Note on transcript format variations

Apple's `tsrp` atom JSON structure varies slightly across iOS versions. Some recordings store it as `{"attributedString": {"runs": [...]}}`, others as `{"attributedString": [...]}`, and a few as a bare top-level list. The script already handles all three known variants, so no action is needed on your end. This is mentioned here only as context for anyone reading or modifying the extraction code.

---

## 6. Transcript is `null` for older recordings

**Symptom:** Recordings from before late 2023 have `"transcript": null` even though the file exists and is intact.

**Root cause:** Apple introduced on-device transcription with **iOS 17 (released September 18, 2023)**. Recordings made before this date were never automatically transcribed. The `tsrp` atom simply does not exist in these files.

**Fix (manual):** Open Voice Memos on iPhone or Mac, find the recording, and tap or click the transcript icon (the lines icon beneath the waveform). Apple generates the transcript on-demand in roughly real time. After iCloud syncs the updated file to your Mac (usually under a minute), rerun the script. The transcript will now be extracted.

**Fix (automated alternative):** For bulk transcription of older files, use [OpenAI Whisper](https://github.com/openai/whisper) locally:
```bash
pip install openai-whisper
whisper "path/to/recording.m4a" --model small
```
This is free, runs entirely on your machine, and produces high-quality transcripts. The output can then be manually merged into your JSON. This script intentionally does not automate this step, to keep the scope focused on Apple's native transcription pipeline.

---

## 7. VS Code integrated terminal vs Terminal.app permissions

**Symptom:** The script works when run from Terminal.app but fails with `unable to open database file` when run from VS Code's integrated terminal, even after granting Terminal.app Full Disk Access.

**Root cause:** VS Code's integrated terminal runs under the `Visual Studio Code.app` process, not `Terminal.app`. Full Disk Access is granted per app, so Terminal.app's permission does not carry over to VS Code.

**Fix:** In **System Settings → Privacy & Security → Full Disk Access**, add **Visual Studio Code.app** as a separate entry and toggle it on. Then fully quit and reopen VS Code.

---

## Useful diagnostic queries

Run these directly against the database to investigate issues:

```bash
# Find the database
find ~/Library -name "CloudRecordings.db" 2>/dev/null

# Open an interactive SQLite session
sqlite3 "/Users/YOUR_USERNAME/Library/Group Containers/group.com.apple.VoiceMemos.shared/Recordings/CloudRecordings.db"

# See all column names
.schema ZCLOUDRECORDING

# Search for a recording by keyword
SELECT ZENCRYPTEDTITLE, ZPATH FROM ZCLOUDRECORDING WHERE ZENCRYPTEDTITLE LIKE '%keyword%';

# Count total recordings
SELECT COUNT(*) FROM ZCLOUDRECORDING;

# Check first 10 recordings
SELECT ZENCRYPTEDTITLE, ZDURATION, ZDATE FROM ZCLOUDRECORDING LIMIT 10;
```
