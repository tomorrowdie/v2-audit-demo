"""
Audit Engine - Semantic Comparison & Entity Extraction
Extracted from the 661-line document_comparison_rag.py monolith.

Responsibilities:
- Entity extraction from document text
- Semantic section-by-section comparison (Error Detection + Variance YoY)
- Entity-level cross-checking
- JSON response parsing from LLM output

No Streamlit imports here. Pure business logic.
"""
import json
import logging
from typing import Dict, List
from dataclasses import dataclass, asdict

from core.auth.registry import build_llm
from config import (
    ENTITY_ANALYSIS_MAX_CHARS,
    SECTION_COMPARISON_MAX_CHARS,
)

logger = logging.getLogger(__name__)


# --- Data Model ---

@dataclass
class RiskItem:
    """Structured risk audit item"""
    risk_level: str       # CRITICAL, WARNING, INFO
    category: str         # Financial, Entity, Translation, Logic
    source_section: str   # Where error was found in source
    source_text: str      # Original text from source
    target_text: str      # Mismatched text from target
    error_description: str
    correction_needed: str
    confidence: str       # HIGH, MEDIUM, LOW

    def to_dict(self):
        return asdict(self)


# --- JSON Parsing ---

def _parse_json_array(text: str) -> list:
    """
    Extract a JSON array from LLM output.
    Handles markdown-wrapped responses like ```json [...] ```.
    Returns empty list on failure instead of raising.
    """
    # Strip markdown code fences if present
    cleaned = text.strip()
    if cleaned.startswith("```"):
        lines = cleaned.split("\n")
        # Remove first line (```json) and last line (```)
        inner_lines = []
        for line in lines[1:]:
            if line.strip() == "```":
                break
            inner_lines.append(line)
        cleaned = "\n".join(inner_lines).strip()

    start = cleaned.find('[')
    end = cleaned.rfind(']')
    if start != -1 and end > start:
        try:
            return json.loads(cleaned[start:end + 1])
        except json.JSONDecodeError as e:
            logger.warning(f"JSON parse error: {e}")
    return []


def _parse_json_object(text: str) -> dict:
    """Extract a JSON object from LLM output. Returns empty dict on failure."""
    cleaned = text.strip()
    if cleaned.startswith("```"):
        lines = cleaned.split("\n")
        inner_lines = []
        for line in lines[1:]:
            if line.strip() == "```":
                break
            inner_lines.append(line)
        cleaned = "\n".join(inner_lines).strip()

    start = cleaned.find('{')
    end = cleaned.rfind('}')
    if start != -1 and end > start:
        try:
            return json.loads(cleaned[start:end + 1])
        except json.JSONDecodeError as e:
            logger.warning(f"JSON parse error: {e}")
    return {}


def _make_llm(provider: str, api_key: str, model: str):
    """Build an LLM via the unified registry."""
    return build_llm(provider=provider, api_key=api_key, model=model)


# --- Entity Extraction ---

def extract_key_entities(
    text: str,
    api_provider: str,
    api_key: str,
    model: str,
) -> Dict:
    """
    Extract critical entities (stock codes, financials, dates, etc.)
    from document text using the LLM.
    Returns dict with categories. Returns empty dict on failure.
    """
    try:
        llm = _make_llm(api_provider, api_key, model)
        text_for_analysis = text[:ENTITY_ANALYSIS_MAX_CHARS]

        prompt = f"""Analyze this document and extract CRITICAL information in JSON format.
Focus on:
1. Stock codes / Company identifiers
2. Financial amounts with currency (e.g., "RMB 245 billion")
3. Dates and date ranges
4. Rule numbers or regulations (e.g., "13.10")
5. Named entities (people, companies)
6. Count/quantities (e.g., "1,602 cases")
7. Categories or classifications

Return ONLY valid JSON with this structure:
{{
    "stock_codes": ["code1", "code2"],
    "financial_items": [{{"amount": "value", "currency": "type", "context": "description"}}],
    "dates": ["date1", "date2"],
    "rules": ["13.10", "13.09"],
    "named_entities": ["entity1", "entity2"],
    "quantities": [{{"value": "number", "unit": "type", "context": "description"}}],
    "key_sections": ["section1 description", "section2 description"]
}}

DOCUMENT TEXT:
{text_for_analysis}

JSON OUTPUT:"""

        response = llm.invoke(prompt)
        entities = _parse_json_object(response.content)
        if not entities:
            logger.warning("Entity extraction returned empty result")
        return entities

    except Exception as e:
        logger.error(f"Error extracting entities: {e}")
        return {}


# --- Prompts ---

_VARIANCE_PROMPT = """You are a Senior Financial Analyst. Compare the Reference (Old Year) vs Target (New Year).

**GOAL:** Identify MATERIAL CHANGES only. Ignore "Wording Polish".

**SOURCE (Reference):** {source}
**TARGET (New):** {target}

**FILTERING RULES:**
1. REPORT (High Priority):
   - Any number change (Revenue, Profit, Dates, Quantities).
   - Any Entity change (Director names, Stock codes, Subsidiaries).
   - Meaning Reversal (e.g., "Outlook is positive" -> "Outlook is negative").

2. IGNORE (Noise):
   - Rewording that means the same thing (e.g., "We grew 5%" vs "Growth was 5%").
   - Formatting changes, page numbers, headers/footers.
   - General marketing fluff rewrites.

**CRITICAL REQUIREMENTS:**
- Return ONLY a valid JSON array. Do NOT include any text before or after the JSON.
- Each object must have: "risk_level", "category", "source_text", "target_text", "error_description", "correction_needed", "confidence"
- If no variances found, return an empty array: []
- Ensure all JSON strings are properly escaped.

**EXAMPLE OUTPUT (if variances found):**
[
    {{
        "risk_level": "WARNING",
        "category": "Financial",
        "source_text": "Profit: $100m",
        "target_text": "Profit: $120m",
        "error_description": "Net profit increased by 20%",
        "correction_needed": "Verify against financial statements",
        "confidence": "HIGH"
    }}
]

RESPOND WITH ONLY THE JSON ARRAY, nothing else."""


