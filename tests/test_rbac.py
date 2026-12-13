"""
Unit tests for RBAC and Security Gate.
"""
import unittest

from src.rbac import Role, SecurityGate


class TestRBAC(unittest.TestCase):
    def test_owner_permissions(self):
        self.assertTrue(SecurityGate.is_tool_allowed(Role.OWNER.value, "crm_write_deal"))
        self.assertTrue(SecurityGate.is_tool_allowed(Role.OWNER.value, "update_structure"))
        self.assertTrue(SecurityGate.is_tool_allowed(Role.OWNER.value, "change_object_lifecycle"))

    def test_manager_permissions(self):
        # Manager can write deals
        self.assertTrue(SecurityGate.is_tool_allowed(Role.MANAGER.value, "crm_write_deal"))
        self.assertTrue(SecurityGate.is_tool_allowed(Role.MANAGER.value, "crm_activity"))
        self.assertTrue(SecurityGate.is_tool_allowed(Role.MANAGER.value, "kb_write_page"))

        # Manager CANNOT delete structure or objects
        self.assertFalse(SecurityGate.is_tool_allowed(Role.MANAGER.value, "update_structure"))
        self.assertFalse(SecurityGate.is_tool_allowed(Role.MANAGER.value, "change_object_lifecycle"))

        # Manager CANNOT pass deleted=True
        self.assertFalse(
            SecurityGate.is_tool_allowed(Role.MANAGER.value, "kb_write_page", {"deleted": True})
        )

    def test_intern_permissions(self):
        # Intern can only read and send chat messages
        self.assertTrue(SecurityGate.is_tool_allowed(Role.INTERN.value, "crm_get_deal"))
        self.assertTrue(SecurityGate.is_tool_allowed(Role.INTERN.value, "get_project_tree"))
        self.assertTrue(SecurityGate.is_tool_allowed(Role.INTERN.value, "send_chat_message"))

        # Intern CANNOT write deals or modify tasks
        self.assertFalse(SecurityGate.is_tool_allowed(Role.INTERN.value, "crm_write_deal"))
        self.assertFalse(SecurityGate.is_tool_allowed(Role.INTERN.value, "manage_tasks"))

    def test_destructive_flags(self):
        self.assertTrue(SecurityGate.is_destructive_invocation("update_structure"))
        self.assertTrue(
            SecurityGate.is_destructive_invocation("kb_write_page", {"deleted": True})
        )
        self.assertFalse(
            SecurityGate.is_destructive_invocation("kb_write_page", {"deleted": False})
        )
        self.assertFalse(SecurityGate.is_destructive_invocation("crm_get_deal"))


if __name__ == "__main__":
    unittest.main()
