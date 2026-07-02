import sys
import os
import argparse
import json

# Ensure project path is resolved
sys.path.insert(0, os.path.abspath(os.path.dirname(__file__)))

def run_tests():
    """
    Dry-run test mode. Iterates through all test claims in mock_data/claims.json
    and evaluates them using the LangGraph agent state machine.
    """
    print("\n=======================================================")
    print("      TRAVEL REIMBURSEMENT AGENT - OFFLINE BENCHMARK")
    print("=======================================================\n")
    
    claims_path = os.path.join("mock_data", "claims.json")
    if not os.path.exists(claims_path):
        print(f"Error: Mock claims file not found at {claims_path}", file=sys.stderr)
        sys.exit(1)
        
    with open(claims_path, "r") as f:
        claims = json.load(f)
        
    import importlib
    import asyncio
    graph_module = importlib.import_module("src.2_langgraph_layer.graph")
    run_reimbursement_agent = graph_module.run_reimbursement_agent
    
    success_count = 0
    
    for idx, claim in enumerate(claims):
        claim_id = claim.get("claim_id", f"UNKNOWN-{idx}")
        purpose = claim.get("purpose", "No purpose")
        print(f"Evaluating Claim #{idx+1}: {claim_id} | Purpose: {purpose}")
        print("-" * 50)
        
        try:
            result = asyncio.run(run_reimbursement_agent(claim))
            print(f"Decision: {result['decision']}")
            print(f"Claimed:  ${sum(item.get('amount', 0.0) for item in claim.get('expenses', [])):.2f}")
            print(f"Approved: ${result['approved_amount']:.2f}")
            print(f"Deducted: ${result['deductions_amount']:.2f}")
            if result.get("missing_documents"):
                print(f"Missing Docs: {result['missing_documents']}")
            print(f"Explanation: {result['explanation']}")
            print(f"Confidence:  {result['confidence_score']}")
            print(f"References:  {result['policy_references']}")
            print("\nResult JSON:")
            print(json.dumps(result, indent=2))
            success_count += 1
        except Exception as e:
            print(f"FAILED to process claim {claim_id}: {str(e)}", file=sys.stderr)
            
        print("=" * 55 + "\n")
        
    print(f"Completed dry-run tests. Successfully evaluated {success_count}/{len(claims)} claims.")

def start_server():
    """
    Starts the FastAPI uvicorn production service on http://localhost:8000.
    """
    import uvicorn
    print("Starting Travel Reimbursement Approval Agent FastAPI service...")
    uvicorn.run("src.1_service_layer.endpoints:app", host="127.0.0.1", port=8000, reload=False)

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Travel Reimbursement Approval Agent CLI Portal")
    parser.add_argument("--test", action="store_true", help="Run offline evaluation of mock claims benchmark")
    args = parser.parse_args()
    
    if args.test:
        run_tests()
    else:
        start_server()
