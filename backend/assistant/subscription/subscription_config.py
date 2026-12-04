"""Reviewed CLI flags shared by the runtime and its offline admission check."""

import json

DISABLED = (
    "shell_tool unified_exec view_image plugins hooks apps multi_agent multi_agent_v2 "
    "computer_use browser_use browser_use_external in_app_browser image_generation "
    "tool_search tool_suggest workspace_dependencies skill_mcp_dependency_install "
    "goals code_mode code_mode_only skill_search sleep_tool memories "
    "standalone_web_search remote_control"
).split()


def config(*, token=None, budget=None):
    lines = [
        'model="gpt-5.5"',
        'model_catalog_json="/package/models.json"',
        'cli_auth_credentials_store="file"',
        'approval_policy="never"',
        'default_permissions="inspection"',
        'web_search="disabled"',
        "tools.experimental_request_user_input.enabled=false",
        'history.persistence="none"',
        "analytics.enabled=false",
        'permissions.inspection.filesystem.":workspace_roots"="read"',
        'permissions.inspection.filesystem."/connection"="deny"',
        "permissions.inspection.network.enabled=false",
        *(f"features.{name}=false" for name in DISABLED),
    ]
    if budget is not None:
        lines.extend(
            [
                "features.rollout_budget.enabled=true",
                f"features.rollout_budget.limit_tokens={int(budget)}",
                "features.rollout_budget.reminder_at_remaining_tokens=[]",
                "features.rollout_budget.reminder_at_context_start=false",
            ]
        )
    if token is not None:
        lines.extend(
            [
                'mcp_servers.modu.command="/usr/bin/python3.10"',
                'mcp_servers.modu.args=["-I","-S","/bin/mcp.py"]',
                "mcp_servers.modu.required=true",
                'mcp_servers.modu.default_tools_approval_mode="approve"',
                "mcp_servers.modu.env.MV_RUN_CAPABILITY=" + json.dumps(token),
            ]
        )
    return "\n".join(lines) + "\n"
