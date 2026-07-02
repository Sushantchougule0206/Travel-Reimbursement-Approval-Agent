import sys
import os
import json
import argparse
from fastapi import FastAPI, APIRouter, Request, HTTPException, Header
from typing import Optional

# Ensure project path resolution
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

import importlib
security_module = importlib.import_module("src.1_service_layer.security")
validate_claim_payload = security_module.validate_claim_payload
authenticate_request = security_module.authenticate_request

router = APIRouter()

@router.post("/reimburse")
async def evaluate_reimbursement(
    request: Request,
    x_auth_token: Optional[str] = Header(None),
    authorization: Optional[str] = Header(None)
):
    """
    HTTP POST endpoint to evaluate a claim.
    Requires header: 'X-Auth-Token: mock-auth-token-123' or 'Authorization: Bearer mock-auth-token-123'
    """
    headers = dict(request.headers)
    
    # 1. Authenticate request
    if not authenticate_request(headers):
        raise HTTPException(
            status_code=401,
            detail="Unauthorized: Missing or invalid security token. Use token 'mock-auth-token-123'"
        )

    # 2. Ingest JSON payload
    try:
        payload = await request.json()
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid JSON body")

    # 3. Security sanitization & schema validation
    validation_res = validate_claim_payload(payload)
    if not validation_res["is_valid"]:
        raise HTTPException(
            status_code=400,
            detail={
                "error": "Payload validation failed",
                "validation_errors": validation_res["errors"]
            }
        )

    # 4. Invoke LangGraph Execution Layer
    import importlib
    graph_module = importlib.import_module("src.2_langgraph_layer.graph")
    run_reimbursement_agent = graph_module.run_reimbursement_agent
    try:
        result = await run_reimbursement_agent(payload)
        return result
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"Agent Execution Failure: {str(e)}"
        )

# Fast API application instance
app = FastAPI(
    title="Travel Reimbursement Approval Agent Service",
    description="3-Tier Layered Agentic travel compliance and approval service",
    version="1.0.0"
)

app.include_router(router)

def run_cli_mode(file_path: str):
    """
    Helper function to run ingestion directly from the CLI.
    """
    print(f"[{__file__}] CLI Mode: Reading claim payload from '{file_path}'")
    if not os.path.exists(file_path):
        print(f"Error: File '{file_path}' not found.", file=sys.stderr)
        sys.exit(1)
        
    try:
        with open(file_path, "r") as f:
            claim_data = json.load(f)
    except Exception as e:
        print(f"Error reading JSON from '{file_path}': {str(e)}", file=sys.stderr)
        sys.exit(1)

    # Validate
    validation_res = validate_claim_payload(claim_data)
    if not validation_res["is_valid"]:
        print("Payload validation errors:", file=sys.stderr)
        for err in validation_res["errors"]:
            print(f" - {err}", file=sys.stderr)
    # Execute Graph
    import importlib
    import asyncio
    graph_module = importlib.import_module("src.2_langgraph_layer.graph")
    run_reimbursement_agent = graph_module.run_reimbursement_agent
    try:
        result = asyncio.run(run_reimbursement_agent(claim_data))
        print("\n=== AGENT EVALUATION RECOMMENDATION OUTPUT ===")
        print(json.dumps(result, indent=2))
        print("==============================================\n")
    except Exception as e:
        print(f"Agent workflow execution failed: {str(e)}", file=sys.stderr)
        sys.exit(1)

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Service Layer CLI Portal")
    parser.add_argument("--claim-file", type=str, help="Path to JSON claim file for offline evaluation")
    args = parser.parse_args()

    if args.claim_file:
        # CLI flag was passed, run evaluation directly
        run_cli_mode(args.claim_file)
    else:
        # If run directly without args, start local development server
        import uvicorn
        print("Starting local API service on http://127.0.0.1:8000...")
        uvicorn.run("endpoints:app", host="127.0.0.1", port=8000, reload=True)
