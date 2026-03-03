# Thesis Blueprint V3 Guide

Last updated: 2026-02-25

Purpose:
- Document v3-specific blueprint assets and helper tooling.

Shared conventions for all blueprint asset directories are centralized in:
PV|- `app/engine/BLUEPRINT_ASSETS.md`

## V3-Specific Assets

XN|- `app/workflow_assets/thesis_blueprint_v3/prompts/`
  - Prompt templates for the v3 flow.
JZ|- `app/workflow_assets/thesis_blueprint_v3/code_nodes/`
  - Code-node helpers used by v3 workflow nodes.
TW|- `app/workflow_assets/thesis_blueprint_v3/deploy_v3.py`
  - v3 helper script for deployment/testing flows.

## Notes

- Keep v3 assets isolated from minutieux assets for diff clarity.
