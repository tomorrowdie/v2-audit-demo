# 🦙 Running Enhanced RAG Chatbot with Ollama (Local LLMs)

## 📋 Overview

This guide shows you how to add **Ollama support** to your **Enhanced RAG Chatbot** (with IPO-level features).

### ✨ Why Ollama?
- ✅ **100% FREE** - No API costs
- ✅ **100% Private** - Data stays on your machine
- ✅ **Works Offline** - No internet needed
- ✅ **Keep IPO Features** - Financial detection, page tracking, metadata

### ⚠️ Important Notes
- Your enhanced RAG **already has free local embeddings** built-in! ✅
- You only need to add Ollama support for the **chat LLM**
- Recommend models with **32K+ context** for best results

---

## 🎯 What You Need

### 1. Install Ollama
```bash
# Download from: https://ollama.ai/
# Or install via:
curl -fsSL https://ollama.com/install.sh | sh
```

### 2. Pull Recommended Models
```bash
# RECOMMENDED: Models with large context
ollama pull qwen2.5:14b         # 128K context - BEST for RAG
ollama pull deepseek-r1:14b     # 32K context - Good reasoning
ollama pull llama3.2:3b         # 128K context - Fast & efficient

# AVOID: Small context models (not good for RAG)
# ollama pull deepseek-r1:4k    # Only 4K - Too limited!
```

### 3. Verify Installation
```bash
ollama list
ollama run qwen2.5:14b "Hello, test message"
```

---

## 🔧 Code Modifications

### **Step 1: Update Imports**

Add these imports at the top of `rag_chatbot.py` (around line 11):

```python
from langchain_community.chat_models import ChatOllama
```

---

### **Step 2: Add Ollama Models Configuration**

Add this after `GEMINI_MODELS` dictionary (around line 54):

```python
# Ollama Models Configuration (Local LLMs)
OLLAMA_MODELS = {
    'qwen2.5:14b': {
        'name': 'Qwen 2.5 14B',
        'description': 'Excellent for RAG, 128K context',
        'tier': 'recommended',
        'context_window': 131072
    },
    'deepseek-r1:14b': {
        'name': 'DeepSeek-R1 14B',
        'description': 'Strong reasoning, 32K context',
        'tier': 'advanced',
        'context_window': 32768
    },
    'llama3.2:3b': {
        'name': 'Llama 3.2 3B',
        'description': 'Fast and efficient, 128K context',
        'tier': 'economy',
        'context_window': 131072
    },
    'mistral:7b': {
        'name': 'Mistral 7B',
        'description': 'Balanced performance, 32K context',
        'tier': 'standard',
        'context_window': 32768
    }
}
```

---

### **Step 3: Update `get_conversational_chain()`**

Replace the `get_conversational_chain()` function (around line 291):

```python
def get_conversational_chain(api_key, api_type="gemini", model_id=None):
    """
    Enhanced prompt template with IPO-level analysis capability
    Supports Gemini, Claude, and Ollama
    """
    prompt_template = """
    You are an AI assistant with expertise in document analysis. Use the provided context to answer questions accurately and comprehensively.

    Instructions:
    - Provide detailed answers based strictly on the context
    - If the answer spans multiple sections, synthesize the information coherently
    - If the answer is not in the context, clearly state "The answer is not available in the provided context"
    - When citing information, reference specific sections or page numbers when available
    - For numerical data, be precise and include units/context
    - Identify any patterns, trends, or inconsistencies across different sections
    - Structure complex answers with clear organization

    Context:
    {context}

    Question: {question}

    Detailed Answer:
    """

    if api_type.lower() == "ollama":
        # Use Ollama local models
        default_model = "qwen2.5:14b"
        selected_model = model_id if model_id else default_model

        model = ChatOllama(
            model=selected_model,
            temperature=0.3,
        )
        
    elif api_type.lower() == "claude":
        # Use Claude (existing code)
        default_model = "claude-3-5-sonnet-20241022"
        selected_model = model_id if model_id else default_model

        model = ChatAnthropic(
            model=selected_model,
            anthropic_api_key=api_key,
            temperature=0.3,
            max_tokens=4096
        )
    else:
        # Use Gemini (existing code)
        default_model = "gemini-2.5-flash"
        selected_model = model_id if model_id else default_model

        model = ChatGoogleGenerativeAI(
            model=selected_model,
            google_api_key=api_key,
            temperature=0.3,
            convert_system_message_to_human=True
        )

    prompt = PromptTemplate(
        template=prompt_template,
        input_variables=["context", "question"]
    )

    chain = load_qa_chain(
        model,
        chain_type="stuff",
        prompt=prompt
    )

    return chain
```

