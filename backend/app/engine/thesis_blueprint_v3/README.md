# Thesis Blueprint V3 Guide

Last updated: 2026-02-19

Purpose:
- Document the alternative blueprint assets and deployment helper.

## Structure

- `backend/app/workflows/thesis_blueprint_v3/prompts/`
  - Prompt templates for the v3 sequence.
- `backend/app/workflows/thesis_blueprint_v3/code_nodes/`
  - Code-node helpers referenced by v3 workflow nodes.
- `backend/app/workflows/thesis_blueprint_v3/deploy_v3.py`
  - Deployment/helper script for v3 assets.

## Notes

- Keep v3-specific assets isolated from minutieux assets for diff clarity.
