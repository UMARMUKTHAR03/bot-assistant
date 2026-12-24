"""One-time legacy default label update; explicit custom names still persist."""
import tempfile
import unittest
from pathlib import Path
from contextlib import closing
from backend import storage
from backend.assistant_state import AssistantState


class DefaultNameTests(unittest.TestCase):
    def test_fresh_default_and_explicit_custom_name(self):
        with tempfile.TemporaryDirectory() as tmp:
            db=Path(tmp)/"assistant.sqlite"
            state=AssistantState(db)
            self.assertEqual(state.profile()["name"],"DOD")
            state.change({"action":"rename","name":"Dot"})
            self.assertEqual(AssistantState(db).profile()["name"],"Dot")

    def test_legacy_default_upgrades_without_renaming_custom_profile(self):
        for name, expected, explicit in (("Dot","DOD",False),("Dot","Dot",True),("Umar helper","Umar helper",True)):
            with self.subTest(name=name,explicit=explicit), tempfile.TemporaryDirectory() as tmp:
                db=Path(tmp)/"assistant.sqlite"
                AssistantState(db)
                with closing(storage.connect(db)) as con, con:
                    con.execute("ALTER TABLE assistant_profile DROP COLUMN name_default_version")
                    con.execute("UPDATE assistant_profile SET name=? WHERE id=1",(name,))
                    con.execute("UPDATE conversations SET title=? WHERE id='dot'",(name,))
                    if explicit:
                        con.execute("INSERT INTO assistant_activity(event,occurred_at) VALUES ('Assistant renamed','2026-12-24')")
                self.assertEqual(AssistantState(db).profile()["name"],expected)
                with closing(storage.connect(db)) as con:
                    self.assertEqual(con.execute("SELECT title FROM conversations WHERE id='dot'").fetchone()[0],expected)
