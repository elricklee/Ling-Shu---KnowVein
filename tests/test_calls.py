import tempfile
import unittest
from pathlib import Path

from server import Problem, Store, route_text


class DeliveryCall(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.now = 1000
        self.path = Path(folder.name) / "test.sqlite3"
        self.db = Store(self.path, lambda: self.now)
        self.keys = self.db.create()

    def act(self, action, role="caller", **data):
        return self.db.act(self.keys["room"], self.keys[role], action, data)

    def change(self):
        return self.act("say", text="柜满了，改放门口行吗？", nonce="change")

    def test_full_call_and_persistent_receipt(self):
        self.act("say", text="放三号门柜可以吗？", nonce="first")
        self.act("claim", id=1)
        self.act("played", id=1)
        self.assertIsNone(self.change()["turns"][1]["code"])
        with self.assertRaises(Problem):
            self.act("claim", id=2)
        self.act("choose", "owner", id=2, choice="keep")
        self.act("claim", id=2)
        self.act("played", id=2)
        self.act("end")
        self.db = Store(self.path)
        result = self.act("state", "owner")
        self.assertTrue(result["ended"])
        self.assertEqual([(t["code"], t["status"]) for t in result["turns"]],
                         [("locker","played"),("keep","played")])

    def test_once_does_not_extend_rule(self):
        self.change()
        with self.assertRaises(Problem):
            self.act("choose", id=1, choice="once")
        self.act("choose", "owner", id=1, choice="once")
        self.act("claim", id=1)
        self.act("played", id=1)
        self.assertEqual(self.act("say", text="柜满了改放门口", nonce="again")["turns"][-1]["status"], "pending")
        self.keys = self.db.create()
        self.assertEqual(self.change()["turns"][0]["status"],"pending")

    def test_timeout_never_approves(self):
        self.change()
        self.now += 31
        with self.assertRaises(Problem):
            self.act("choose", "owner", id=1, choice="once")
        self.assertEqual(self.act("state")["turns"][0]["code"],"timeout")

    def test_hangup_during_playback_unknown(self):
        self.change()
        self.act("choose", "owner", id=1, choice="once")
        self.act("claim", id=1)
        self.assertEqual(self.act("end")["turns"][0]["status"], "unknown")
        with self.assertRaises(Problem):
            self.act("played", id=1)

    def test_failure_and_unconfirmed_end(self):
        self.change()
        self.assertEqual(self.act("end")["turns"][0]["status"], "unconfirmed")
        self.keys = self.db.create()
        self.act("say",text="放三号门柜可以吗",nonce="one")
        self.act("claim",id=1)
        self.assertEqual(self.act("failed",id=1)["turns"][0]["status"],"unknown")

    def test_unrecognized_and_sensitive(self):
        for words in ("别放三号门柜", "放三号门柜还是门口", "不是三号门柜"):
            self.assertEqual(route_text(words)[0],"clarify")
        self.assertEqual(route_text("先付款再放三号门柜")[0],"stop")

    def test_correction_and_competing_double_taps(self):
        from concurrent.futures import ThreadPoolExecutor
        self.change()
        data=dict(text="门口不方便，改放西门可以吗？", nonce="correction", replaces=1)
        state=self.act("say",**data)
        self.assertEqual(self.act("say",**data),state)
        self.assertEqual(state["turns"][0]["status"],"superseded")
        with self.assertRaises(Problem):
            self.act("choose","owner",id=1,choice="once")
        def tap(_):
            try:
                self.act("choose","owner",id=2,choice="once")
                return True
            except Problem as exc:
                self.assertEqual(exc.status,409)
                return False
        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertEqual(sum(pool.map(tap,range(2))),1)
        self.assertEqual(self.act("claim",id=2)["turns"][1]["code"],"west")
        with self.assertRaises(Problem):
            self.act("claim",id=2)

    def test_correction_after_choice_before_playback(self):
        self.change()
        self.act("choose","owner",id=1,choice="once")
        self.act("say",text="改放西门",nonce="west",replaces=1)
        with self.assertRaises(Problem):
            self.act("claim",id=1)
        self.assertEqual(self.act("state")["turns"][1]["status"],"pending")
