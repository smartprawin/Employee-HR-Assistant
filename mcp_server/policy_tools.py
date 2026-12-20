"""HR policy MCP tools (Phase 3): thin wrappers over PolicyService.

Policy content is served only from real documents; search returns an empty
list when nothing matches so callers never fabricate policy information.
"""

from __future__ import annotations

from typing import Annotated, Any

from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations
from pydantic import Field

from mcp_server.common import ok, ok_list, require_nonempty, run
from services.policy_service import PolicyService

READ_ONLY = ToolAnnotations(title="Policy read", readOnlyHint=True, openWorldHint=False)


def register_policy_tools(mcp: FastMCP, service: PolicyService) -> None:
    @mcp.tool(annotations=READ_ONLY)
    def search_hr_policies(
        query: Annotated[str, Field(description="Natural-language policy question or keywords, e.g. 'maternity leave'.")],
        limit: Annotated[int, Field(description="Maximum results (1-20).", ge=1, le=20)] = 5,
    ) -> dict[str, Any]:
        """Search HR policy documents by keyword.

        Returns matching policies ranked by relevance (metadata first).
        An empty result means no policy matches — never guess policy content.
        """
        def _call():
            q = require_nonempty(query, "query")
            return ok_list(service.search_hr_policies(q, limit=limit))

        return run(_call)

    @mcp.tool(annotations=READ_ONLY)
    def get_policy_details(
        policy_id: Annotated[str, Field(description="Policy ID, e.g. 'leave-policy'.")],
    ) -> dict[str, Any]:
        """Get one policy's metadata plus its full document text.

        Find the policy_id first with search_hr_policies; do not guess IDs.
        """
        def _call():
            pid = require_nonempty(policy_id, "policy_id")
            return ok(service.get_policy_details(pid))

        return run(_call)
