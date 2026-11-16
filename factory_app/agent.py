"""Unified Google ADK root entrypoint for the CampusFlow Agentic Software Factory."""

from __future__ import annotations

from google.adk.apps import App

from .workflows import factory_orchestrator

# ADK expects the exported root agent to be named root_agent.
root_agent = factory_orchestrator

# Agents CLI serving/eval wrapper. Name MUST match the factory_app directory.
app = App(root_agent=root_agent, name="factory_app")
