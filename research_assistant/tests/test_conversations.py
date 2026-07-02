"""
tests/test_conversations.py — Example test conversations demonstrating all
four required scenarios.  These are integration-style conversation scripts;
they do NOT require pytest — you can run them as a reference or manually
replay them in the CLI.

To run as a dry-run (no real API calls):
    python tests/test_conversations.py --dry-run

Each scenario is a list of user turns with expected agent routing.
"""

# =============================================================================
# SCENARIO 1 — Unclear query → clarification interrupt → research → synthesis
# =============================================================================
SCENARIO_1 = {
    "name": "Unclear Query → Clarification",
    "description": (
        "User asks a vague question without naming a company. "
        "Clarity Agent sets needs_clarification. Graph interrupts and asks "
        "the user to specify the company. User replies. Graph resumes and "
        "proceeds to Research → Synthesis."
    ),
    "turns": [
        {
            "user": "Can you research that big EV company for me?",
            "expected_routing": ["clarity → clarify (INTERRUPT)"],
            "expected_fields": {
                "clarity_status": "needs_clarification",
            },
        },
        {
            "user": "I mean Tesla",   # human response to clarification
            "expected_routing": ["clarity → research → synthesise → END"],
            "expected_fields": {
                "clarity_status": "clear",
                "company_name": "Tesla",
            },
        },
    ],
}

# =============================================================================
# SCENARIO 2 — Clear query → high confidence → direct to synthesis
# =============================================================================
SCENARIO_2 = {
    "name": "Clear Query → Direct Research → Synthesis",
    "description": (
        "User names a specific company. Clarity Agent returns clear. "
        "Research Agent achieves confidence >= 6. "
        "Validator is skipped. Synthesis produces final answer."
    ),
    "turns": [
        {
            "user": "Tell me about Apple Inc",
            "expected_routing": ["clarity → research → synthesise → END"],
            "expected_fields": {
                "clarity_status": "clear",
                "company_name": "Apple",
            },
        },
    ],
}

# =============================================================================
# SCENARIO 3 — Low confidence → validator loop → improved research
# =============================================================================
SCENARIO_3 = {
    "name": "Low Confidence → Validator Loop → Better Research",
    "description": (
        "Research Agent returns low confidence (<6). "
        "Validator Agent marks result as insufficient. "
        "Graph routes back to Research Agent (attempt 2). "
        "On second attempt confidence improves → Synthesis."
    ),
    "turns": [
        {
            "user": "Research Anthropic AI company",
            "expected_routing": [
                "clarity → research (attempt 1, low confidence)",
                "→ validator (insufficient)",
                "→ research (attempt 2, higher confidence)",
                "→ synthesise → END",
            ],
            "expected_fields": {
                "clarity_status": "clear",
                "company_name": "Anthropic",
                "attempts": 2,
            },
        },
    ],
}

# =============================================================================
# SCENARIO 4 — Follow-up questions using conversation memory
# =============================================================================
SCENARIO_4 = {
    "name": "Multi-turn Follow-up Questions",
    "description": (
        "User researches a company, then asks follow-up questions without "
        "repeating the company name. The graph uses state.company_name and "
        "state.history to answer contextually."
    ),
    "turns": [
        {
            "user": "Research Microsoft",
            "expected_routing": ["clarity → research → synthesise → END"],
            "expected_fields": {
                "company_name": "Microsoft",
            },
        },
        {
            "user": "What about their competitors?",
            "expected_routing": [
                # Clarity Agent sees company_name='Microsoft' in state
                # and resolves the follow-up without asking
                "clarity (resolves to Microsoft) → research → synthesise → END"
            ],
            "expected_fields": {
                "company_name": "Microsoft",  # preserved from turn 1
            },
        },
        {
            "user": "Tell me more about the CEO",
            "expected_routing": [
                "clarity (resolves to Microsoft) → research → synthesise → END"
            ],
            "expected_fields": {
                "company_name": "Microsoft",
            },
        },
    ],
}


# =============================================================================
# Optional dry-run runner (no API calls)
# =============================================================================

def print_scenario(scenario: dict) -> None:
    print(f"\n{'='*60}")
    print(f"SCENARIO: {scenario['name']}")
    print(f"{'='*60}")
    print(f"Description: {scenario['description']}\n")
    for i, turn in enumerate(scenario["turns"], 1):
        print(f"  Turn {i}:")
        print(f"    User: \"{turn['user']}\"")
        print(f"    Expected routing: {' '.join(turn['expected_routing'])}")
        print(f"    Expected state fields: {turn['expected_fields']}")
    print()


if __name__ == "__main__":
    import sys

    print("\n🧪 Multi-Agent Research Assistant — Test Conversation Scenarios")
    print("=" * 60)
    print("These are reference scenarios. Run the CLI to test interactively:")
    print("  python cli.py")
    print()

    for scenario in [SCENARIO_1, SCENARIO_2, SCENARIO_3, SCENARIO_4]:
        print_scenario(scenario)
