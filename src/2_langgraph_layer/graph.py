import os
import sys
from langgraph.graph import StateGraph, END

# Resolve project path
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

import importlib
state_module = importlib.import_module("src.2_langgraph_layer.state")
AgentState = state_module.AgentState

nodes_module = importlib.import_module("src.2_langgraph_layer.nodes")
validation_node = nodes_module.validation_node
tool_calling_node = nodes_module.tool_calling_node
reasoning_agent_node = nodes_module.reasoning_agent_node

def route_after_validation(state: AgentState) -> str:
    """
    Decides execution flow based on validation status.
    Routes to END directly if payload has structural errors, otherwise goes to compliance checks.
    """
    if state.get("validation_errors"):
        print(f"[{__file__}] Validation failed. Routing directly to output/END.")
        return END
    return "call_tools"

# 1. Define State Graph Workflow
workflow = StateGraph(AgentState)

# 2. Add nodes
workflow.add_node("validate", validation_node)
workflow.add_node("call_tools", tool_calling_node)
workflow.add_node("reason", reasoning_agent_node)

# 3. Setup graph entrypoint
workflow.set_entry_point("validate")

# 4. Set edges
workflow.add_conditional_edges(
    "validate",
    route_after_validation,
    {
        END: END,
        "call_tools": "call_tools"
    }
)
workflow.add_edge("call_tools", "reason")
workflow.add_edge("reason", END)

# 5. Compile the LangGraph state machine
app = workflow.compile()

async def run_reimbursement_agent(claim: dict) -> dict:
    """
    Entrypoint function called by endpoints.py and main.py to process a claim
    through the compiled StateGraph.
    """
    initial_state = {
        "raw_claim": claim,
        "validation_errors": [],
        "mcp_limit_check": None,
        "mcp_policy_context": None,
        "recommendation": None
    }
    
    # Run graph execution async
    final_state = await app.ainvoke(initial_state)
    return final_state.get("recommendation")
