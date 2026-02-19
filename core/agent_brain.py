"""
V2 Auditor Brain - Router + Memory + Structured Output
Architecture: LangGraph State Machine with Intent Routing

Flow:
    [route] --audit--> [retrieve] -> [grade] -> [generate]
       |                                  |
       |                          (irrelevant)
       |                                  |
       |                          [transform_query] -> [retrieve] (max 2)
       |
       |---general--> [generate_chat]

Key V2 features:
- Intent Router via with_structured_output (guaranteed JSON)
- Chat history (multi-turn memory)
- Temperature 0.6 for Qwen 3 thinking mode
- ChatOpenAI via DashScope endpoint (not ChatTongyi)
- V6.5: Dynamic Path Loading (Reads from Vault, not hardcoded root folders)
"""
import os
import logging
from typing import List, Literal

from pydantic import BaseModel, Field
from typing_extensions import TypedDict

from langgraph.graph import StateGraph, END
from langchain_core.messages import HumanMessage, AIMessage
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.output_parsers import StrOutputParser

from core.auth.registry import build_llm
from config import (
    EMBEDDING_MODEL,
    AGENT_MAX_RETRIES,
    AGENT_RETRIEVER_K,
)

logger = logging.getLogger(__name__)

# --- Vector Store Imports ---
try:
    from langchain_community.vectorstores import FAISS
    from langchain_huggingface import HuggingFaceEmbeddings
except ImportError:
    from langchain_community.embeddings import HuggingFaceEmbeddings


# ============================================================
# 1. Schemas
# ============================================================

class RouterSchema(BaseModel):
    """Intent classification for user queries."""
    intent: Literal["audit", "general"] = Field(
        description="'audit' for document analysis/comparison/financial questions, "
                    "'general' for conversational/help/meta questions"
    )
    reasoning: str = Field(
        description="Brief explanation of why this intent was chosen"
    )


# ============================================================
# 2. Agent State
# ============================================================

class AgentState(TypedDict):
    question: str
    chat_history: List           # List[HumanMessage | AIMessage]
    documents: List[str]
    generation: str
    revision_count: int
    grade: str                   # 'relevant' or 'irrelevant'
    intent: str                  # 'audit' or 'general'
    thinking: str                # Router reasoning (for UI display)


# ============================================================
# 3. Runtime Config (set by process_query before each run)
# ============================================================

_runtime = {
    "provider": None,
    "api_key": None,
    "model": None,
    "doc_paths": None,  # V6.5: Dict containing 'doc1_index', 'doc1_text', etc.
}


def _get_brain_llm():
    """Get the agent's LLM using current runtime config via unified registry."""
    return build_llm(
        provider=_runtime["provider"] or "alibaba",
        api_key=_runtime["api_key"],
        model=_runtime["model"],
    )


# ============================================================
# 4. Node Workers
# ============================================================

