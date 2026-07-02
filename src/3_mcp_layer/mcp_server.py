import os
import sys
import json
from mcp.server.fastmcp import FastMCP

# Ensure the root of the project is in python path
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

import importlib
tools_module = importlib.import_module("src.3_mcp_layer.tools")
check_limits = tools_module.check_limits
retrieve_policy = tools_module.retrieve_policy

mcp = FastMCP("Travel Reimbursement Compliance Server")

@mcp.tool()
def check_reimbursement_limits(expenses_json: str, employee_tier: str = "Standard", submission_date: str = "") -> str:
    """
    Evaluate expense list items against limits and rules.
    Input:
      - expenses_json (JSON string containing list of expense items).
      - employee_tier (Standard or Executive).
      - submission_date (Filing submission date YYYY-MM-DD).
    Output: JSON string mapping claim totals, deductions, violations, and reasons.
    """
    try:
        expenses = json.loads(expenses_json)
        analysis = check_limits(expenses, employee_tier=employee_tier, submission_date=submission_date)
        return json.dumps(analysis, indent=2)
    except Exception as e:
        return json.dumps({"error": f"Failed to check limits: {str(e)}"}, indent=2)

@mcp.tool()
def query_travel_policy(query: str) -> str:
    """
    Retrieves matching text segments from travel policy markdown.
    Input: query (Search query, e.g., 'meal limits', 'lodging', 'receipt requirement').
    Output: Relevent policy paragraphs.
    """
    try:
        return retrieve_policy(query)
    except Exception as e:
        return f"Error retrieving policy: {str(e)}"

if __name__ == "__main__":
    mcp.run()