---

### **Step 4: Update UI - API Selection**

In `show_page()` function, update the API selection (around line 424):

```python
# API Selection
st.markdown("---")
st.subheader("🔌 Select AI API for Chat")

api_type = st.radio(
    "Choose your AI provider for answering questions:",
    ["Google Gemini", "Anthropic Claude", "Ollama (Local)"],  # Add Ollama
    key="rag_api_selector",
    horizontal=True
)

# Convert to internal format
if "Gemini" in api_type:
    api_type = "gemini"
elif "Claude" in api_type:
    api_type = "claude"
else:
    api_type = "ollama"
```

---

### **Step 5: Update API Key Handling**

Update the API key section (around line 437):

```python
# API Key input
if api_type == "ollama":
    # Ollama doesn't need API key!
    st.success("✅ **Using Ollama** - No API key required! Running locally on your machine.")
    api_key = "ollama_local"  # Dummy key
    
elif api_type == "gemini":
    api_key_label = "🔑 Enter your Google Gemini API Key:"
    api_key_help = "Get your API key from: https://makersuite.google.com/app/apikey"
    
    api_key = st.text_input(
        api_key_label,
        type="password",
        key="rag_api_key_input",
        help=api_key_help,
        value=st.session_state.rag_api_key
    )
    
else:  # Claude
    api_key_label = "🔑 Enter your Claude API Key:"
    api_key_help = "Get your API key from: https://console.anthropic.com/"
    
    api_key = st.text_input(
        api_key_label,
        type="password",
        key="rag_api_key_input",
        help=api_key_help,
        value=st.session_state.rag_api_key
    )

if api_key and api_type != "ollama":
    st.session_state.rag_api_key = api_key
    if api_type == "gemini":
        st.session_state.rag_google_key = api_key
```

---

### **Step 6: Update Model Selection Logic**

Update the available models section (around line 485):

```python
# Get available models based on API type
if api_type == "claude":
    available_models = CLAUDE_MODELS
elif api_type == "ollama":
    available_models = OLLAMA_MODELS  # New!
else:
    available_models = GEMINI_MODELS
```

---

### **Step 7: Update Info Messages**

Add helpful info for Ollama users (after embedding selection):

```python
# Info about Ollama
if api_type == "ollama":
    st.info("""
    🦙 **Ollama Mode - 100% Free & Private!**
    - ✅ No API costs
    - ✅ Data stays on your machine  
    - ✅ Works offline
    - ✅ Still uses local embeddings (free!)
    - ⚠️ Make sure Ollama is running: `ollama serve`
    """)
```

---

### **Step 8: Update Model Display**

The existing model selection UI will work automatically! Just make sure the model selection logic (Step 6) is updated.

---

## 🎯 Complete Setup Checklist

### Before You Start:
- [x] Enhanced RAG chatbot installed
- [ ] Ollama installed (`ollama --version` works)
- [ ] Good model pulled (`ollama pull qwen2.5:14b`)
- [ ] Ollama running (`ollama serve` in terminal)

