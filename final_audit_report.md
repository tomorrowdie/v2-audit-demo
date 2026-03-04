# Security & Deployment Reference
**Project:** Enterprise Audit Platform V8
**Repo:** https://github.com/tomorrowdie/v2-audio-demo
**Deployment:** Zeabur (Docker)
**Last audited:** 2026-02-23

---

## Security Posture — Current Status

| Check | Status |
|-------|--------|
| Hardcoded API keys in source | ✅ None found |
| `.env` excluded from git | ✅ Confirmed |
| `vault/` and `vault.db` excluded from git | ✅ Confirmed |
| `test_report/` client PDFs untracked | ✅ Resolved (removed from git index) |
| `TOKEN_ENC_KEY` auto-generated, never hardcoded | ✅ Confirmed |
| Pip accident files (`=0.3.0`, `=1.24.0`) | ✅ Deleted |

**All secrets live in `.env` only. The `.env` file is never committed. The partner developer must receive API keys out-of-band (not via GitHub).**

---

## Zeabur Production Environment Variables

Set these in the Zeabur dashboard — do NOT use a `.env` file on the server.

| Variable | Where to get it | Required? |
|----------|----------------|-----------|
| `DASHSCOPE_API_KEY` | AliCloud DashScope console | **Yes** (primary LLM) |
| `TOKEN_ENC_KEY` | Generate once (see below) | **Yes** (encrypts API keys in vault.db) |
| `OPENAI_API_KEY` | OpenAI platform | Optional |
| `GOOGLE_API_KEY` | Google Cloud console | Optional |
| `ANTHROPIC_API_KEY` | Anthropic console | Optional |

**Generate TOKEN_ENC_KEY (run once, copy the output):**
```bash
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

**Important:** If `TOKEN_ENC_KEY` changes between deployments, all previously encrypted API keys in `vault.db` become unreadable. Users will need to re-enter their keys in the sidebar.

---

## Zeabur Storage

The vault path in production resolves to `/app/vault` per `config.py`.
Ensure Zeabur has a **persistent volume mounted at `/app/vault`** — without it, all uploaded documents and the vault.db are lost on every container restart.

Also mount or persist `/app/vault.db` itself (or place it inside the `/app/vault` volume).

---

## What Is and Is NOT in the GitHub Repo

**In the repo (safe to clone):**
- All Python source code (`app.py`, `core/`, `tabs/`)
- `config.py`, `requirements.txt`, `.env.example`
- `PARTNER_HANDOFF_V8.md`, `gemini_report.md`, `final_audit_report.md`
- `data/xbrl_core_demo.json`

**NOT in the repo (must be provided separately):**
- `.env` — send the API keys to your partner via a secure channel
- `vault/` — document storage (per-installation, never shared via git)
- `vault.db` — contains encrypted credentials and document metadata
- `test_report/` — previously contained client PDFs, now untracked

---

## Local Dev Setup (for the new developer)

```bash
git clone https://github.com/tomorrowdie/v2-audio-demo.git
cd v2-audio-demo
python -m venv .venv
.venv\Scripts\activate        # Windows
pip install -r requirements.txt
# Copy .env.example to .env and fill in API keys
cp .env.example .env
streamlit run app.py
```

App runs at `http://localhost:8501`.
