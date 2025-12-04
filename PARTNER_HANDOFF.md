# Partner Handoff - RAG Semantic Audit Tool

## Overview

This tool compares two PDF documents using AI (RAG - Retrieval-Augmented Generation) to find discrepancies, errors, and changes. It supports both Cloud APIs (Gemini/Claude) and Local Models (Ollama).

---

## Project Structure (What is what?)

* **`app.py`**: The Main Application. Run this to start the Streamlit interface.
* **`model_config.py`**: The "Brain". Handles switching between Cloud (Gemini/Claude) and Local (Ollama) LLM providers.
* **`document_upload_rag.py`**: Handles PDF parsing, text extraction, summarization, and vector store creation.
* **`document_comparison_rag.py`**: Contains the core audit logic, LLM prompts, and comparison algorithms.

---

## The Two Audit Modes (Crucial!)

The application offers two distinct audit modes that solve different problems. **Understanding the difference is critical for using the tool correctly.**

### Mode 1: Error Detection (Default)

**Best for:** Comparing a **Source** vs. a **Translation/Draft**
Examples:
- English Contract vs. Chinese Contract
- Original Document vs. Translated Version
- Source PDF vs. Proofread Draft

**Logic:**
"If Document A says 'Apple' and Document B says 'Banana', that is a **MISTAKE** that must be flagged."

**Behavior:**
- Ignores formatting differences and minor rewording
- Flags **any meaning mismatch** between the two documents
- Reports logic errors, mistranslations, and missing critical information
- Uses stricter validation to catch errors that could cause problems

**Use Case Example:**
You have a Chinese contract that was translated from English. You want to ensure the translation is accurate and doesn't lose or distort any critical information.

---

### Mode 2: Variance Analysis (Year-over-Year)

**Best for:** Comparing **2023 Financial Report** vs. **2024 Financial Report**
Examples:
- Annual Report (2023) vs. Annual Report (2024)
- Q1 Report vs. Q2 Report
- Last Year's Data vs. This Year's Data

**Logic:**
"If Revenue changed from $100M to $120M, that is a **VALID UPDATE**, but I **need to know about it** because it's a significant business change."

**Behavior:**
- Uses a "Smart Filter" to ignore fluff and rewording
- **Highlights changes in:**
  - Numbers (revenue, profit, percentages, quantities)
  - Dates and time periods
  - Entity names (companies, people, stock codes)
  - Meaning reversals (e.g., "Outlook is positive" -> "Outlook is negative")
- Ignores cosmetic changes like:
  - Rewording that means the same thing ("We grew 5%" vs. "Growth was 5%")
  - Formatting changes, headers, footers
  - General marketing copy rewrites

**Use Case Example:**
You're comparing a company's 2023 annual report with their 2024 annual report. You want to know what changed materially (revenue, headcount, leadership), but you don't care if they rewrote the marketing description.

---

## Key Differences at a Glance

| Aspect | Error Detection | Variance Analysis |
|--------|-----------------|-------------------|
| **Purpose** | Find errors/mistakes | Find business changes |
| **Best for** | Translations, Proofreading | Annual Reports, YoY Comparisons |
| **What it flags** | All meaning differences | Only material/numeric changes |
| **Noise filtering** | Low (strict) | High (smart) |
| **Example finding** | "Translation says 'Red' but should be 'Blue'" | "Revenue: $100M -> $120M (20% increase)" |

---

## Setup & Running the Application

### Quick Start (Cloud - Gemini/Claude)

1. **Install dependencies:**
   ```bash
   pip install -r requirements.txt
   ```

2. **Add your API key to `.env`:**
   ```
   GEMINI_API_KEY=your_key_here
   # or
   CLAUDE_API_KEY=your_key_here
   ```

3. **Run the app:**
   ```bash
   streamlit run app.py
   ```

4. **In the sidebar:**
   - Select "Gemini" or "Claude"
   - Choose a model
   - Upload two documents in Tab 1
   - Select audit mode and run the audit in Tab 3

---

### Local Setup (Ollama - Free, No API Key Required)