### Code Changes:
- [ ] Add `ChatOllama` import
- [ ] Add `OLLAMA_MODELS` configuration
- [ ] Update `get_conversational_chain()` function
- [ ] Update API selection UI
- [ ] Update API key handling
- [ ] Update model selection logic
- [ ] Add Ollama info messages

### Testing:
- [ ] Can select "Ollama (Local)" option
- [ ] No API key required for Ollama
- [ ] Can see Ollama models (Qwen, DeepSeek, etc.)
- [ ] Documents process successfully (using local embeddings)
- [ ] Can ask questions and get answers
- [ ] Financial data detection still works 💰
- [ ] Page numbers still tracked 📖

---

## 💰 Cost Comparison

### Option 1: Enhanced RAG + Ollama (100% FREE!)
- **Embeddings**: FREE (local sentence-transformers)
- **Chat**: FREE (local Ollama)
- **Total**: **$0.00** ✅

### Option 2: Enhanced RAG + Claude
- **Embeddings**: FREE (local sentence-transformers)
- **Chat**: ~$0.003 per message (Claude Haiku)
- **Total**: ~$0.30 per 100 messages

### Option 3: Enhanced RAG + Gemini
- **Embeddings**: FREE (local sentence-transformers)
- **Chat**: Free tier available
- **Total**: $0 (within limits)

### Old Simple RAG + Google
- **Embeddings**: ~$0.50 per 100 pages
- **Chat**: ~$0.30 per 100 messages
- **Total**: ~$0.80 per 100 pages + 100 questions

---

## 📊 Model Recommendations

### For General Documents:
```bash
ollama pull qwen2.5:14b
```
- 128K context (excellent for RAG)
- Good balance of speed and quality
- **Recommended for most users**

### For Fast Processing:
```bash
ollama pull llama3.2:3b
```
- 128K context
- Very fast on CPU
- Good enough for most tasks

### For Complex Analysis:
```bash
ollama pull deepseek-r1:14b
```
- 32K context
- Strong reasoning capabilities
- Better for technical/financial docs

---

## 🚀 Usage Example

### 1. Start Ollama (in terminal):
```bash
ollama serve
```

### 2. Run Your App (in another terminal):
```bash
streamlit run app.py
```

### 3. Configure in UI:
- **Embedding**: Select "Local (Free - IPO Quality)" ✅
- **AI Provider**: Select "Ollama (Local)" ✅
- **Model**: Select "Qwen 2.5 14B" ✅
- **Overlap**: Select "25%" for general docs

### 4. Upload & Process:
- Upload PDFs in sidebar
- Click "Process Documents"
- **All processing is FREE and local!** ✅

### 5. Ask Questions:
- "What financial data is mentioned?"
- "Summarize the key findings"
- "What's on page 25?"

### 6. Enjoy IPO Features:
- 💰 Financial data auto-detected
- 📖 Page numbers tracked
- 📊 Numerical data highlighted
- 🎯 Rich metadata in sources

---

## 🆚 Ollama vs Cloud APIs

| Feature | Ollama (Local) | Claude API | Gemini API |
|---------|----------------|------------|------------|
| **Cost** | ✅ FREE | $0.003/msg | Free tier |
| **Privacy** | ✅ 100% Local | ☁️ Cloud | ☁️ Cloud |
| **Speed** | 🟡 Medium | ✅ Fast | ✅ Fast |
| **Quality** | ✅ Good | ✅✅ Excellent | ✅ Very Good |
| **Offline** | ✅ Yes | ❌ No | ❌ No |
| **Rate Limits** | ✅ None | ⚠️ Yes | ⚠️ Yes |
| **Setup** | 🟡 Requires install | ✅ API key only | ✅ API key only |

---

## ⚡ Performance Tips

### 1. Use GPU if Available
```python
# In get_conversational_chain(), add:
model = ChatOllama(
    model=selected_model,
    temperature=0.3,
    num_gpu=1,  # Use GPU
)
```

