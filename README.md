# 3-Tier Travel Reimbursement Approval Agent MVP

This repository contains a modular, runnable prototype of an AI-assisted **Travel Reimbursement Approval Agent** designed using a clean, decoupled 3-tier architecture.

## Architecture

The project is structured into three distinct layers to ensure strict separation of concerns, portability, and ease of testing:
1. **Layer 1: Service Layer (`src/1_service_layer/`)**: Houses structural data sanitization, schema validation rules, and Bearer authentication checking. Includes FastAPI routes and CLI portals.
2. **Layer 2: LangGraph Layer (`src/2_langgraph_layer/`)**: Manages state-machine transitions and coordinating steps (`validate` -> `call_tools` -> `reason`). Features a **Dual-Mode LLM Client** that calls API models when credentials exist, and falls back to a rule-based engine when offline.
3. **Layer 3: MCP Layer (`src/3_mcp_layer/`)**: Hosts compliance lookup and per-diem limit math engines. Exposes these utilities through a Model Context Protocol (MCP) server over standard I/O (stdio).

---

## Getting Started

### 1. Prerequisites & Environment Setup
Ensure you have Python 3.10+ installed. Run the following commands to create and set up the local virtual environment:

```bash
# Create Python virtual environment
python -m venv .venv

# Activate virtual environment (Windows)
.venv\Scripts\activate

# Activate virtual environment (macOS/Linux)
source .venv/bin/activate

# Install dependencies
pip install -r requirements.txt
```

### 2. Live LLM Configuration (Optional)
The reasoning agent is configured to use Hugging Face's **Qwen2.5-VL-7B-Instruct** model as the primary LLM provider. You can configure the API token using environment variables:

```bash
# For Hugging Face Qwen2.5-VL-7B-Instruct (Primary)
set HUGGINGFACE_API_KEY=your_key_here

# For Google Gemini
set GEMINI_API_KEY=your_key_here

# For Anthropic Claude
set ANTHROPIC_API_KEY=your_key_here

# For Groq Llama
set GROQ_API_KEY=your_key_here
```
*Note: If the Hugging Face API call is offline (as in sandboxed test runs) or fails, the agent automatically falls back to the **Fallback Mock Reasoning Engine** to run evaluations deterministically.*

### 3. Dify RAG Knowledge Base Configuration (Optional)
To perform **Hybrid Search (Sparse-Dense)** retrieve operations from a hosted Dify Knowledge Base dataset:
1. Export the Dify variables in your terminal:
   ```bash
   set DIFY_API_KEY=dataset-your_dify_key_here
   set DIFY_DATASET_ID=your_dataset_uuid_here
   ```
2. If Dify coordinates are not configured or the network is offline, the MCP retriever automatically indexes the local policy markdown files using an **in-process local Hybrid Search engine** (combining TF-IDF keyword overlap with character 3-gram Jaccard fuzzy similarity):
   - [travel_policy.md](travel_policy.md)
   - [expense_limits.md](expense_limits.md)
   - [approval_matrix.md](approval_matrix.md)

---

## How to Run

### Option A: Run the Local Claims Benchmark (Dry Run)
You can evaluate all mock test scenarios in `mock_data/claims.json` instantly without running a server:

```bash
python main.py --test
```

### Option B: Start the FastAPI Service
To launch the FastAPI HTTP server on port 8000:

```bash
python main.py
```

### Option C: Run evaluations via CLI for a specific file
You can ingest and audit a single JSON claim file directly from the CLI:

```bash
python src/1_service_layer/endpoints.py --claim-file mock_data/claims.json
```

---

## Testing the API

Once the FastAPI server is running (`python main.py`), you can call the evaluation route. 

### API Headers
All requests must include the mock authentication token:
* Header key: `X-Auth-Token`
* Header value: `mock-auth-token-123`

### Request Example (cURL)
```bash
curl -X POST http://127.0.0.1:8000/reimburse \
  -H "Content-Type: application/json" \
  -H "X-Auth-Token: mock-auth-token-123" \
  -d "{
    \"claim_id\": \"CLAIM-005\",
    \"employee_id\": \"EMP-202\",
    \"purpose\": \"Customer Visit\",
    \"expenses\": [
      {
        \"date\": \"2026-06-20\",
        \"category\": \"meals\",
        \"amount\": 32.0,
        \"description\": \"Airport dinner\",
        \"has_receipt\": true
      }
    ]
  }"
```

### Expected Response Format
The API responds with the structured recommendation schema matching Pydantic enforcement:
```json
{
  "decision": "Approve",
  "approved_amount": 32.00,
  "deductions_amount": 0.00,
  "missing_documents": [],
  "policy_references": [
    "Section 1: Lodging Rules",
    "Section 2: Meals & Per-Diem",
    "Section 3: Ground Transportation"
  ],
  "confidence_score": 1.00,
  "explanation": "All expense items conform to Acme Corp travel policies and daily allowance limits.",
  "input_tokens": 348,
  "output_tokens": 124,
  "latency": 1.482
}
```

---

## Technical Highlights & Trade-offs
* **Dynamic Import System**: Since standard Python dot imports (e.g. `import src.2_langgraph_layer`) throw syntax errors for folders starting with numbers, Python's `importlib.import_module` is utilized. This maintains the strict naming requirements of the MVP specification without syntax compromise.
* **Unbuffered Subprocess Pipeline**: The MCP client spawns the server subprocess using the `-u` unbuffered flag to guarantee instant communication throughput, preventing pipes from deadlocking.
* **High Availability Fallback**: If the server fails to initialize over stdio (due to OS permission blocks on process spawning), it imports tool functions directly in-process to guarantee a successful audit recommendation.
