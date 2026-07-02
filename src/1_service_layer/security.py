import re

def validate_claim_payload(payload: dict) -> dict:
    """
    Sanitizes and validates incoming claim data structures.
    Ensures all required fields are present, categories are recognized, and amounts are non-negative.
    """
    errors = []
    
    # Check top-level required fields
    required_fields = ["claim_id", "employee_id", "purpose", "expenses"]
    for field in required_fields:
        if field not in payload or payload[field] is None:
            errors.append(f"Missing required top-level field: '{field}'")
            
    if errors:
        return {"is_valid": False, "errors": errors}

    # Validate claim metadata
    if not str(payload["claim_id"]).strip():
        errors.append("claim_id cannot be empty")
    if not str(payload["employee_id"]).strip():
        errors.append("employee_id cannot be empty")
    if not str(payload["purpose"]).strip():
        errors.append("purpose cannot be empty")

    expenses = payload.get("expenses", [])
    if not isinstance(expenses, list):
        errors.append("expenses must be a list of line items")
        return {"is_valid": False, "errors": errors}

    if len(expenses) == 0:
        errors.append("Claim must contain at least one expense line item")

    valid_categories = {"lodging", "meals", "transport", "miscellaneous"}

    # Validate individual expense line items
    for idx, item in enumerate(expenses):
        item_label = f"expense item at index {idx}"
        
        # Check required item fields
        item_keys = ["category", "amount", "description", "has_receipt"]
        for key in item_keys:
            if key not in item:
                errors.append(f"Missing '{key}' in {item_label}")

        if len(errors) > 10:  # Cap early if too many errors
            break

        # Validate values if present
        if "category" in item:
            category = str(item["category"]).strip().lower()
            if category not in valid_categories:
                errors.append(f"Invalid category '{category}' in {item_label}. Must be one of: {', '.join(valid_categories)}")
        
        if "amount" in item:
            try:
                amount = float(item["amount"])
                if amount < 0.0:
                    errors.append(f"Negative amount ${amount:.2f} in {item_label} is not allowed")
            except (ValueError, TypeError):
                errors.append(f"Invalid numeric amount in {item_label}")

        if "description" in item:
            if not str(item["description"]).strip():
                errors.append(f"Empty description in {item_label}")

        if "has_receipt" in item:
            if not isinstance(item["has_receipt"], bool):
                errors.append(f"'has_receipt' in {item_label} must be a boolean (true/false)")

    return {
        "is_valid": len(errors) == 0,
        "errors": errors
    }

def authenticate_request(headers: dict) -> bool:
    """
    Mock authentication check. Validates a mock security header token to demonstrate perimeter guards.
    Accepts:
      - X-Auth-Token = 'mock-auth-token-123'
      - Authorization = 'Bearer mock-auth-token-123'
    """
    # Normalize headers to lowercase keys
    norm_headers = {k.lower(): v for k, v in headers.items()}
    
    # Check custom token header
    token = norm_headers.get("x-auth-token")
    if token == "mock-auth-token-123":
        return True
        
    # Check standard Authorization Bearer header
    auth_header = norm_headers.get("authorization")
    if auth_header:
        match = re.match(r"^bearer\s+(.+)$", auth_header.strip(), re.IGNORECASE)
        if match and match.group(1) == "mock-auth-token-123":
            return True
            
    return False
