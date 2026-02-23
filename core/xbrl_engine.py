"""
Phase 8C: XBRL-lite Engine (PoC)

Provides local, zero-API-cost tagging of LLM-extracted financial line items
against a curated XBRL concept dictionary.

Architecture (from CTO Arch Report):
  Tier 1 — Always in prompt    : ~20 core concepts injected as a prompt snippet (~500 tokens)
  Tier 2 — Domain overlay      : (future) load domain-specific JSON based on doc type
  Tier 3 — Rapidfuzz post-match: After LLM extraction, map free-form labels → concept IDs locally.
                                  No API cost. No context window budget consumed.

Design Note:
  The full IFRS taxonomy has ~8,000 concepts. We purposely do NOT send it to the LLM.
  Instead:
    1. Inject a short curated list into the prompt so the LLM has guidance.
    2. Let the LLM extract labels freely (it may use client-specific phrasing).
    3. Use rapidfuzz locally to reconcile free-form labels → XBRL concept IDs.

Usage:
    from core.xbrl_engine import tag_line_items, render_prompt_snippet

    # --- In extraction prompt ---
    system_context = render_prompt_snippet()           # inject into LLM prompt

    # --- Post-processing LLM output ---
    tagged = tag_line_items(llm_extracted_items)       # adds 'xbrl_concept' field
"""
import json
import os
import logging
from typing import Literal

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Path to the concept dictionary (relative to this file)
# ---------------------------------------------------------------------------
_CORE_JSON_PATH = os.path.join(
    os.path.dirname(os.path.abspath(__file__)),
    "..",
    "data",
    "xbrl_core_demo.json",
)

# Module-level cache — loaded once per process
_concepts_cache: dict | None = None


# ===========================================================================
# 1. Concept Loading
# ===========================================================================

def load_core_concepts() -> dict:
    """
    Load (and cache) the XBRL core concept dictionary from xbrl_core_demo.json.

    Returns:
        dict keyed by XBRL concept ID (e.g. "ifrs-full:Revenue").
        Empty dict if file is missing or malformed.
    """
    global _concepts_cache
    if _concepts_cache is not None:
        return _concepts_cache

    try:
        with open(_CORE_JSON_PATH, encoding="utf-8") as f:
            raw = json.load(f)

        # Filter out the _comment_* helper keys (used for human readability)
        _concepts_cache = {
            k: v
            for k, v in raw.get("concepts", {}).items()
            if not k.startswith("_comment")
        }
        logger.info(f"[XBRL] Loaded {len(_concepts_cache)} concepts from xbrl_core_demo.json")
        return _concepts_cache

    except FileNotFoundError:
        logger.error(f"[XBRL] xbrl_core_demo.json not found at {_CORE_JSON_PATH}")
        return {}
    except Exception as e:
        logger.error(f"[XBRL] Failed to load concepts: {e}")
        return {}


def reload_concepts() -> dict:
    """Force a reload of the concept dictionary (clears the cache)."""
    global _concepts_cache
    _concepts_cache = None
    return load_core_concepts()


# ===========================================================================
# 2. Rapidfuzz Post-Match Tagger
# ===========================================================================

def tag_line_items(
    extracted_items: list,
    threshold: int = 75,
) -> list:
    """
    Post-process LLM-extracted line items: fuzzy-match each label against
    the XBRL concept dictionary and add 'xbrl_concept' + 'xbrl_match_score'.

    Runs entirely locally — zero API cost, zero context window budget.

    Args:
        extracted_items: List of dicts, each with at least {"label": str, "value": str}.
        threshold:        Minimum fuzzy match score (0–100).
                          75 = reasonably confident match (recommended for PoC).
                          85 = strict (use for production).

    Returns:
        Same list, each item updated with:
            "xbrl_concept":     str | None  — e.g. "ifrs-full:Revenue"
            "xbrl_match_score": float       — rapidfuzz WRatio score (0–100)
    """
    try:
        from rapidfuzz import process as rf_process, fuzz
    except ImportError:
        logger.warning("[XBRL] rapidfuzz not installed. Run: pip install rapidfuzz")
        return [dict(item, xbrl_concept=None, xbrl_match_score=0) for item in extracted_items]

    concepts = load_core_concepts()
    if not concepts:
        return [dict(item, xbrl_concept=None, xbrl_match_score=0) for item in extracted_items]

    # Build a flat reverse-lookup: normalised_alias → concept_id
    # Include the primary label AND every alias as candidates
    candidates: dict[str, str] = {}
    for concept_id, meta in concepts.items():
        candidates[meta["label"].lower()] = concept_id
        for alias in meta.get("aliases", []):
            candidates[alias.lower()] = concept_id

    candidate_strings = list(candidates.keys())

    tagged = []
    for item in extracted_items:
        result = dict(item)
        label = str(item.get("label", "")).strip()

        if not label:
            result.setdefault("xbrl_concept", None)
            result.setdefault("xbrl_match_score", 0)
            tagged.append(result)
            continue

        match = rf_process.extractOne(
            label.lower(),
            candidate_strings,
            scorer=fuzz.WRatio,
            score_cutoff=threshold,
        )

        if match:
            matched_string, score, _ = match
            result["xbrl_concept"]     = candidates[matched_string]
            result["xbrl_match_score"] = round(score, 1)
        else:
            result["xbrl_concept"]     = None
            result["xbrl_match_score"] = 0

        tagged.append(result)

    return tagged