def route(state: AgentState):
    """Node 0: The Router - classifies user intent via structured output."""
    print("[AGENT] Routing query...")
    question = state["question"]
    history = state.get("chat_history", [])

    # /chat override: bypass router entirely and force Chat Mode
    if question.strip().lower().startswith("/chat"):
        stripped = question.strip()[5:].lstrip()  # Remove "/chat" prefix
        print(f"[ROUTER] /chat override -> intent=general, question='{stripped}'")
        return {"intent": "general", "question": stripped, "thinking": "Manual /chat override"}

    llm = _get_brain_llm()
    if not llm:
        return {"intent": "general", "thinking": "Error: Could not initialize LLM"}

    # Use structured output for guaranteed JSON routing
    try:
        structured_llm = llm.with_structured_output(RouterSchema)
    except Exception as e:
        # Fallback: if structured output not supported, default to audit
        logger.warning(f"with_structured_output failed: {e}. Defaulting to audit intent.")
        return {"intent": "audit", "thinking": f"Structured output unavailable: {e}"}

    # Build recent history context
    history_context = "None"
    if history:
        recent = history[-6:]  # Last 6 turns max
        lines = []
        for m in recent:
            role = "User" if isinstance(m, HumanMessage) else "Assistant"
            # Strip thinking content from history (Qwen 3 requirement)
            content = m.content if len(m.content) < 500 else m.content[:500] + "..."
            lines.append(f"{role}: {content}")
        history_context = "\n".join(lines)

    prompt = ChatPromptTemplate.from_messages([
        ("system",
         "You are a router for a financial document audit system.\n"
         "Classify the user's intent:\n"
         '- "audit": Questions about document content, financial data, numbers, '
         "comparisons, or anything requiring document retrieval.\n"
         '- "general": Greetings, help requests, system questions, or '
         "conversational queries not about document content.\n\n"
         "Consider the conversation history for context.\n"
         "Return the output in JSON format."),
        ("human",
         "Conversation history:\n{history}\n\n"
         "Current question: {question}\n\n"
         "Classify the intent."),
    ])

    chain = prompt | structured_llm

    try:
        result = chain.invoke({"question": question, "history": history_context})
        print(f"[ROUTER] Intent: {result.intent} | Reason: {result.reasoning}")
        return {"intent": result.intent, "thinking": f"Router: {result.reasoning}"}
    except Exception as e:
        logger.error(f"Router error: {e}")
        # Default to audit on error (safer - will retrieve docs)
        return {"intent": "audit", "thinking": f"Router error (defaulting to audit): {e}"}


def retrieve(state: AgentState):
    """Node 1: The Librarian - retrieves chunks from FAISS vector store."""
    print(f"[AGENT] Retrieving for: {state['question']}")
    
    # V6.5: Resolve path dynamically from Vault or fallback to legacy
    doc_paths = _runtime.get("doc_paths") or {}
    index_path = doc_paths.get("doc1_index")
    
    if not index_path:
        # Fallback for backward compatibility or direct runs
        index_path = "comparison_doc1"

    print(f"[AGENT] Loading Index from: {index_path}")

    try:
        embeddings = HuggingFaceEmbeddings(model_name=EMBEDDING_MODEL)

        if not os.path.exists(index_path):
            return {"documents": [
                "No document database found. Please upload documents in the Upload tab first."
            ]}

        vectorstore = FAISS.load_local(
            index_path, embeddings, allow_dangerous_deserialization=True
        )
        retriever = vectorstore.as_retriever(search_kwargs={"k": AGENT_RETRIEVER_K})

        docs = retriever.invoke(state["question"])
        doc_texts = [d.page_content for d in docs]

        print(f"[SUCCESS] Retrieved {len(doc_texts)} chunks.")
        return {"documents": doc_texts}
    except Exception as e:
        logger.error(f"Retrieval failed: {e}")
        return {"documents": [f"Retrieval error: {e}"]}


def grade_documents(state: AgentState):
    """Node 2: The Inspector - grades document relevance with LLM."""
    print("[AGENT] Grading documents...")
    question = state["question"]
    docs = state["documents"]

    if not docs or docs[0].startswith(("No document", "Retrieval error")):
        return {"grade": "irrelevant"}

    llm = _get_brain_llm()
    if not llm:
        return {"grade": "irrelevant"}

    prompt = ChatPromptTemplate.from_template(
        "You are a strict financial document auditor grading relevance.\n\n"
        "User Question: {question}\n"
        "Document Content: {context}\n\n"
        "Does this document contain specific information to answer the question?\n"
        "Reply ONLY with 'YES' or 'NO'."
    )
    chain = prompt | llm | StrOutputParser()

    context = docs[0][:2000]
    try:
        score = chain.invoke({"question": question, "context": context}).strip().upper()
        print(f"[GRADER] Score: {score}")
        return {"grade": "relevant" if "YES" in score else "irrelevant"}
    except Exception as e:
        logger.error(f"Grader error: {e}")
        return {"grade": "irrelevant"}