### 2. Adjust Context for Speed
For faster responses with large documents:
- Use **25% overlap** instead of 40%
- Smaller models are faster (llama3.2:3b)

### 3. First Run is Slower
- Ollama downloads model on first use
- Embeddings download on first use
- Subsequent runs are much faster!

---

## 🐛 Troubleshooting

### Issue: "Connection refused" or "Cannot connect to Ollama"
**Solution**:
```bash
# Start Ollama server in terminal:
ollama serve

# Keep this terminal open!
```

### Issue: "Model not found"
**Solution**:
```bash
# Pull the model first:
ollama pull qwen2.5:14b

# Verify it's installed:
ollama list
```

### Issue: "Out of memory"
**Solutions**:
- Use smaller model: `ollama pull llama3.2:3b`
- Close other applications
- Reduce chunk overlap to 25%

### Issue: "Slow responses"
**Solutions**:
- Use smaller model (3B instead of 14B)
- Enable GPU if available
- Check if Ollama is using CPU only

### Issue: "Poor answer quality"
**Solutions**:
- Use larger model: `qwen2.5:14b` or `deepseek-r1:14b`
- Increase overlap to 35% or 40%
- Check if you're retrieving enough chunks (default is 5)

---

## 🎓 Advanced Configuration

### Using Multiple Ollama Models

You can add more models to the configuration:

```python
OLLAMA_MODELS = {
    # Add your custom models:
    'codellama:13b': {
        'name': 'Code Llama 13B',
        'description': 'Specialized for code analysis',
        'tier': 'advanced',
        'context_window': 16384
    },
    'mixtral:8x7b': {
        'name': 'Mixtral 8x7B',
        'description': 'High performance, 32K context',
        'tier': 'advanced',
        'context_window': 32768
    },
    # ... existing models ...
}
```

### Customizing Temperature

For more creative answers:
```python
model = ChatOllama(
    model=selected_model,
    temperature=0.7,  # Higher = more creative
)
```

For more factual answers:
```python
model = ChatOllama(
    model=selected_model,
    temperature=0.1,  # Lower = more factual
)
```

---

## 🌟 Benefits of Ollama + Enhanced RAG

### You Get:
1. ✅ **100% FREE** - No API costs for embeddings OR chat
2. ✅ **100% Private** - All processing local
3. ✅ **IPO-Level Features** - Financial detection, page tracking, rich metadata
4. ✅ **Works Offline** - No internet needed
5. ✅ **No Rate Limits** - Process unlimited documents
6. ✅ **Good Quality** - Modern models are quite capable

### Perfect For:
- 📚 Research and study (no API costs!)
- 💼 Private/confidential documents (data stays local)
- 🧪 Testing and development (unlimited usage)
- 📖 Personal knowledge base (no recurring costs)
- 🎓 Learning about RAG/LLMs (experimentation friendly)

---

## 📞 Need Help?

### Quick Checks:
1. ✅ Is Ollama running? → `ollama serve`
2. ✅ Is model installed? → `ollama list`
3. ✅ Can model run? → `ollama run qwen2.5:14b "test"`
4. ✅ Is app running? → Check terminal for errors

### Still Having Issues?
- Check Ollama logs: Look at the `ollama serve` terminal
- Test embeddings separately: They should work automatically
- Try a different model: Some work better than others
- Check system resources: Ensure enough RAM/disk space

---

## 🎉 Summary

**With Ollama + Enhanced RAG, you get:**

✅ **100% Free operation** (no API costs)  
✅ **IPO-level document processing** (financial detection, page tracking)  
✅ **Privacy & security** (all local)  
✅ **No rate limits** (unlimited usage)  
✅ **Good quality** (modern local models)  
✅ **Rich metadata** (pages, financial data, numerical data)  

**All while keeping the enhanced features from your IPO Assistant!**

**Happy local LLM RAG-ing! 🦙🚀**