# ===========================================================================
# 3. Prompt Snippet Builder (Tier 1 — always injected into LLM prompt)
# ===========================================================================

def render_prompt_snippet(
    section_filter: str | None = None,
    max_concepts: int = 20,
) -> str:
    """
    Return a compact, LLM-ready string listing XBRL concepts for prompt injection.

    Args:
        section_filter: If provided, only include concepts from that section.
                        Values: "Income Statement", "Balance Sheet", "Cash Flow"
        max_concepts:   Hard cap to prevent token blowout. Default 20.

    Returns:
        Formatted multi-line string, e.g.:
            ifrs-full:Revenue → "Revenue"  (aliases: Turnover, Sales, Net Revenue)
            ifrs-full:GrossProfit → "Gross Profit"  (aliases: Gross Margin)
            ...

    Token budget: ~25 tokens per concept × 20 concepts ≈ 500 tokens.
    """
    concepts = load_core_concepts()
    if not concepts:
        return "No XBRL concepts available."

    lines = []
    for concept_id, meta in concepts.items():
        if section_filter and meta.get("section") != section_filter:
            continue
        aliases = meta.get("aliases", [])
        alias_str = f"  (aliases: {', '.join(aliases[:3])})" if aliases else ""
        lines.append(f'  {concept_id} → "{meta["label"]}"{alias_str}')

        if len(lines) >= max_concepts:
            lines.append(f"  ... ({len(concepts) - max_concepts} more concepts available)")
            break

    return "\n".join(lines) if lines else "No concepts matched filter."


# ===========================================================================
# 4. Summary Stats (for UI display)
# ===========================================================================

def summarise_tagging(tagged_items: list) -> dict:
    """
    Return a summary dict for displaying tagging coverage in the UI.

    Returns:
        {
            "total":   int,
            "tagged":  int,
            "untagged": int,
            "coverage_pct": float,
        }
    """
    total   = len(tagged_items)
    tagged  = sum(1 for i in tagged_items if i.get("xbrl_concept"))
    return {
        "total":        total,
        "tagged":       tagged,
        "untagged":     total - tagged,
        "coverage_pct": round((tagged / total * 100), 1) if total else 0.0,
    }


# ===========================================================================
# 5. Concept Metadata Lookup
# ===========================================================================

def get_concept_metadata(concept_id: str) -> dict | None:
    """Return metadata dict for a specific concept ID, or None if not found."""
    return load_core_concepts().get(concept_id)


def get_concepts_by_section(section: Literal["Income Statement", "Balance Sheet", "Cash Flow"]) -> dict:
    """Return all concepts for a specific financial statement section."""
    return {
        k: v
        for k, v in load_core_concepts().items()
        if v.get("section") == section
    }


# ===========================================================================
# Live Extraction Engine (Phase 8C — real LLM calls)
# ===========================================================================

# System prompt: Tier 1 XBRL snippet is injected at call time via .format()
_EXTRACTION_SYSTEM_PROMPT = """\
You are an expert XBRL financial data extractor for annual reports and financial statements.

Extract ALL numerical financial line items visible in the content provided.
Map each item to the nearest IFRS concept from the list below using the EXACT concept ID.

IFRS CONCEPTS (use these exact IDs):
{xbrl_snippet}

RULES:
- Include EVERY financial figure you can identify.
- Use the original label text as it appears in the document — do not translate or rephrase.
- Set "xbrl_concept" to null if no concept is a confident match.
- For "value", preserve the full number as a string (e.g. "1,245,000" not "1.2M").
- Return ONLY a valid JSON array — no markdown fences, no preamble, no explanation.

OUTPUT FORMAT:
[
  {
    "label":        "<label as it appears in the document>",
    "value":        "<numeric value as string>",
    "unit":         "<currency or unit, e.g. HKD or %>",
    "period":       "<period or date, e.g. FY2024 or As at 31 Dec 2024>",
    "xbrl_concept": "<ifrs-full:ConceptId or null>"
  }
]"""


