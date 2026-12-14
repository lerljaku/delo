import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from delo.api import App  # noqa: E402
from delo.elo import EloConfig  # noqa: E402
from delo.storage import LocalStorage  # noqa: E402

ADMIN = {"sub": "admin-1", "email": "admin@x", "cognito:groups": "[admin]"}

T1 = """round,player1,player2,player1_wins,player2_wins,draws
1,Alice,Bob,2,0,0
1,Carol,Dave,2,0,0
2,Alice,Carol,2,1,0
2,Bob,Dave,2,0,0
"""
# Dave, rated lowest after T1, beats Alice, rated highest: the biggest upset
T2 = """round,player1,player2,player1_wins,player2_wins,draws
1,Dave,Alice,2,0,0
1,Bob,Carol,2,1,0
2,Alice,Bob,2,0,0
2,Dave,Carol,0,2,0
"""


class RecordsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.app = App(LocalStorage(self.tmp.name), EloConfig(min_matches=1))
        for name, date, csv in (("One", "2026-01-01", T1), ("Two", "2026-02-01", T2)):
            body = {"content": csv, "name": name, "date": date, "type": "rel", "format": "modern"}
            status, r = self.app.handle("POST", "/api/tournaments", {}, body, ADMIN)
            self.assertEqual(status, 200, r)

    def records(self, **query):
        status, r = self.app.handle("GET", "/api/records", query, {}, {})
        self.assertEqual(status, 200, r)
        return {rec["id"]: rec for rec in r["records"]}

    def holder(self, rec):
        return rec["players"][0]["displayName"]

    def test_records_match_the_ladder(self):
        recs = self.records()
        board = {r["displayName"]: r for r in self.app.handle("GET", "/api/leaderboard", {}, {}, {})[1]["players"]}
        tours = {n: self.app.handle("GET", f"/api/players/{board[n]['playerId']}", {}, {}, {})[1]["tournaments"]
                 for n in board}
        deltas = [(t["delta"], n) for n, ts in tours.items() for t in ts]
        self.assertEqual(recs["tournamentGain"]["value"], max(deltas)[0])
        self.assertEqual(recs["tournamentLoss"]["value"], min(deltas)[0])
        self.assertEqual(self.holder(recs["tournamentLoss"]), min(deltas)[1])
        match_deltas = [m["delta"] for ts in tours.values() for t in ts for m in t["matches"]]
        self.assertEqual(recs["matchGain"]["value"], max(match_deltas))
        self.assertEqual(recs["matchLoss"]["value"], min(match_deltas))
        self.assertEqual(recs["peak"]["value"], max(r["summary"]["peakRating"] for r in board.values()))

        upset = recs["upset"]
        self.assertEqual([p["displayName"] for p in upset["players"]], ["Dave", "Alice"])
        self.assertEqual(upset["tournament"]["name"], "Two")
        self.assertGreater(upset["value"], 0)
        self.assertEqual(recs["winStreak"]["value"], 2)  # Alice: W, W, then L, W
        self.assertEqual(recs["rivalry"]["value"], 2)

    def test_hidden_and_provisional_players(self):
        pid = next(r["playerId"] for r in self.app.handle("GET", "/api/leaderboard", {}, {}, {})[1]["players"]
                   if r["displayName"] == "Dave")
        self.app.handle("POST", f"/api/admin/players/{pid}", {}, {"hidden": True}, ADMIN)
        self.assertEqual(self.holder(self.records()["upset"]), "Hidden player")

        strict = App(self.app.storage, EloConfig(min_matches=10))  # nobody ranked yet
        status, r = strict.handle("GET", "/api/records", {}, {}, {})
        self.assertEqual((status, r["records"]), (200, []))

    def test_bad_ladder(self):
        self.assertEqual(self.app.handle("GET", "/api/records", {"ladder": "x"}, {}, {})[0], 400)


if __name__ == "__main__":
    unittest.main()
