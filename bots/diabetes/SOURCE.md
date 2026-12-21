# Where this chatbot comes from

The diabetes triage chatbot was built by Kashaf Gohar. Its clinical rules are the approved Revision 2
(clinical review: Dr Hafeeza Naz); see `src/triage_bot/config.py`. It is included here **unchanged**,
copied on 2026-12-22 from the author's project folder `diabetes-triage-rebuilt`:

| Here | What it is |
| --- | --- |
| `src/triage_bot/` | the chatbot package, whole |
| `tests/`, `pytest.ini` | its own test suite and settings |
| `audio/` | its pre-rendered Urdu voice notes |
| `media/glucometer_tutorial/` | the Urdu glucometer video, its captions and poster (the three files it sends) |
| `requirements.txt` | its original dependency list, for reference (the workspace uses `pyproject.toml`) |

Not included: its local databases, the Piper voice model, its web app's build sources, documents and scripts.

Fingerprint of everything above (SHA-256 of the sorted per-file SHA-256 list), to check the copy against
a newer version:

    c459fa0a9f50bce5d8512f226e916ed6a344a23cbf7d0d36cd73df9650086951

Recompute it from this folder with:

    find src/triage_bot tests audio media/glucometer_tutorial/glucometer_tutorial_ur.mp4 \
      media/glucometer_tutorial/glucometer_tutorial_ur.vtt media/glucometer_tutorial/poster.jpg \
      pytest.ini requirements.txt -type f ! -path "*__pycache__*" ! -name "*.pyc" -print0 \
      | LC_ALL=C sort -z | xargs -0 shasum -a 256 | shasum -a 256

## Rules for this folder

- Nothing in the copied files is edited here. A change goes to the author; a new version replaces the copied
  files as a whole, this fingerprint is updated, and its test suite and the adapter's tests must pass.
- Only `src/diabetes_bot/adapter.py` imports `triage_bot`. Of it, only the `Orchestrator` is used: its web
  server, web app and WhatsApp sending are never started, and its external text reader is switched off.
- Ours in this folder: `pyproject.toml`, this file and `src/diabetes_bot/`.

Run its own tests (Python 3.13, from this folder): `uv run pytest -c pytest.ini tests`