def _parse_json_response(content: str) -> list:
    """
    Robustly extract a JSON array from an LLM response string.

    Pre-sanitisation runs unconditionally before any parse attempt, stripping
    the leading BOM, whitespace, and markdown code fences that many models
    (Qwen, GPT-4, Gemini) add even when instructed not to.

    Parsing strategy (applied in order):
      1. Direct json.loads() — ideal: model returned clean JSON.
      2. Extract the body of any residual ```json … ``` fence.
      3. Greedy scan for the outermost [...] in the text.
         (Greedy * ensures nested arrays don't truncate the match.)
      4. Last-resort: bare single-object {…} wrapped in a list.

    Raises ValueError if no parseable JSON array can be recovered.
    """
    import re

    # ── Explicit pre-sanitisation ────────────────────────────────────────────
    # Strip BOM, then outer whitespace/newlines.
    content = content.lstrip("\ufeff").strip()
    # Remove leading ```json or ``` fence marker (and optional trailing newline).
    content = re.sub(r"^```(?:json)?\s*\n?", "", content, flags=re.IGNORECASE)
    # Remove trailing ``` fence marker (and optional leading whitespace/newline).
    content = re.sub(r"\n?\s*```\s*$", "", content)
    # Final strip after fence removal.
    content = content.strip()

    # 1. Direct parse — model returned clean JSON after sanitisation
    try:
        result = json.loads(content)
        if isinstance(result, list):
            return result
        # Some models wrap in a dict: {"line_items": [...]}
        if isinstance(result, dict):
            for key in ("line_items", "items", "data", "results", "extractions"):
                if isinstance(result.get(key), list):
                    return result[key]
    except json.JSONDecodeError:
        pass

    # 2. Residual fence — body of any remaining ```json ... ``` block
    fence_match = re.search(r"```(?:json)?\s*([\s\S]*?)```", content, re.IGNORECASE)
    if fence_match:
        try:
            result = json.loads(fence_match.group(1).strip())
            if isinstance(result, list):
                return result
        except json.JSONDecodeError:
            pass

    # 3. Greedy outermost array — captures full array including nested brackets.
    #    Non-greedy (*?) stops at the first ] in a nested structure;
    #    greedy (*) correctly matches first [ to the last ] in the string.
    array_match = re.search(r"\[([\s\S]*)\]", content)
    if array_match:
        try:
            result = json.loads("[" + array_match.group(1) + "]")
            if isinstance(result, list):
                return result
        except json.JSONDecodeError:
            pass

    # 4. Bare single object — LLM returned {...} without array wrapper
    obj_match = re.search(r"\{[\s\S]*\}", content)
    if obj_match:
        try:
            result = json.loads(obj_match.group(0))
            if isinstance(result, dict):
                return [result]
        except json.JSONDecodeError:
            pass

    raise ValueError(
        f"Could not extract a JSON array from the LLM response. "
        f"First 300 chars of response: {content[:300]!r}"
    )