def generate(state: AgentState):
    """Node 3: The Writer - generates answer from retrieved context + history."""
    print("[AGENT] Generating answer...")
    question = state["question"]
    docs = state["documents"]
    history = state.get("chat_history", [])

    llm = _get_brain_llm()
    if not llm:
        return {"generation": "Error: Could not initialize LLM."}

    # Build history snippet for context continuity
    history_text = _format_history(history)

    prompt = ChatPromptTemplate.from_template(
        "You are a financial document analyst.\n\n"
        "Conversation history:\n{history}\n\n"
        "Document context:\n{context}\n\n"
        "Answer the question: {question}\n\n"
        "Requirements:\n"
        "- Base your answer ONLY on the provided document context.\n"
        "- If the context doesn't contain the answer, say "
        '"I could not find this information in the uploaded documents."\n'
        "- Quote relevant text from the context to support your answer.\n"
        "- Be precise with numbers, dates, and financial figures."
    )
    chain = prompt | llm | StrOutputParser()
    context = "\n\n".join(docs)

    try:
        answer = chain.invoke({
            "question": question,
            "context": context,
            "history": history_text,
        })
        return {"generation": answer}
    except Exception as e:
        logger.error(f"Generate error: {e}")
        return {"generation": f"Error generating answer: {e}"}


def generate_chat(state: AgentState):
    """Node 3b: General conversation handler (no document retrieval)."""
    print("[AGENT] Generating chat response...")
    question = state["question"]
    history = state.get("chat_history", [])

    llm = _get_brain_llm()
    if not llm:
        return {"generation": "Error: Could not initialize LLM."}

    history_text = _format_history(history)

    prompt = ChatPromptTemplate.from_template(
        "You are a helpful financial document audit assistant.\n\n"
        "Conversation history:\n{history}\n\n"
        "User: {question}\n\n"
        "Respond helpfully. If the user asks about document content, "
        "suggest they ask a specific question so you can search the uploaded documents."
    )
    chain = prompt | llm | StrOutputParser()

    try:
        answer = chain.invoke({"question": question, "history": history_text})
        return {"generation": answer}
    except Exception as e:
        return {"generation": f"Error: {e}"}


def transform_query(state: AgentState):
    """Node 4: The Strategist - rewrites queries that found irrelevant docs."""
    print("[AGENT] Rewriting query...")
    question = state["question"]

    llm = _get_brain_llm()
    if not llm:
        return {"question": question, "revision_count": state.get("revision_count", 0) + 1}

    prompt = ChatPromptTemplate.from_template(
        "The search for '{question}' in a financial document returned no relevant results.\n"
        "Suggest a better search query. Consider:\n"
        "- Using specific financial terms\n"
        "- Including date ranges or fiscal years\n"
        "- Using company/entity names\n"
        "Reply ONLY with the new query text."
    )
    chain = prompt | llm | StrOutputParser()

    try:
        new_query = chain.invoke({"question": question}).strip()
        print(f"[STRATEGIST] New query: {new_query}")
        return {"question": new_query, "revision_count": state.get("revision_count", 0) + 1}
    except Exception as e:
        logger.warning(f"Query rewrite failed: {e}")
        return {"question": question, "revision_count": state.get("revision_count", 0) + 1}


# ============================================================
# 5. Helpers
# ============================================================

def _format_history(history: list, max_turns: int = 6) -> str:
    """Format chat history for prompt injection. Strips thinking content."""
    if not history:
        return "None"
    recent = history[-max_turns:]
    lines = []
    for m in recent:
        role = "User" if isinstance(m, HumanMessage) else "Assistant"
        lines.append(f"{role}: {m.content}")
    return "\n".join(lines)


# ============================================================
# 6. Decision Functions
# ============================================================

def route_by_intent(state: AgentState) -> Literal["retrieve", "generate_chat"]:
    """Route based on classified intent."""
    if state.get("intent") == "audit":
        return "retrieve"
    return "generate_chat"


def decide_after_grade(state: AgentState) -> Literal["transform_query", "generate"]:
    """Decide whether to generate or rewrite after grading."""
    if state.get("grade") == "relevant":
        print("[DECISION] Docs relevant -> Generate")
        return "generate"
    if state.get("revision_count", 0) < AGENT_MAX_RETRIES:
        print("[DECISION] Docs irrelevant -> Rewrite")
        return "transform_query"
    print("[DECISION] Max retries reached -> Generate anyway")
    return "generate"


