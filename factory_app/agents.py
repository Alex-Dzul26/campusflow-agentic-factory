from __future__ import annotations

import os
from typing import Any

from google.adk.agents.llm_agent import LlmAgent
from google.genai import types as genai_types

from .prompts import (
    CODER_INSTRUCTION,
    EVIDENCE_INSTRUCTION,
    INTAKE_INSTRUCTION,
    PLANNER_INSTRUCTION,
    REVIEWER_INSTRUCTION,
    SECURITY_INSTRUCTION,
    TEST_ANALYST_INSTRUCTION,
)
from .tools import (
    READ_TOOLS,
    get_repo_diff,
    replace_in_coder_file,
    replace_in_test_file,
    run_baseline_verification,
    run_security_scan,
    write_coder_file,
    write_run_evidence,
    write_test_file,
)

GEMINI_MODEL = os.environ.get("FACTORY_GEMINI_MODEL", "gemini-3.5-flash-lite")

DEFAULT_RETRY_OPTIONS = genai_types.HttpRetryOptions(
    attempts=5,
    initial_delay=4.0,
    max_delay=60.0,
    exp_base=2.0,
    jitter=0.5,
    http_status_codes=[429, 500, 502, 503, 504],
)
DEFAULT_GENERATE_CONFIG = genai_types.GenerateContentConfig(
    temperature=0.1,
    http_options=genai_types.HttpOptions(retry_options=DEFAULT_RETRY_OPTIONS),
)

INTAKE_TOOLS = [*READ_TOOLS]
PLANNER_TOOLS = [*READ_TOOLS]
CODER_TOOLS = [*READ_TOOLS, write_coder_file, replace_in_coder_file]
TEST_ANALYST_TOOLS = [
    *READ_TOOLS,
    get_repo_diff,
    write_test_file,
    replace_in_test_file,
    run_baseline_verification,
]
REVIEWER_TOOLS = [*READ_TOOLS, get_repo_diff]
SECURITY_TOOLS = [*READ_TOOLS, get_repo_diff, run_security_scan]
EVIDENCE_TOOLS = [*READ_TOOLS, get_repo_diff, write_run_evidence]


def _make_isolated_agent(
    *,
    name: str,
    description: str,
    instruction: str,
    tools: list[Any],
    output_key: str,
    model: str | None = None,
    before_model_callback: Any = None,
) -> LlmAgent:
    return LlmAgent(
        name=name,
        model=model or GEMINI_MODEL,
        description=description,
        instruction=instruction,
        tools=tools,
        output_key=output_key,
        include_contents="none",
        disallow_transfer_to_parent=True,
        disallow_transfer_to_peers=True,
        generate_content_config=DEFAULT_GENERATE_CONFIG,
        before_model_callback=before_model_callback,
    )


def build_intake_agent(
    *,
    model: str | None = None,
    before_model_callback: Any = None,
) -> LlmAgent:
    """Create a fresh IntakeAgent instance with read-only repository tools."""
    return _make_isolated_agent(
        name="IntakeAgent",
        description="Analyzes a Change Request and determines whether planning can proceed.",
        instruction=INTAKE_INSTRUCTION,
        tools=INTAKE_TOOLS,
        output_key="intake_report",
        model=model,
        before_model_callback=before_model_callback,
    )


def build_planner_agent(
    *,
    model: str | None = None,
    before_model_callback: Any = None,
) -> LlmAgent:
    """Create a fresh PlannerAgent instance with read-only repository tools."""
    return _make_isolated_agent(
        name="PlannerAgent",
        description="Creates a minimal-diff implementation plan without changing code.",
        instruction=PLANNER_INSTRUCTION,
        tools=PLANNER_TOOLS,
        output_key="implementation_plan",
        model=model,
        before_model_callback=before_model_callback,
    )


def build_coder_agent(
    *,
    model: str | None = None,
    before_model_callback: Any = None,
) -> LlmAgent:
    """Create a fresh CoderAgent jailed strictly to campusflow/ and tests/product/."""
    return _make_isolated_agent(
        name="CoderAgent",
        description="Implements a SHA-256-verified Gate 1 plan within scoped write jails.",
        instruction=CODER_INSTRUCTION,
        tools=CODER_TOOLS,
        output_key="coder_report",
        model=model,
        before_model_callback=before_model_callback,
    )


def build_test_analyst_agent(
    *,
    model: str | None = None,
    before_model_callback: Any = None,
) -> LlmAgent:
    """Create a fresh TestAnalystAgent jailed strictly to tests/product/."""
    return _make_isolated_agent(
        name="TestAnalystAgent",
        description="Closes negative and boundary test gaps under tests/product/.",
        instruction=TEST_ANALYST_INSTRUCTION,
        tools=TEST_ANALYST_TOOLS,
        output_key="test_analysis",
        model=model,
        before_model_callback=before_model_callback,
    )


def build_reviewer_agent(
    *,
    model: str | None = None,
    before_model_callback: Any = None,
) -> LlmAgent:
    """Create a fresh read-only ReviewerAgent isolated from Coder reasoning."""
    return _make_isolated_agent(
        name="ReviewerAgent",
        description="Independent read-only software architecture and quality reviewer.",
        instruction=REVIEWER_INSTRUCTION,
        tools=REVIEWER_TOOLS,
        output_key="review_report",
        model=model,
        before_model_callback=before_model_callback,
    )


def build_security_agent(
    *,
    model: str | None = None,
    before_model_callback: Any = None,
) -> LlmAgent:
    """Create a fresh read-only SecurityAgent backed by deterministic scanners."""
    return _make_isolated_agent(
        name="SecurityAgent",
        description="Independent read-only security and least-privilege reviewer.",
        instruction=SECURITY_INSTRUCTION,
        tools=SECURITY_TOOLS,
        output_key="security_report",
        model=model,
        before_model_callback=before_model_callback,
    )


def build_evidence_agent(
    *,
    model: str | None = None,
    before_model_callback: Any = None,
) -> LlmAgent:
    """Create a fresh EvidenceAgent restricted to runs/CR-NNN/ evidence files."""
    return _make_isolated_agent(
        name="EvidenceAgent",
        description="Consolidates verified audit evidence without making release decisions.",
        instruction=EVIDENCE_INSTRUCTION,
        tools=EVIDENCE_TOOLS,
        output_key="evidence_summary",
        model=model,
        before_model_callback=before_model_callback,
    )


intake_agent = build_intake_agent()
planner_agent = build_planner_agent()
coder_agent = build_coder_agent()
test_analyst_agent = build_test_analyst_agent()
reviewer_agent = build_reviewer_agent()
security_agent = build_security_agent()
evidence_agent = build_evidence_agent()
