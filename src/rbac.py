"""
Role-Based Access Control (RBAC) and Security Policy.
Enforces hard permission boundaries before executing any tool or action.
"""
from enum import Enum
from typing import Any, Dict, List, Optional, Set


class Role(str, Enum):
    OWNER = "owner"
    MANAGER = "manager"
    INTERN = "intern"


# Tools that can delete or destroy structure
DESTRUCTIVE_TOOLS: Set[str] = {
    "change_object_lifecycle",
    "update_structure",
}

# Tools that write or modify data
WRITE_TOOLS: Set[str] = {
    "create_deal",
    "move_deal",
    "crm_write_deal",
    "crm_activity",
    "crm_directory_write",
    "manage_tasks",
    "add_task_without_board",
    "create_new_subtask",
    "change_task_subtasks",
    "set_checklist",
    "set_sticker",
    "set_assigned",
    "set_deadline",
    "kb_write_page",
    "create_project",
    "create_board",
    "create_column",
    "create_sticker",
    "duplicate_object",
}

# Tools allowed for interns (Read-only + chat messaging)
INTERN_ALLOWED_TOOLS: Set[str] = {
    "search_deals",
    "get_deal_details",
    "get_project_tree",
    "get_current_ui_state",
    "get_event_history",
    "list_stickers",
    "get_task_data",
    "get_task_subtasks",
    "list_users",
    "list_departments",
    "list_group_chats",
    "get_group_chat_messages",
    "get_personal_chat_messages",
    "list_summaries",
    "get_summary_tasks",
    "query_tasks",
    "grep_company_entities",
    "crm_list_funnels",
    "crm_search_deals",
    "crm_get_deal",
    "crm_list_activities",
    "crm_directory_list",
    "crm_directory_get",
    "kb_list_pages",
    "kb_get_page",
    "open_task",
    "send_chat_message",
}


class SecurityGate:
    """Enforces role-based permissions and blocks unauthorized tool invocations."""

    @staticmethod
    def is_tool_allowed(role: str, tool_name: str, arguments: Optional[Dict[str, Any]] = None) -> bool:
        if role == Role.OWNER:
            return True

        if role == Role.INTERN:
            return tool_name in INTERN_ALLOWED_TOOLS

        if role == Role.MANAGER:
            # Manager can read and write deals/tasks, but cannot delete structure or objects
            if tool_name in DESTRUCTIVE_TOOLS:
                return False

            # Check for hidden delete flags in arguments
            if arguments and isinstance(arguments, dict):
                # kb_write_page with deleted=True
                if tool_name == "kb_write_page" and arguments.get("deleted") is True:
                    return False
                # manage_tasks with action="delete"
                if tool_name == "manage_tasks" and arguments.get("action") == "delete":
                    return False

            return True

        return False

    @staticmethod
    def is_destructive_invocation(tool_name: str, arguments: Optional[Dict[str, Any]] = None) -> bool:
        """Checks if a tool call is destructive and requires explicit user confirmation."""
        if tool_name in DESTRUCTIVE_TOOLS:
            return True
        if arguments and isinstance(arguments, dict):
            if tool_name == "kb_write_page" and arguments.get("deleted") is True:
                return True
            if tool_name == "manage_tasks" and arguments.get("action") == "delete":
                return True
        return False

    @staticmethod
    def filter_tools_for_role(role: str, all_tools: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Filters tool declarations based on user role before passing them to LLM."""
        filtered = []
        for tool in all_tools:
            name = tool.get("name")
            if not name:
                continue
            if SecurityGate.is_tool_allowed(role, name):
                filtered.append(tool)
        return filtered
