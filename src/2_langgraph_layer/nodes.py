import os
import sys
import json
import asyncio
import time
from typing import Dict, Any, Tuple, Optional


# Ensure project path is resolved
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

import importlib
state_module = importlib.import_module("src.2_langgraph_layer.state")
AgentState = state_module.AgentState
ReimbursementRecommendation = state_module.ReimbursementRecommendation

security_module = importlib.import_module("src.1_service_layer.security")
validate_claim_payload = security_module.validate_claim_payload

async def validation_node(state: AgentState) -> dict:
    """
    Sanitizes raw claim payloads, structural check.
    Transitions directly to error handling state if invalid.
    """
    print(f"[{__file__}] Executing Validation Node...")
    raw_claim = state.get("raw_claim", {})
    
    val_res = validate_claim_payload(raw_claim)
    if not val_res["is_valid"]:
        return {
            "validation_errors": val_res["errors"],
            "recommendation": {
                "decision": "Reject",
                "approved_amount": 0.0,
                "deductions_amount": sum(float(item.get("amount", 0.0)) for item in raw_claim.get("expenses", [])),
                "missing_documents": [],
                "policy_references": ["Payload validation rules"],
                "confidence_score": 1.0,
                "explanation": f"Claim payload failed structural validation: {', '.join(val_res['errors'])}"
            }
        }
    
    return {"validation_errors": []}


# Helper for running MCP client protocol asynchronously
async def run_mcp_client_workflow(expenses: list, query_terms: list, employee_tier: str = "Standard", submission_date: str = "") -> Tuple[Dict[str, Any], str]:
    from mcp.client.stdio import StdioServerParameters, stdio_client
    from mcp import ClientSession

    server_script = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "3_mcp_layer", "mcp_server.py"))
    
    # Run the server script using the current Python executable with unbuffered output
    server_params = StdioServerParameters(
        command=sys.executable,
        args=["-u", server_script],
        env=os.environ.copy()
    )
    
    limit_check_res = None
    policy_contexts = []

    try:
        print(f"[{__file__}] Launching MCP server: {sys.executable} -u {server_script}")
        async with stdio_client(server_params) as (read_stream, write_stream):
            async with ClientSession(read_stream, write_stream) as session:
                # 1. Initialize MCP Client Session
                print(f"[{__file__}] Initializing MCP Client Session...")
                await session.initialize()
                
                # 2. Call check_reimbursement_limits tool
                print(f"[{__file__}] Calling MCP tool 'check_reimbursement_limits'...")
                limits_out = await session.call_tool(
                    "check_reimbursement_limits",
                    arguments={
                        "expenses_json": json.dumps(expenses),
                        "employee_tier": employee_tier,
                        "submission_date": submission_date
                    }
                )
                limit_check_res = json.loads(limits_out.content[0].text)
                
                # 3. Call query_travel_policy tool for combined query
                combined_query = " ".join(query_terms)
                print(f"[{__file__}] Calling MCP tool 'query_travel_policy' for query: '{combined_query}'")
                policy_out = await session.call_tool(
                    "query_travel_policy",
                    arguments={"query": combined_query}
                )
                policy_contexts.append(policy_out.content[0].text)
                    
    except Exception as e:
        print(f"Warning: MCP Client Server handshake failed ({str(e)}). Falling back to direct function execution.", file=sys.stderr)
        tools_module = importlib.import_module("src.3_mcp_layer.tools")
        check_limits = tools_module.check_limits
        retrieve_policy = tools_module.retrieve_policy
        limit_check_res = check_limits(expenses, employee_tier=employee_tier, submission_date=submission_date)
        combined_query = " ".join(query_terms)
        policy_contexts.append(retrieve_policy(combined_query))

    return limit_check_res, "\n\n---\n\n".join(policy_contexts)


async def tool_calling_node(state: AgentState) -> dict:
    """
    Invokes external MCP layer tools using the MCP client stdio protocol.
    Runs compliance checks and policy document retrieval.
    """
    print(f"[{__file__}] Executing Tool Calling Node...")
    
    # If validation failed, skip tool execution
    if state.get("validation_errors"):
        return {}

    expenses = state["raw_claim"].get("expenses", [])
    employee_tier = state["raw_claim"].get("employee_tier", "Standard")
    submission_date = state["raw_claim"].get("submission_date", "")
    
    # Collect query keywords based on categories present
    categories = list(set(item.get("category", "") for item in expenses))
    # Standard query terms to retrieve background policy context
    query_terms = categories + ["receipt requirements"]

    # Directly await the async workflow without event loop hacks
    limit_check, policy_context = await run_mcp_client_workflow(
        expenses, query_terms, employee_tier=employee_tier, submission_date=submission_date
    )

    return {
        "mcp_limit_check": limit_check,
        "mcp_policy_context": policy_context
    }


