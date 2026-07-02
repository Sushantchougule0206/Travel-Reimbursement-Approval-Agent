# Routing Matrix & Agent Execution Escalation Rules
**Document Version:** 2026.1  
**Classification:** Process Automation Runbook  

## 1. Automated Status Assignment Paths

### PATH A: AUTOMATED APPROVE
* **Condition:** A claim successfully satisfies all structural properties: submission is within the 10-day window, 100% of line items sit below their designated tier caps, no missing attachments exist for items over $25.00, and no blacklisted terms are present.
* **Action:** Set `decision` status to `Approve`.

### PATH B: AUTOMATED PARTIALLY APPROVE
* **Condition:** A claim is completely compliant across most fields, but contains explicit itemized violations (e.g., an itemized dinner receipt containing a $12.00 drink marked as 'Alcohol' or exceeding a category cap).
* **Action:** Deduct the non-compliant amount, calculate the safe net value under `approved_amount`, assign the violation to `deductions_amount`, and set `decision` status to `Partially Approve`.

### PATH C: ESCALATION TO MANUAL REVIEW
The agent must stop automated processing and route the payload to human operations under `Manual Review` if any of the following conditions trigger:
1. **Missing Attachments:** A line item exceeding $25.00 does not have a validated receipt image or file path attachment status.
2. **Buffer Threshold Exceeded:** An expense item exceeds the corporate category allowance by less than 15% due to documented surge or hyper-inflation pricing shifts (e.g., a standard lodging night costing $220.00 instead of $200.00).
3. **Ambiguity Flag:** The vision model identifies text on a receipt but scores the structural extraction confidence lower than 75%.