# ============================================================
# 7. Build Graph
# ============================================================

workflow = StateGraph(AgentState)

# Add nodes
workflow.add_node("route", route)
workflow.add_node("retrieve", retrieve)
workflow.add_node("grade", grade_documents)
workflow.add_node("generate", generate)
workflow.add_node("generate_chat", generate_chat)
workflow.add_node("transform_query", transform_query)

# Entry point
workflow.set_entry_point("route")

# Route -> audit path OR chat path
workflow.add_conditional_edges(
    "route",
    route_by_intent,
    {
        "retrieve": "retrieve",
        "generate_chat": "generate_chat",
    },
)

# Audit path: retrieve -> grade -> (generate | rewrite -> retrieve)
workflow.add_edge("retrieve", "grade")
workflow.add_conditional_edges(
    "grade",
    decide_after_grade,
    {
        "transform_query": "transform_query",
        "generate": "generate",
    },
)
workflow.add_edge("transform_query", "retrieve")
workflow.add_edge("generate", END)

# Chat path
workflow.add_edge("generate_chat", END)

agent_app = workflow.compile()


# ============================================================
# 8. Public API (called by app.py)
# ============================================================

def process_query(
    question: str,
    chat_history: list = None,
    provider: str = None,
    api_key: str = None,
    model: str = None,
    doc_paths: dict = None,  # V6.5: Receive paths from app.py
) -> dict:
    """
    Main entry point for the Auditor Brain.

    Args:
        question: The user's question.
        chat_history: List of HumanMessage/AIMessage from previous turns.
        provider: Registry provider key (e.g. 'alibaba', 'openai').
        api_key: API key (falls back to env var).
        model: Model name (falls back to provider default).
        doc_paths: Dict with 'doc1_index' etc. (Passed from Vault)

    Returns:
        dict with keys: generation, intent, thinking, chat_history
    """
    # Set runtime config for node workers
    _runtime["provider"] = provider or "alibaba"
    _runtime["api_key"] = api_key
    _runtime["model"] = model
    _runtime["doc_paths"] = doc_paths

    if chat_history is None:
        chat_history = []

    inputs = {
        "question": question,
        "chat_history": chat_history,
        "documents": [],
        "generation": "",
        "revision_count": 0,
        "grade": "",
        "intent": "",
        "thinking": "",
    }

    # Run the graph
    result = {}
    for output in agent_app.stream(inputs):
        for node_name, node_output in output.items():
            result.update(node_output)

    # Build updated history (strip reasoning_content per Qwen 3 requirement)
    updated_history = list(chat_history)
    updated_history.append(HumanMessage(content=question))
    generation = result.get("generation", "")
    updated_history.append(AIMessage(content=generation))

    # Estimate token usage (chars / 4 heuristic)
    # Input: user question + any retrieved document chunks
    input_chars  = len(question) + sum(len(str(d)) for d in result.get("documents", []))
    output_chars = len(generation)
    est_input_tokens  = max(input_chars  // 4, 10)
    est_output_tokens = max(output_chars // 4, 10)

    return {
        "generation":     generation,
        "intent":         result.get("intent", "unknown"),
        "thinking":       result.get("thinking", ""),
        "chat_history":   updated_history,
        "input_tokens":   est_input_tokens,
        "output_tokens":  est_output_tokens,
    }


if __name__ == "__main__":
    print("--- Testing V2 Agent Brain ---")
    # Quick test
    result = process_query("What is the total revenue?")
    print(f"\nIntent: {result['intent']}")
    print(f"Thinking: {result['thinking']}")
    print(f"Answer: {result['generation']}")

    # Follow-up test (memory)
    result2 = process_query(
        "Is that higher than last year?",
        chat_history=result["chat_history"],
    )
    print(f"\nFollow-up Intent: {result2['intent']}")
    print(f"Follow-up Answer: {result2['generation']}")