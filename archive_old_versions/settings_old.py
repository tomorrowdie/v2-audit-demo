"""
Configuration Settings for IPO Publication AI Assistant
Central configuration for all application settings and constants.
"""

import os
from typing import Dict, Any


class AppConfig:
    """Application configuration settings"""

    # Application Information
    APP_NAME = "IPO Publication AI Assistant"
    APP_VERSION = "1.0.0"
    APP_DESCRIPTION = "AI-powered document analysis for IPO companies and financial publications"

    # API Configuration
    CLAUDE_API_TIMEOUT = 60
    CLAUDE_API_RETRY_ATTEMPTS = 3
    CLAUDE_MODEL = "claude-3-sonnet-20240229"
    CLAUDE_MAX_TOKENS = 4000
    CLAUDE_TEMPERATURE = 0.3

    # Document Processing
    MAX_FILE_SIZE_MB = 200
    SUPPORTED_FILE_TYPES = ['pdf']

    # Vector Store Configuration
    FAISS_INDEX_PATH = "faiss_index"
    EMBEDDING_MODEL = "sentence-transformers/all-MiniLM-L6-v2"

    # Chunking Configuration
    CHUNK_CONFIGS = {
        "large_documents": {
            "size": 12000,
            "overlap": 3000,
            "min_length": 200
        },
        "medium_documents": {
            "size": 8000,
            "overlap": 2000,
            "min_length": 150
        },
        "small_documents": {
            "size": 6000,
            "overlap": 1500,
            "min_length": 100
        }
    }

    # Document thresholds for chunking strategy
    LARGE_DOC_THRESHOLD = 150000  # characters
    MEDIUM_DOC_THRESHOLD = 75000  # characters

    # Search Configuration
    DEFAULT_SEARCH_K = 4
    MAX_SEARCH_K = 10
    MIN_SEARCH_K = 2

    # UI Configuration
    STREAMLIT_CONFIG = {
        "page_title": APP_NAME,
        "page_icon": "<â",
        "layout": "wide",
        "initial_sidebar_state": "expanded"
    }

    @classmethod
    def get_environment_config(cls) -> Dict[str, Any]:
        """Get configuration from environment variables"""
        return {
            "CLAUDE_API_KEY": os.getenv("CLAUDE_API_KEY", ""),
            "APP_PORT": int(os.getenv("APP_PORT", 8501)),
            "DEBUG_MODE": os.getenv("DEBUG_MODE", "False").lower() == "true",
            "MAX_FILE_SIZE": os.getenv("MAX_FILE_SIZE", f"{cls.MAX_FILE_SIZE_MB}MB"),
            "CHUNK_SIZE": int(os.getenv("CHUNK_SIZE", cls.CHUNK_CONFIGS["large_documents"]["size"])),
            "CHUNK_OVERLAP": int(os.getenv("CHUNK_OVERLAP", cls.CHUNK_CONFIGS["large_documents"]["overlap"]))
        }


class FinancialDocumentPatterns:
    """Patterns for detecting financial document sections"""

    SECTION_PATTERNS = {
        'financial_statements': [
            r'consolidated\s+statements?\s+of\s+operations',
            r'consolidated\s+balance\s+sheets?',
            r'consolidated\s+statements?\s+of\s+cash\s+flows?',
            r'income\s+statement',
            r'balance\s+sheet',
            r'cash\s+flow\s+statement',
            r'statement\s+of\s+stockholders?\s+equity'
        ],
        'mda': [
            r'management\'?s\s+discussion\s+and\s+analysis',
            r'md&a',
            r'results\s+of\s+operations',
            r'financial\s+condition\s+and\s+results\s+of\s+operations'
        ],
        'risk_factors': [
            r'risk\s+factors',
            r'principal\s+risks',
            r'key\s+risks'
        ],
        'business_overview': [
            r'business\s+overview',
            r'our\s+business',
            r'company\s+overview',
            r'description\s+of\s+business'
        ],
        'legal': [
            r'legal\s+proceedings',
            r'litigation',
            r'regulatory\s+matters'
        ],
        'governance': [
            r'corporate\s+governance',
            r'management',
            r'executive\s+compensation',
            r'board\s+of\s+directors'
        ]
    }

    FINANCIAL_INDICATORS = [
        r'\$[\d,]+\.?\d*\s*(million|billion|thousand)?',  # Dollar amounts
        r'revenue',
        r'net\s+income',
        r'gross\s+profit',
        r'operating\s+income',
        r'cash\s+flow',
        r'total\s+assets',
        r'stockholders?\s+equity',
        r'earnings\s+per\s+share',
        r'ebitda'
    ]

    NUMERICAL_PATTERNS = [
        r'\d+%',           # Percentages
        r'\$[\d,]+',       # Dollar amounts
        r'\b\d{1,3}(?:,\d{3})+\b',  # Large numbers with commas
        r'\b\d+\.\d+\b'    # Decimal numbers
    ]


class UIConstants:
    """UI strings and constants"""

    SAMPLE_QUESTIONS = {
        "Financial Analysis": [
            "What are the main revenue streams mentioned in this report?",
            "Compare the company's financial performance year-over-year",
            "What are the key financial metrics and ratios?"
        ],
        "Risk Assessment": [
            "What are the primary risk factors identified in this filing?",
            "What regulatory risks does the company face?",
            "Are there any litigation or legal risks mentioned?"
        ],
        "Compliance & Governance": [
            "What executive compensation information is disclosed?",
            "What are the corporate governance structures described?",
            "Are there any related party transactions mentioned?"
        ],
        "Business Operations": [
            "What is the company's competitive positioning?",
            "What are the main business segments or revenue sources?",
            "What growth strategies are outlined in the document?"
        ]
    }

    ERROR_MESSAGES = {
        "no_api_key": "Please enter your Claude API key to continue",
        "no_documents": "Please upload and process documents before asking questions",
        "processing_failed": "Failed to process documents. Please check your files and try again",
        "api_error": "Error communicating with Claude API. Please check your connection and try again",
        "no_results": "No relevant document sections found for your query. Try adjusting your search terms or filters"
    }

    SUCCESS_MESSAGES = {
        "documents_processed": "Documents processed successfully! You can now ask questions",
        "api_connected": "Claude API connection successful",
        "documents_cleared": "Processed documents cleared successfully"
    }


# Global configuration instance
config = AppConfig()
financial_patterns = FinancialDocumentPatterns()
ui_constants = UIConstants()