def call_live_llm(state: AgentState) -> Tuple[dict, Optional[int], Optional[int]]:
    """
    Attempts to call available LLM APIs (Gemini, Claude, Groq, OpenAI) with a structured prompt.
    Returns the parsed recommendation dictionary, input tokens, and output tokens.
    """
    prompt = f"""You are a Travel Reimbursement Audit Agent. 
Review the employee travel claim details and verify them against the policy guidelines and calculated checks.

RAW CLAIM:
{json.dumps(state['raw_claim'], indent=2)}

ALGORITHMIC LIMIT CHECKS:
{json.dumps(state['mcp_limit_check'], indent=2)}

TRAVEL POLICY SNIPPETS:
{state['mcp_policy_context']}

Generate a deterministic approval recommendation. You must return your result in the following JSON format:
{{
  "decision": "Approve | Partially Approve | Reject | Manual Review",
  "approved_amount": 0.00,
  "deductions_amount": 0.00,
  "missing_documents": ["list_of_missing_attachments_if_any"],
  "policy_references": ["paragraph, section index, or policy file page"],
  "confidence_score": 0.00,
  "explanation": "detailed explanation of findings, reasoning, and deductions"
}}

Strict decision rules:
1. Route to 'Manual Review' if any single expense item over $25 is missing a receipt, OR if lodging/transit exceeds limits (e.g. lodging > $200).
2. Deduct and mark 'Partially Approve' if meal caps are exceeded (deduct daily meals sum - $50) or if disallowed charges (like minibar, alcohol) are present.
3. Mark 'Approve' only if all items are fully compliant, under caps, and have receipts.
"""

    # 0. Hugging Face (Qwen2.5-VL-7B-Instruct)
    hf_token = os.environ.get("HUGGINGFACE_API_KEY") or os.environ.get("HF_API_KEY") or os.environ.get("HF_TOKEN")
    if hf_token:
        print("Live LLM: Attempting Hugging Face (Qwen2.5-VL-7B-Instruct)...")
        import requests
        api_url = "https://api-inference.huggingface.co/v1/chat/completions"
        headers = {
            "Authorization": f"Bearer {hf_token}",
            "Content-Type": "application/json"
        }
        payload = {
            "model": "Qwen/Qwen2.5-VL-7B-Instruct",
            "messages": [
                {"role": "user", "content": prompt}
            ],
            "max_tokens": 1000
        }
        response = requests.post(api_url, headers=headers, json=payload, timeout=5)
        if response.status_code == 200:
            res_json = response.json()
            usage = res_json.get("usage", {})
            in_tok = usage.get("prompt_tokens")
            out_tok = usage.get("completion_tokens")
            rec_dict = parse_llm_json_response(res_json["choices"][0]["message"]["content"])
            return rec_dict, in_tok, out_tok
        else:
            raise ValueError(f"Hugging Face API returned error status {response.status_code}: {response.text}")

    # 1. Google GenAI (Gemini)
    elif "GEMINI_API_KEY" in os.environ or "GOOGLE_API_KEY" in os.environ:
        print("Live LLM: Attempting Google GenAI (Gemini)...")
        from google import genai
        client = genai.Client()
        response = client.models.generate_content(
            model='gemini-2.5-flash',
            contents=prompt,
        )
        in_tok = None
        out_tok = None
        if hasattr(response, 'usage_metadata') and response.usage_metadata:
            in_tok = response.usage_metadata.prompt_token_count
            out_tok = response.usage_metadata.candidates_token_count
        rec_dict = parse_llm_json_response(response.text)
        return rec_dict, in_tok, out_tok

    # 2. Anthropic (Claude)
    elif "ANTHROPIC_API_KEY" in os.environ:
        print("Live LLM: Attempting Anthropic...")
        import anthropic
        client = anthropic.Anthropic()
        response = client.messages.create(
            model="claude-3-5-sonnet-20241022",
            max_tokens=1000,
            messages=[{"role": "user", "content": prompt}]
        )
        in_tok = None
        out_tok = None
        if hasattr(response, 'usage') and response.usage:
            in_tok = response.usage.input_tokens
            out_tok = response.usage.output_tokens
        rec_dict = parse_llm_json_response(response.content[0].text)
        return rec_dict, in_tok, out_tok

    # 3. Groq (Llama)
    elif "GROQ_API_KEY" in os.environ:
        print("Live LLM: Attempting Groq...")
        import groq
        client = groq.Groq()
        response = client.chat.completions.create(
            model="llama-3.3-70b-versatile",
            messages=[{"role": "user", "content": prompt}],
            max_tokens=1000
        )
        in_tok = None
        out_tok = None
        if hasattr(response, 'usage') and response.usage:
            in_tok = response.usage.prompt_tokens
            out_tok = response.usage.completion_tokens
        rec_dict = parse_llm_json_response(response.choices[0].message.content)
        return rec_dict, in_tok, out_tok

    raise ValueError("No active/configured LLM API keys found in the environment.")


