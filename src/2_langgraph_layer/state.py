from typing import TypedDict, List, Dict, Any, Optional
from pydantic import BaseModel, Field

class ReimbursementRecommendation(BaseModel):
    decision: str = Field(
        ..., 
        description="Approve | Partially Approve | Reject | Manual Review"
    )
    approved_amount: float = Field(
        ..., 
        description="Total approved reimbursement amount in dollars."
    )
    deductions_amount: float = Field(
        ..., 
        description="Total deducted/rejected amount in dollars."
    )
    missing_documents: List[str] = Field(
        default_factory=list, 
        description="List of missing attachments, invoices, or receipts."
    )
    policy_references: List[str] = Field(
        default_factory=list, 
        description="Paragraph, section index, or policy file page reference."
    )
    confidence_score: float = Field(
        ..., 
        description="A confidence index representing agent evaluation certainty (0.0 to 1.0)."
    )
    explanation: str = Field(
        ..., 
        description="Clear, detailed, and objective explanation justifying the decisions and deductions."
    )

class AgentState(TypedDict):
    raw_claim: Dict[str, Any]
    validation_errors: List[str]
    mcp_limit_check: Optional[Dict[str, Any]]
    mcp_policy_context: Optional[str]
    recommendation: Optional[Dict[str, Any]]
