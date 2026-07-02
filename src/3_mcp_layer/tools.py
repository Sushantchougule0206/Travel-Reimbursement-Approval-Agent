import os
import json
import re
import sys
from datetime import datetime

# Resolve workspace root dynamically
BASE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))

# Local Markdown Policy files in root workspace
POLICY_FILES = [
    os.path.join(BASE_DIR, "travel_policy.md"),
    os.path.join(BASE_DIR, "expense_limits.md"),
    os.path.join(BASE_DIR, "approval_matrix.md")
]

def check_limits(expenses: list, employee_tier: str = "Standard", submission_date: str = "") -> dict:
    """
    Evaluates each expense line item against company guidelines and tier allocation matrices.
    Applies 10-day submission checks, Standard vs. Executive allowance matrices, lodging/transport 
    buffer thresholds, mileage zip validation, and expense category blacklist filters.
    """
    employee_tier = employee_tier.strip().title()
    if employee_tier not in ["Standard", "Executive"]:
        employee_tier = "Standard"

    total_claimed = 0.0
    total_deductions = 0.0
    deductions_breakdown = []
    violations = []
    missing_receipts = []
    manual_review_reasons = []

    # 1. Submission Window Check (Filing Timeline)
    max_expense_date = None
    for item in expenses:
        date_str = item.get("date", "")
        if date_str:
            try:
                date_val = datetime.strptime(date_str, "%Y-%m-%d")
                if max_expense_date is None or date_val > max_expense_date:
                    max_expense_date = date_val
            except ValueError:
                pass

    if submission_date and max_expense_date:
        try:
            sub_date_val = datetime.strptime(submission_date.strip(), "%Y-%m-%d")
            days_diff = (sub_date_val - max_expense_date).days
            if days_diff > 10:
                manual_review_reasons.append(
                    f"Submission timeline exceeded: Claim submitted on {submission_date} is {days_diff} days after travel conclusion date of {max_expense_date.strftime('%Y-%m-%d')} (limit is 10 days)"
                )
                violations.append(f"Late filing: {days_diff} days window")
        except ValueError:
            pass

    # Category Exclusions (Blacklist checks)
    # Ref: travel_policy.md Section 3 Exclusions
    blacklist_patterns = [
        (r'\balcohol\b', "Alcoholic Beverages"),
        (r'\bwine\b', "Alcoholic Beverages"),
        (r'\bbeer\b', "Alcoholic Beverages"),
        (r'\bliquor\b', "Alcoholic Beverages"),
        (r'\bupgrade\b', "Flight & Transit Enhancements"),
        (r'\blounge\b', "Flight & Transit Enhancements"),
        (r'\bmovie\b', "Personal Care & Comfort (Hotel Movies)"),
        (r'\bminibar\b', "Personal Care & Comfort (Minibar Convenience Fees)"),
        (r'\bgrooming\b', "Personal Care & Comfort (Grooming Products)"),
        (r'\bclothing\b', "Personal Care & Comfort (Clothing)")
    ]

    meals_by_date = {}
    transport_by_date = {}

    for idx, item in enumerate(expenses):
        category = item.get("category", "").lower()
        amount = float(item.get("amount", 0.0))
        description = item.get("description", "")
        has_receipt = item.get("has_receipt", False)
        date = item.get("date", "unknown-date")

        total_claimed += amount

        # A. Blacklist check (forces 100% deduction)
        blacklisted = False
        for pattern, reason in blacklist_patterns:
            if re.search(pattern, description.lower()):
                total_deductions += amount
                deductions_breakdown.append({
                    "description": f"Blacklisted charge: '{description}' on {date}",
                    "deducted_amount": amount,
                    "reason": f"Violates exclusion policies: {reason}"
                })
                violations.append(f"Blacklisted charge: '{description}' (${amount:.2f})")
                blacklisted = True
                break

        if blacklisted:
            continue

        # B. Receipt Threshold Verification ($25 USD rule)
        # Ref: travel_policy.md Section 2
        if amount > 25.0 and not has_receipt:
            missing_receipts.append(description)
            manual_review_reasons.append(
                f"Missing receipt for '{description}' on {date} (${amount:.2f} exceeds threshold of $25.00)"
            )

        # C. Mileage zip codes verification
        if category == "transport" and ("mileage" in description.lower() or "miles" in description.lower()):
            zip_codes = re.findall(r'\b\d{5}\b', description)
            if len(zip_codes) < 2:
                manual_review_reasons.append(
                    f"Mileage claim '{description}' on {date} lacks valid start/end zip codes for distance validation"
                )

        # D. Tier-based Lodging check
        # Ref: expense_limits.md Section 1
        if category == "lodging":
            lodging_cap = 350.0 if employee_tier == "Executive" else 200.0
            buffer_limit = lodging_cap * 1.15  # 15% buffer
            
            if amount > lodging_cap:
                if amount < buffer_limit:
                    # Lodging exceeds cap by less than 15% -> Escalates to Manual Review (no auto-deduction)
                    manual_review_reasons.append(
                        f"Lodging nightly cost ${amount:.2f} on {date} exceeds {employee_tier} cap (${lodging_cap:.2f}) by less than 15% (escalated due to buffer threshold rules)"
                    )
                else:
                    # Exceeds cap by 15% or more -> Deduct excess amount (Path B)
                    excess = amount - lodging_cap
                    total_deductions += excess
                    deductions_breakdown.append({
                        "description": f"Lodging daily limit excess on {date}",
                        "deducted_amount": excess,
                        "reason": f"Cost of ${amount:.2f} exceeds {employee_tier} cap of ${lodging_cap:.2f} by >= 15% (excess deducted)"
                    })
                    violations.append(f"Lodging exceeds allowance by >= 15% on {date}: ${amount:.2f} vs ${lodging_cap:.2f}")

        # Accumulate meals and transport to verify daily caps
        elif category == "meals":
            meals_by_date[date] = meals_by_date.get(date, []) + [item]
        elif category == "transport":
            # Don't aggregate mileage claims under standard transport daily caps
            if not ("mileage" in description.lower() or "miles" in description.lower()):
                transport_by_date[date] = transport_by_date.get(date, 0.0) + amount

    # E. Daily Meal Limit Evaluation
    # Ref: expense_limits.md Section 1 & 2
    for date, meal_items in meals_by_date.items():
        daily_meals_sum = sum(float(item.get("amount", 0.0)) for item in meal_items)
        
        # Check single meal limit (> $25 requires sign-off)
        for item in meal_items:
            amt = float(item.get("amount", 0.0))
            desc = item.get("description", "")
            if amt > 25.0 and not item.get("senior_sign_off", False):
                manual_review_reasons.append(
                    f"Meal item '{desc}' on {date} is ${amt:.2f}, exceeding $25.00 limit without documented Senior Sign-Off"
                )

        if employee_tier == "Standard":
            meal_cap = 50.0
            if daily_meals_sum > meal_cap:
                excess = daily_meals_sum - meal_cap
                total_deductions += excess
                deductions_breakdown.append({
                    "description": f"Daily meal limit exceeded on {date}",
                    "deducted_amount": excess,
                    "reason": f"Standard Tier meals total of ${daily_meals_sum:.2f} exceeds daily cap of ${meal_cap:.2f}"
                })
                violations.append(f"Meals exceeded daily cap on {date}: ${daily_meals_sum:.2f} vs ${meal_cap:.2f}")
        # Executive Tier is Reimbursed on Actuals (no daily allowance cap)

    # F. Daily Transport Limit Evaluation
    for date, daily_sum in transport_by_date.items():
        if employee_tier == "Standard":
            transport_cap = 40.0
            buffer_limit = transport_cap * 1.15
            
            if daily_sum > transport_cap:
                if daily_sum < buffer_limit:
                    manual_review_reasons.append(
                        f"Daily ground transport total ${daily_sum:.2f} on {date} exceeds Standard cap (${transport_cap:.2f}) by less than 15% (escalated due to buffer threshold rules)"
                    )
                else:
                    excess = daily_sum - transport_cap
                    total_deductions += excess
                    deductions_breakdown.append({
                        "description": f"Daily transport limit exceeded on {date}",
                        "deducted_amount": excess,
                        "reason": f"Standard ground transport total of ${daily_sum:.2f} exceeds cap of ${transport_cap:.2f} by >= 15% (excess deducted)"
                    })
                    violations.append(f"Ground transport exceeds allowance by >= 15% on {date}: ${daily_sum:.2f} vs ${transport_cap:.2f}")
        # Executive Tier is Reimbursed on Actuals

    total_approved = max(0.0, total_claimed - total_deductions)

    return {
        "total_claimed": round(total_claimed, 2),
        "total_approved": round(total_approved, 2),
        "total_deductions": round(total_deductions, 2),
        "deductions_breakdown": deductions_breakdown,
        "violations": violations,
        "missing_receipts": missing_receipts,
        "manual_review_reasons": manual_review_reasons
    }