def parse_llm_json_response(text: str) -> dict:
    """
    Cleans markdown code fences and parses structured JSON response from LLM.
    """
    # Remove markdown code fences if present
    cleaned = text.strip()
    if cleaned.startswith("```json"):
        cleaned = cleaned[7:]
    if cleaned.startswith("```"):
        cleaned = cleaned[3:]
    if cleaned.endswith("```"):
        cleaned = cleaned[:-3]
    cleaned = cleaned.strip()
    return json.loads(cleaned)


def execute_mock_reasoning_fallback(state: AgentState) -> dict:
    """
    Deterministic rule-based reasoning engine. Runs if no LLM credentials are set.
    Generates exact structure matching Pydantic requirements.
    """
    print(f"[{__file__}] Live LLM not available. Launching Fallback Mock Reasoning Engine...")
    limit_check = state.get("mcp_limit_check", {})
    raw_claim = state.get("raw_claim", {})
    
    manual_reasons = limit_check.get("manual_review_reasons", [])
    violations = limit_check.get("violations", [])
    missing_receipts = limit_check.get("missing_receipts", [])
    deductions = limit_check.get("deductions_breakdown", [])
    
    total_claimed = limit_check.get("total_claimed", 0.0)
    total_approved = limit_check.get("total_approved", 0.0)
    total_deductions = limit_check.get("total_deductions", 0.0)

    policy_refs = []
    
    # Determine decision status
    if manual_reasons:
        decision = "Manual Review"
        confidence_score = 0.95
        
        # Build policy references
        if any("lodging" in r.lower() for r in manual_reasons):
            policy_refs.append("Section 1: Lodging Rules")
        if any("receipt" in r.lower() for r in manual_reasons):
            policy_refs.append("Section 4: Documentation & Receipts")
        if any("transport" in r.lower() for r in manual_reasons):
            policy_refs.append("Section 3: Ground Transportation")
            
        explanation = (
            f"The claim for '{raw_claim.get('purpose')}' requires human operator review. "
            f"Reasoning: {'; '.join(manual_reasons)}."
        )
        
    elif total_deductions > 0:
        decision = "Partially Approve"
        confidence_score = 1.0
        policy_refs.append("Section 2: Meals & Per-Diem")
        
        deduct_msgs = [f"${item['deducted_amount']:.2f} for {item['reason']}" for item in deductions]
        explanation = (
            f"The claim is partially approved at ${total_approved:.2f}. "
            f"Deductions made: {', '.join(deduct_msgs)}."
        )
    else:
        decision = "Approve"
        confidence_score = 1.0
        policy_refs.extend(["Section 1: Lodging Rules", "Section 2: Meals & Per-Diem", "Section 3: Ground Transportation"])
        explanation = "All expense items conform to Acme Corp travel policies and daily allowance limits."

    recommendation = {
        "decision": decision,
        "approved_amount": total_approved,
        "deductions_amount": total_deductions,
        "missing_documents": missing_receipts,
        "policy_references": policy_refs,
        "confidence_score": confidence_score,
        "explanation": explanation
    }

    return recommendation


async def reasoning_agent_node(state: AgentState) -> dict:
    """
    Decides when to trigger Live LLM or execute the Fallback mock evaluator.
    Validates output matching the structured recommendation schema.
    """
    print(f"[{__file__}] Executing Reasoning Agent Node...")
    
    # If validation failed, recommendation is already set
    if state.get("validation_errors"):
        return {}

    start_time = time.perf_counter()
    input_tokens = None
    output_tokens = None

    try:
        # Try Live LLM mode
        rec_data, input_tokens, output_tokens = call_live_llm(state)
    except Exception as e:
        import sys
        print(f"[{__file__}] Live LLM call failed with error: {str(e)}", file=sys.stderr)
        # Call deterministic rule-based fallback
        rec_data = execute_mock_reasoning_fallback(state)

    latency = time.perf_counter() - start_time
    rec_data["input_tokens"] = input_tokens
    rec_data["output_tokens"] = output_tokens
    rec_data["latency"] = round(latency, 3)

    # Validate output structure against Pydantic model
    validated_rec = ReimbursementRecommendation(**rec_data)
    
    return {"recommendation": validated_rec.model_dump()}