1. **Install Ollama:**
   - Download from [ollama.com](https://ollama.com)
   - Install and run the Ollama service

2. **Pull a model:**
   ```bash
   ollama pull llama3
   ```

3. **Run the app:**
   ```bash
   streamlit run app.py
   ```

4. **In the sidebar:**
   - Select "Local/Ollama"
   - Choose a model (llama3, mistral, or gemma2)
   - **No API key required!**
   - Upload two documents and run the audit

---

## Technical FAQ

### 1. Where is the Vector Database?
The app uses **FAISS** (Local Vector Store). When you process a document, it creates a local folder in this directory:
* `./comparison_doc1/` (Source Vector Index)
* `./comparison_doc2/` (Target Vector Index)
* **Note:** These are temporary local files. They are NOT sent to the cloud. You can delete them safely; the app will just ask you to process the PDF again.

### 2. Where are the RAG Text Files?
For debugging, the app saves the raw extracted text here:
* `./comparison_doc1_text.txt`
* `./comparison_doc2_text.txt`

### 3. How do I set up the API Keys?
**DO NOT** share the `.env` file.
1. Rename `.env.example` to `.env`.
2. Paste your keys inside.
3. Alternatively, just paste the key into the **Sidebar** when the app runs.

### 4. How do I add Ollama Models?
You do not need to download files manually.
1. Install Ollama from [ollama.com](https://ollama.com).
2. Open your terminal/command prompt.
3. Run: `ollama pull llama3` (or `mistral`, `gemma2`).
4. The app detects these automatically via the local server.

### 5. How do I install and run this?
**Prerequisites:** Python 3.8+ installed.

1. **Open Terminal** in this folder.
2. **Install Dependencies:**
   ```bash
   pip install -r requirements.txt
   ```
3. **Run the App:**
   ```bash
   streamlit run app.py
   ```

---

## Application Tabs

### Tab 1: Upload Documents
- Upload your two documents (PDF or text)
- System generates summaries and chunks them for comparison
- Creates searchable vector stores for retrieval

### Tab 2: Vector Compare
- Shows status of vector stores
- (Future feature: Visual comparison of retrieved chunks)

### Tab 3: Semantic Audit
- Select your audit mode (Error Detection or Variance Analysis)
- Click "Run Audit"
- View results with expandable details on each finding

---

## Results Format

Each finding (Risk Item) includes:

- **Risk Level:** CRITICAL, WARNING, or INFO
- **Category:** Financial, Translation, Entity, Logic, or System Error
- **Source Text:** What the source document says
- **Target Text:** What the target document says
- **Error Description:** What the difference is
- **Correction Needed:** What should be done about it
- **Confidence:** How confident the AI is in this finding (HIGH, MEDIUM, LOW)

---

## Troubleshooting

**"Missing API Key"**
- For Gemini/Claude: Add your key to `.env` or enter in sidebar
- For Ollama: No key needed; make sure Ollama service is running

**"No documents found"**
- Upload two documents in Tab 1 first
- Wait for the upload to complete (check for status messages)

**"LLM call failed"**
- Cloud: Verify API key is valid and you have quota remaining
- Ollama: Ensure Ollama service is running (`ollama serve`)

**"JSON parse error"**
- The AI model's response was invalid; try again or use a different model
- For Ollama: Try a different model (mistral, gemma2)

---

## Architecture Overview

```
app.py
  ├── upload_and_process_rag()  [document_upload_rag.py]
  │   ├── Extract text from PDFs
  │   ├── Generate summaries (using LLM)
  │   ├── Create vector embeddings
  │   └── Store in FAISS
  │
  └── run_semantic_audit()  [document_comparison_rag.py]
      ├── Load documents
      ├── Split by [Page X] markers
      ├── Extract key entities (using LLM)
      ├── Compare sections semantically (using LLM)
      ├── Return RiskItems with findings
      └── display_audit_results() [Streamlit UI]
```

**Central Brain:** `model_config.py`
- Single factory for LLM instantiation
- Supports: Gemini, Claude, Ollama
- Automatic fallback and error handling

---

## Advanced: Customization

### Adding a New AI Provider

Edit `model_config.py`:
```python
def get_llm(use_local=True, local_model="llama3", api_key=None, cloud_model_name="gemini-2.5-flash"):
    # Add your provider here
```

### Adjusting Audit Sensitivity

Edit `document_comparison_rag.py` prompts (lines ~316-385):
- Increase prompt detail for stricter matching
- Reduce for more lenient matching

### Changing Chunk Size

Edit `run_semantic_audit()` in `document_comparison_rag.py`:
```python
RecursiveCharacterTextSplitter(chunk_size=4000, chunk_overlap=100)
```

---

## Potential Phase 3: Future Improvements

### Enterprise Integration (Microsoft Copilot Plugin)
We can expand this tool to run directly inside Microsoft Word/Teams as a Plugin/Add-in.
* **Architecture:** Wrap the existing Python logic (`document_comparison_rag.py`) into a secure REST API.
* **Integration:** Use the **Microsoft Teams Toolkit** to connect this API to Microsoft 365 Copilot.
* **Benefit:** This allows clients to audit documents without leaving the secure Microsoft Office environment.

### Advanced Vector Visualization
For the "Vector Compare" feature (currently simple), we can implement advanced visualization to show exactly how document clusters differ.
* **Reference Research:** [Apple Embedding Atlas](https://apple.github.io/embedding-atlas/)
* **Goal:** Use this concept to visualize the "distance" between the 2023 and 2024 reports on a 2D map.

---

## Contact & Support

For questions about the tool's logic or deployment, refer to:
- Technical implementation notes in code comments
- `model_config.py` - LLM configuration
- `document_comparison_rag.py` - Core audit logic

---

**Version:** 1.0
**Status:** Ready for Production & Partner Handoff