def retrieve_policy(query: str) -> str:
    """
    Retrieves policy context matching query.
    1. If DIFY_API_KEY and DIFY_DATASET_ID env vars are set, queries Dify Dataset Retrieve API using Hybrid Search.
    2. Falls back to a custom local hybrid search:
       - Sparse Score: Exact word matching scaled by TF-IDF (Term Frequency - Inverse Document Frequency).
       - Dense-Like Score: Jaccard Character 3-Gram similarity.
       - Merged Score: 70% Sparse + 30% Jaccard similarity.
    """
    dify_key = os.environ.get("DIFY_API_KEY")
    dify_dataset_id = os.environ.get("DIFY_DATASET_ID")
    
    if dify_key and dify_dataset_id:
        try:
            import requests
            url = f"https://api.dify.ai/v1/datasets/{dify_dataset_id}/retrieve"
            headers = {
                "Authorization": f"Bearer {dify_key}",
                "Content-Type": "application/json"
            }
            payload = {
                "query": query,
                "retrieval_model": {
                    "search_method": "hybrid_search",
                    "reranking_enable": True,
                    "reranking_mode": "weighted",
                    "weights": {
                        "semantic_weight": 0.7,
                        "keyword_weight": 0.3
                    },
                    "top_k": 3
                }
            }
            print(f"[{__file__}] Querying Dify Hybrid RAG endpoint for: '{query}'...")
            response = requests.post(url, headers=headers, json=payload, timeout=5)
            if response.status_code == 200:
                res_data = response.json()
                records = res_data.get("records", [])
                if records:
                    return "\n\n---\n\n".join(r["content"] for r in records)
            else:
                print(f"[{__file__}] Dify API returned status {response.status_code}: {response.text}", file=sys.stderr)
        except Exception as e:
            print(f"[{__file__}] Dify Hybrid RAG retrieval failed: {str(e)}. Falling back to local hybrid search.", file=sys.stderr)

    # Local search indexing the three root markdown policy files
    policy_contents = []
    for filepath in POLICY_FILES:
        if os.path.exists(filepath):
            try:
                with open(filepath, "r", encoding="utf-8") as f:
                    policy_contents.append(f.read())
            except Exception as e:
                print(f"[{__file__}] Failed to read policy file {filepath}: {str(e)}", file=sys.stderr)

    if not policy_contents:
        return "Local travel policy files not found."

    combined_content = "\n\n".join(policy_contents)
    
    # Split content by markdown section headers
    sections = []
    parts = re.split(r'\n(?=#+ )', combined_content)
    for p in parts:
        if p.strip():
            sections.append(p.strip())

    if not sections:
        return combined_content

    # Clean query and parse query terms
    query_terms = [t for t in re.findall(r'\b\w{3,}\b', query.lower())]
    if not query_terms:
        return sections[0]

    # Custom Helper for 3-Gram extraction (for fuzzy dense match)
    def get_char_3grams(text: str) -> set:
        cleaned = re.sub(r'\s+', ' ', text.lower()).strip()
        grams = set()
        for i in range(len(cleaned) - 2):
            grams.add(cleaned[i:i+3])
        return grams

    query_grams = get_char_3grams(query)

    # Calculate IDF for each query term across all sections
    # IDF = ln(1 + total_sections / (1 + doc_freq))
    import math
    doc_frequencies = {}
    for term in query_terms:
        doc_frequencies[term] = sum(1 for sec in sections if term in sec.lower())

    idfs = {}
    for term in query_terms:
        idfs[term] = math.log(1.0 + len(sections) / (1.0 + doc_frequencies[term]))

    candidates = []
    for section in sections:
        sec_lower = section.lower()
        
        # 1. Sparse Score: TF-IDF
        sparse_score = 0.0
        for term in query_terms:
            tf = sec_lower.count(term)
            sparse_score += tf * idfs[term]
            
        # 2. Fuzzy Score: Jaccard Character 3-Gram Similarity
        sec_grams = get_char_3grams(section)
        union_size = len(query_grams | sec_grams)
        fuzzy_score = len(query_grams & sec_grams) / union_size if union_size > 0 else 0.0
        
        candidates.append({
            "section": section,
            "sparse_score": sparse_score,
            "fuzzy_score": fuzzy_score
        })

    # Normalize scores across candidates
    max_sparse = max(c["sparse_score"] for c in candidates)
    max_fuzzy = max(c["fuzzy_score"] for c in candidates)

    scored_sections = []
    for c in candidates:
        norm_sparse = c["sparse_score"] / max_sparse if max_sparse > 0 else 0.0
        norm_fuzzy = c["fuzzy_score"] / max_fuzzy if max_fuzzy > 0 else 0.0
        
        # Merged Hybrid Score: 70% Sparse (TF-IDF) + 30% Dense-like (Fuzzy Jaccard 3-gram)
        hybrid_score = 0.7 * norm_sparse + 0.3 * norm_fuzzy
        
        if hybrid_score > 0:
            scored_sections.append((hybrid_score, c["section"]))

    # Sort candidates by hybrid score descending
    scored_sections.sort(key=lambda x: x[0], reverse=True)
    
    if scored_sections:
        return "\n\n---\n\n".join([sec for score, sec in scored_sections[:3]])

    return sections[0]