def _extract_token_counts(response, prompt_text: str = "", response_text: str = "") -> tuple:
    """
    Extract input/output token counts from a LangChain AIMessage response.
    Priority: usage_metadata → response_metadata → chars/4 heuristic fallback.

    Returns:
        (input_tokens: int, output_tokens: int)
    """
    # LangChain 0.3+: usage_metadata on the AIMessage
    if hasattr(response, "usage_metadata") and response.usage_metadata:
        meta    = response.usage_metadata
        in_tok  = meta.get("input_tokens")  or meta.get("prompt_tokens")  or 0
        out_tok = meta.get("output_tokens") or meta.get("completion_tokens") or 0
        if in_tok or out_tok:
            return int(in_tok), int(out_tok)

    # Older LangChain / some providers use response_metadata
    if hasattr(response, "response_metadata") and response.response_metadata:
        usage   = (
            response.response_metadata.get("usage")
            or response.response_metadata.get("token_usage")
            or {}
        )
        in_tok  = usage.get("input_tokens")  or usage.get("prompt_tokens")  or 0
        out_tok = usage.get("output_tokens") or usage.get("completion_tokens") or 0
        if in_tok or out_tok:
            return int(in_tok), int(out_tok)

    # Heuristic fallback: chars / 4
    return max(len(prompt_text) // 4, 10), max(len(response_text) // 4, 10)


def _extract_page_text_fitz(pdf_path: str, page_num: int, paths: dict) -> str:
    """
    Extract raw text from one PDF page.
    Tries fitz (PyMuPDF) first; falls back to cached page_texts.json.
    Returns empty string if both sources fail.
    """
    # Primary: fitz (fast, accurate)
    try:
        import fitz
        doc  = fitz.open(pdf_path)
        page = doc[page_num - 1]
        text = page.get_text("text").strip()
        doc.close()
        if text:
            return text
    except Exception as e:
        logger.warning(f"[xbrl_engine] fitz text extraction failed for page {page_num}: {e}")

    # Fallback: read from page_texts.json written by LibraryManager during ingest
    page_texts_path = paths.get("page_texts", "")
    if page_texts_path and os.path.exists(page_texts_path):
        try:
            with open(page_texts_path, encoding="utf-8") as f:
                return json.load(f).get(str(page_num), "")
        except Exception as e:
            logger.warning(f"[xbrl_engine] page_texts.json read failed: {e}")

    return ""


def extract_page_live(
    img_path: str,
    pdf_path: str,
    page_num: int,
    page_type: Literal["text", "vision"],
    llm,
    paths: dict | None = None,
) -> tuple:
    """
    Extract financial line items from one PDF page using a real LLM call.

    Routing:
        "text"   → extracts page text with fitz → text-only LLM call (cheaper)
        "vision" → base64-encodes the PNG      → multimodal LLM call (qwen-vl-max etc.)

    Applies rapidfuzz XBRL tagging (Tier 3) as post-processing — zero extra API cost.

    Args:
        img_path:  Path to the rendered PNG (required for vision mode).
        pdf_path:  Path to the original PDF (used for text extraction in text mode).
        page_num:  1-indexed page number.
        page_type: "text" or "vision" (output of classify_page).
        llm:       Pre-built LangChain ChatModel. Must be the vision model for vision pages.
        paths:     Optional resolve_paths() dict from LibraryManager (for metadata + text cache).

    Returns:
        (result_dict, input_tokens: int, output_tokens: int)

    Raises:
        FileNotFoundError  — vision page requested but image not on disk.
        ValueError         — LLM returned no parseable JSON.
        Exception          — any other LLM or network error (caller handles).
    """
    import base64
    from langchain_core.messages import HumanMessage, SystemMessage

    paths = paths or {}

    # Inject Tier 1 XBRL concepts into the system prompt
    system_prompt = _EXTRACTION_SYSTEM_PROMPT.format(xbrl_snippet=render_prompt_snippet())

    # -----------------------------------------------------------------------
    # Build the user message
    # -----------------------------------------------------------------------
    if page_type == "vision":
        if not os.path.exists(img_path):
            raise FileNotFoundError(
                f"Page {page_num} image not found at {img_path!r}. "
                "Render pages in the Visual Lab first, or switch to text mode."
            )
        with open(img_path, "rb") as f:
            b64_image = base64.b64encode(f.read()).decode("utf-8")

        user_message = HumanMessage(content=[
            {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{b64_image}"}},
            {"type": "text",      "text": "Extract all financial line items. Return ONLY the JSON array."},
        ])
        # Approximate prompt length for token heuristic (image ≈ base64 size / 4)
        prompt_text = system_prompt + f"[image encoded: ~{len(b64_image) // 4} equiv-tokens]"

    else:  # text mode
        page_text = _extract_page_text_fitz(pdf_path, page_num, paths)
        if not page_text:
            raise ValueError(
                f"No text could be extracted from page {page_num}. "
                "Try vision mode, or render the page image in the Visual Lab first."
            )
        user_message = HumanMessage(content=(
            f"Extract all financial line items from the following document page text.\n\n"
            f"--- PAGE {page_num} ---\n{page_text}\n---\n\n"
            "Return ONLY the JSON array."
        ))
        prompt_text = system_prompt + page_text

    # -----------------------------------------------------------------------
    # LLM call
    # -----------------------------------------------------------------------
    messages      = [SystemMessage(content=system_prompt), user_message]
    response      = llm.invoke(messages)
    response_text = response.content if hasattr(response, "content") else str(response)

    # -----------------------------------------------------------------------
    # Parse + tag
    # -----------------------------------------------------------------------
    raw_items    = _parse_json_response(response_text)
    tagged_items = tag_line_items(raw_items)
    tag_stats    = summarise_tagging(tagged_items)

    in_tok, out_tok = _extract_token_counts(response, prompt_text, response_text)

    result = {
        "_meta": {
            "source_doc":        paths.get("doc_id", "unknown"),
            "display_name":      paths.get("display_name", ""),
            "page":              page_num,
            "extraction_method": "vision_llm" if page_type == "vision" else "text_llm",
            "page_type_routed":  page_type,
            "image_available":   os.path.exists(img_path),
            "xbrl_tagged":       f"{tag_stats['tagged']}/{tag_stats['total']} concepts",
            "input_tokens":      in_tok,
            "output_tokens":     out_tok,
            "extraction_status": "live_ok",
        },
        "line_items": tagged_items,
    }
    return result, in_tok, out_tok
