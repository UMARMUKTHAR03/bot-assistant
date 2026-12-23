import unittest
from backend.unified_runtime import email_action_return_enabled

class EmailActionGateTests(unittest.TestCase):
    def test_disabled_by_default(self):
        self.assertFalse(email_action_return_enabled({}, "https://oxygen.example"))

    def test_only_the_reviewed_canonical_origin_enables_return(self):
        origin="https://oxygen.example"
        self.assertTrue(email_action_return_enabled({"OXYGEN_EMAIL_ACTION_REVIEWED_ORIGIN":origin},origin))
        with self.assertRaises(RuntimeError):
            email_action_return_enabled({"OXYGEN_EMAIL_ACTION_REVIEWED_ORIGIN":"https://preview.example"},origin)