_ERROR_DETECTION_PROMPT = """You are a Proofreader checking a Draft against a Source.
Find LOGICAL ERRORS and TRANSLATION MISTAKES.

**SOURCE (Truth):** {source}
**TARGET (Draft):** {target}

**INSTRUCTIONS:**
- Ignore valid updates (like 2023->2024).
- Only report mistranslations, logic errors, or missing critical info.

**CRITICAL REQUIREMENTS:**
- Return ONLY a valid JSON array. Do NOT include any text before or after the JSON.
- Each object must have: "risk_level", "category", "source_text", "target_text", "error_description", "correction_needed", "confidence"
- If no errors found, return an empty array: []
- Ensure all JSON strings are properly escaped.

**EXAMPLE OUTPUT (if errors found):**
[
    {{
        "risk_level": "WARNING",
        "category": "Translation",
        "source_text": "Original text here",
        "target_text": "Incorrect translation here",
        "error_description": "Description of the error",
        "correction_needed": "What should be changed",
        "confidence": "HIGH"
    }}
]

RESPOND WITH ONLY THE JSON ARRAY, nothing else."""


# --- Section Comparison ---

def semantic_section_comparison(
    source_section: str,
    target_section: str,
    source_entities: Dict,
    target_entities: Dict,
    api_provider: str,
    api_key: str,
    model: str,
    audit_mode: str = "Error Detection",
) -> List[RiskItem]:
    """
    Compare one source section against one target section using the LLM.
    Returns a list of RiskItem findings.
    """
    try:
        llm = _make_llm(api_provider, api_key, model)

        source_trimmed = source_section[:SECTION_COMPARISON_MAX_CHARS]
        target_trimmed = target_section[:SECTION_COMPARISON_MAX_CHARS]

        if audit_mode == "Variance Analysis (YoY)":
            prompt = _VARIANCE_PROMPT.format(source=source_trimmed, target=target_trimmed)
        else:
            prompt = _ERROR_DETECTION_PROMPT.format(source=source_trimmed, target=target_trimmed)

        response = llm.invoke(prompt)
        items = _parse_json_array(response.content)

        if not items:
            return []

        return [
            RiskItem(
                risk_level=item.get("risk_level", "WARNING"),
                category=item.get("category", "Other"),
                source_section="Document A",
                source_text=item.get("source_text", ""),
                target_text=item.get("target_text", ""),
                error_description=item.get("error_description", ""),
                correction_needed=item.get("correction_needed", ""),
                confidence=item.get("confidence", "MEDIUM"),
            )
            for item in items
        ]

    except Exception as e:
        logger.error(f"Error comparing sections: {e}")
        return [
            RiskItem(
                risk_level="CRITICAL",
                category="System Error",
                source_section="Comparison Engine",
                source_text="",
                target_text="",
                error_description=f"LLM call failed: {e}",
                correction_needed="Verify API key is valid and LLM service is accessible.",
                confidence="HIGH",
            )
        ]


# --- Entity Comparison ---

def compare_entities(
    source_entities: Dict,
    target_entities: Dict,
) -> List[RiskItem]:
    """
    Compare extracted entity dicts between source and target.
    Flags stock code, date, and rule mismatches.
    """
    risks: List[RiskItem] = []

    # Stock codes
    source_codes = set(source_entities.get("stock_codes", []))
    target_codes = set(target_entities.get("stock_codes", []))
    for code in source_codes - target_codes:
        risks.append(RiskItem(
            risk_level="CRITICAL",
            category="Entity",
            source_section="Stock Code",
            source_text=code,
            target_text=str(target_codes) if target_codes else "NOT FOUND",
            error_description=f"Stock code mismatch: {code} not found in target",
            correction_needed=f"Should be: {code}",
            confidence="HIGH",
        ))

    # Dates
    source_dates = set(source_entities.get("dates", []))
    target_dates = set(target_entities.get("dates", []))
    for date in source_dates - target_dates:
        risks.append(RiskItem(
            risk_level="CRITICAL",
            category="Entity",
            source_section="Date",
            source_text=date,
            target_text=str(target_dates - source_dates) if (target_dates - source_dates) else "MISSING",
            error_description=f"Date mismatch: {date} not found in target",
            correction_needed=f"Should be: {date}",
            confidence="MEDIUM",
        ))

    # Rules
    source_rules = set(source_entities.get("rules", []))
    target_rules = set(target_entities.get("rules", []))
    for rule in source_rules - target_rules:
        risks.append(RiskItem(
            risk_level="CRITICAL",
            category="Entity",
            source_section="Regulation",
            source_text=f"Rule {rule}",
            target_text=str(target_rules) if target_rules else "NOT FOUND",
            error_description=f"Rule number mismatch: {rule} not found in target",
            correction_needed=f"Should be: {rule}",
            confidence="HIGH",
        ))

    return risks
