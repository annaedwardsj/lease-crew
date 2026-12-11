"""Sample lease and a small table of New York rules for the demo.

DEMO DATA ONLY. The lease is invented and the rule summaries are short
paraphrases for a hackathon prototype, not legal advice. Verify against
current law before relying on any of it.
"""

SAMPLE_LEASE_NAME = "123 Main St, Apt 4B (sample residential lease)"

# Each clause: id, heading, text as it appears in the lease.
LEASE_CLAUSES = [
    {
        "id": "C1",
        "heading": "Rent",
        "text": "Tenant shall pay monthly rent of $3,000, due on the 1st of each month.",
    },
    {
        "id": "C2",
        "heading": "Security deposit",
        "text": "Tenant shall pay a security deposit equal to two (2) months' rent ($6,000).",
    },
    {
        "id": "C3",
        "heading": "Return of deposit",
        "text": "Landlord will return the security deposit within 60 days after Tenant moves out.",
    },
    {
        "id": "C4",
        "heading": "Late fee",
        "text": "A late fee of $150 applies if rent is more than one (1) day late.",
    },
    {
        "id": "C5",
        "heading": "Condition of premises",
        "text": "Tenant waives all claims regarding the condition of the premises, "
                "including heat and hot water.",
    },
]

# Statute table the "research" tool checks against, keyed by clause id.
# A clause with no entry is treated as compliant.
NY_RULES = {
    "C2": {
        "cite": "N.Y. Gen. Oblig. Law § 7-108(1-a)(a)",
        "rule": "A residential security deposit may not exceed one month's rent.",
        "issue": "Deposit of two months' rent exceeds the one-month cap.",
    },
    "C3": {
        "cite": "N.Y. Gen. Oblig. Law § 7-108(1-a)(e)",
        "rule": "The landlord must return the deposit, with an itemized statement of any "
                "deductions, within 14 days after the tenant vacates.",
        "issue": "60-day return period is longer than the 14-day deadline.",
    },
    "C4": {
        "cite": "N.Y. Real Prop. Law § 238-a(2)",
        "rule": "A late fee may be charged only after rent is more than five days late, "
                "and may not exceed $50 or 5% of monthly rent, whichever is less.",
        "issue": "$150 fee after one day exceeds both the grace period and the fee cap.",
    },
    "C5": {
        "cite": "N.Y. Real Prop. Law § 235-b",
        "rule": "The warranty of habitability is implied in every residential lease and "
                "any agreement waiving it is void.",
        "issue": "Waiver of claims about heat and hot water purports to waive habitability.",
    },
}
