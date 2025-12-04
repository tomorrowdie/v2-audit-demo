# Contextual RAG Document Analysis System

## Overview
A production-ready Retrieval-Augmented Generation (RAG) system for semantic document comparison and analysis using Claude/Gemini APIs.

**Current Phase:** Phase 1 (Cloud APIs - Claude/Gemini)
**Next Phase:** Phase 2 (Ollama Migration - Offline models)

---

## Project Structure

```
000-Rag/
├── app_test.py                 # Main entry point - Run this!
├── document_upload_rag.py      # Upload & process PDFs with contextual RAG
├── document_comparison_rag.py  # Semantic audit & error detection
├── rag_chatbot.py             # RAG-based Q&A chatbot
├── archive_old_versions/      # Backup of old versions
└── test_report/               # Test documents (optional)
```

---

## Quick Start

### 1. Installation
```bash
pip install streamlit langchain langchain-anthropic langchain-google-genai PyPDF2 faiss-cpu sentence-transformers
```

### 2. Set Up API Keys
- **Claude API:** https://console.anthropic.com/
- **Gemini API:** https://ai.google.dev/

### 3. Run the Application
```bash
streamlit run app_test.py
```

---

## Features

### Tab 1: Upload Documents (RAG)
- Upload 2 PDFs with AI context generation
- Generate global summaries & "Cheat Notes"
- Build smart embeddings with context
- Choose from Claude or Gemini models

### Tab 2: Compare Documents
- Quick vector-based comparison (FREE)
- Line-by-line text differences
- No LLM calls needed

### Tab 3: Semantic Audit
- Deep semantic analysis using Claude/Gemini
- Detect currency, financial, code, date mismatches
- Generate & export audit reports (JSON)

---

## Supported Models

### Claude
- Claude Sonnet 4.5 (⭐ Recommended)
- Claude Opus 4.1
- Claude 3.5 Sonnet
- Claude 3 Haiku (Cheapest)

### Gemini
- Gemini 2.5 Pro (⭐ Recommended)
- Gemini 2.5 Flash
- Gemini 2.5 Flash-Lite (Cheapest)

---

## API Costs

| Operation | Cost |
|-----------|------|
| Upload Document | ~$0.01-0.10 |
| Semantic Audit | ~$0.05-0.50 |
| Document Compare | FREE |
| RAG Chatbot | Pay-per-query |

**Tip:** Use Gemini 2.5 Flash-Lite for lowest cost.

---

## File Structure

- `app_test.py` - Main interface (3 tabs)
- `document_upload_rag.py` - PDF processing & embeddings
- `document_comparison_rag.py` - Semantic analysis & audit
- `rag_chatbot.py` - Q&A chatbot
- `archive_old_versions/` - Backup files

---

## Testing Before Partner Handoff

```bash
# 1. Start the app
streamlit run app_test.py

# 2. Test each tab
# - Upload: Process sample PDFs
# - Compare: See differences
# - Semantic Audit: Generate report
```

---

## Phase 2: Ollama Migration

Coming soon - replace Cloud APIs with local Ollama models:
- No API costs
- Keep data private
- Custom fine-tuned models

---

## Troubleshooting

| Issue | Solution |
|-------|----------|
| Module not found | `pip install langchain-google-genai` |
| Slow processing | Use Gemini Flash-Lite instead |
| Gemini API error | Verify API key enabled |
| Memory issues | Reduce chunk size in code |

---

**Status:** Ready for production & partner testing
**Last Updated:** Nov 29, 2025
