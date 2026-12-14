"""Ladder-wide records ("Biggest Elo gain in a tournament: Alice +130", "Biggest upset", ...).

Pure function over stored ladder entries (engine.compute_ladder output, as storage returns it):
each entry's tournament rows hold the rating at the start of the tournament and the Elo change
of every match, which is enough to rebuild each player's rating before every match.
"""
from __future__ import annotations

from statistics import pstdev

CONSISTENT_MIN_TOURNAMENTS = 5  # "Most consistent" needs this many tournaments (fewer: 3)


def _t(row: dict) -> dict:
    return {"tournamentId": row["tournamentId"], "name": row["name"], "date": row["date"]}


def _p(pid: str, names: dict) -> dict:
    return {"playerId": pid, "displayName": names.get(pid, "?")}


def _pick(candidates, key):
    """The candidate with the highest key; ties go to whoever did it first (date, then tournament name)."""
    best = None
    for c in candidates:
        k = key(c)
        if best is None or k > best[0] or (k == best[0] and (c["date"], c["name"]) < (best[1]["date"], best[1]["name"])):
            best = (k, c)
    return best and best[1]


def compute_records(entries: dict[str, dict], names: dict[str, str]) -> list[dict]:
    """Records of one ladder. entries: {playerId: ladder entry} of the players to consider (the
    ranked ones: provisional players show no Elo); names: {playerId: display name}.

    Each record: {id, title, value, unit, players: [{playerId, displayName}], detail, tournament?}.
    Records nobody holds yet are left out.
    """
    tourneys, matches = [], []  # flattened rows, each with its player id
    for pid, e in entries.items():
        for row in e["tournaments"]:
            tourneys.append({**row, "pid": pid})
    # rating before each match: the tournament's starting rating plus the earlier matches' changes
    before = {}  # (pid, tournamentId, round) -> rating
    for row in tourneys:
        rating = row["ratingBefore"]
        for m in row["matches"]:
            before[(row["pid"], row["tournamentId"], m["round"])] = rating
            rating += m["delta"]
    for row in tourneys:
        for m in row["matches"]:
            if not m["opponentId"]:
                continue  # bye
            opp = before.get((m["opponentId"], row["tournamentId"], m["round"]))
            matches.append({**m, "pid": row["pid"], "tournament": _t(row), "date": row["date"], "name": row["name"],
                            "rating": before[(row["pid"], row["tournamentId"], m["round"])], "oppRating": opp})

    out = []

    def add(rid, title, value, unit, pids, detail="", tournament=None):
        rec = {"id": rid, "title": title, "value": round(value, 1), "unit": unit,
               "players": [_p(p, names) for p in pids], "detail": detail}
        if tournament:
            rec["tournament"] = tournament
        out.append(rec)

    def wld(r):
        return f"{r['wins']}-{r['losses']}-{r['draws']}"

    # --- per tournament
    gain = _pick((r for r in tourneys if r["delta"] > 0), lambda r: r["delta"])
    if gain:
        add("tournamentGain", "Biggest Elo gain in a tournament", gain["delta"], "elo", [gain["pid"]],
            f"went {wld(gain)}", _t(gain))
    loss = _pick((r for r in tourneys if r["delta"] < 0), lambda r: -r["delta"])
    if loss:
        add("tournamentLoss", "Biggest Elo loss in a tournament", loss["delta"], "elo", [loss["pid"]],
            f"went {wld(loss)}", _t(loss))

    # --- per match
    def vs(m):
        return f"{m['result']} {m['score']} vs {names.get(m['opponentId'], '?')}"

    mgain = _pick((m for m in matches if m["delta"] > 0), lambda m: m["delta"])
    if mgain:
        add("matchGain", "Biggest Elo gain in a single match", mgain["delta"], "elo", [mgain["pid"], mgain["opponentId"]],
            vs(mgain), mgain["tournament"])
    mloss = _pick((m for m in matches if m["delta"] < 0), lambda m: -m["delta"])
    if mloss:
        add("matchLoss", "Biggest Elo loss in a single match", mloss["delta"], "elo", [mloss["pid"], mloss["opponentId"]],
            vs(mloss), mloss["tournament"])

    # wins against a higher-rated (ranked) opponent
    upsets = [m for m in matches if m["result"] == "W" and m["oppRating"] is not None and m["oppRating"] > m["rating"]]
    upset = _pick(upsets, lambda m: m["oppRating"] - m["rating"])
    if upset:
        add("upset", "Biggest surprise", upset["oppRating"] - upset["rating"], "gap", [upset["pid"], upset["opponentId"]],
            f"{round(upset['rating'])} beat {round(upset['oppRating'])} ({upset['score']})", upset["tournament"])
    if upsets:
        counts = {}
        for m in upsets:
            counts[m["pid"]] = counts.get(m["pid"], 0) + 1
        pid = min(counts, key=lambda p: (-counts[p], names.get(p, "").casefold()))
        add("giantSlayer", "Giant slayer", counts[pid], "wins", [pid], "most wins against higher-rated players")

    # --- per player
    def top(stat, rid, title, unit, detail=lambda e: "", low=0):
        pid = min((p for p in entries if entries[p]["stats"].get(stat, 0) > low),
                  key=lambda p: (-entries[p]["stats"][stat], names.get(p, "").casefold()), default=None)
        if pid:
            add(rid, title, entries[pid]["stats"][stat], unit, [pid], detail(entries[pid]))

    top("peakRating", "peak", "Highest peak rating", "elo", lambda e: f"on {e['stats']['peakDate']}" if e["stats"].get("peakDate") else "")
    top("longestWinStreak", "winStreak", "Longest win streak", "matches")
    top("longestLossStreak", "lossStreak", "Longest losing streak", "matches")
    top("tournamentCount", "mostActive", "Most tournaments played", "tournaments",
        lambda e: f"{e['stats']['matches']} matches")

    # smallest spread of per-tournament Elo changes
    for need in (CONSISTENT_MIN_TOURNAMENTS, 3):
        steady = {p: pstdev([r["delta"] for r in e["tournaments"]]) for p, e in entries.items()
                  if len(e["tournaments"]) >= need}
        if steady:
            pid = min(steady, key=lambda p: (steady[p], names.get(p, "").casefold()))
            add("consistent", "Most consistent", steady[pid], "spread", [pid],
                f"Elo changes by ±{steady[pid]:.1f} per tournament on average over {len(entries[pid]['tournaments'])} tournaments")
            break

    # most-played pairing; each match is in both players' rows, so count it from the lower id only
    pairs = {}
    for m in matches:
        if m["oppRating"] is None or m["pid"] > m["opponentId"]:
            continue
        p = pairs.setdefault((m["pid"], m["opponentId"]), [0, 0, 0])
        p["WLD".index(m["result"])] += 1
    if pairs:
        (a, b), (w, l, d) = min(pairs.items(), key=lambda kv: (-sum(kv[1]), names.get(kv[0][0], ""), names.get(kv[0][1], "")))
        if w + l + d > 1:
            add("rivalry", "Biggest rivalry", w + l + d, "matches", [a, b],
                f"{names.get(a, '?')} leads {w}-{l}-{d}" if w >= l else f"{names.get(b, '?')} leads {l}-{w}-{d}")
    return out
