from __future__ import annotations

import statistics
from typing import Dict, List

from .cards import Deck
from .models import Room


def vote_distribution(room: Room) -> List[Dict]:
    counts: Dict[str, int] = {}
    for participant in room.participants.values():
        if participant.vote:
            counts[participant.vote] = counts.get(participant.vote, 0) + 1
    return [{"value": card, "count": counts[card]} for card in Deck.CARDS if card in counts]


def hesitation_report(room: Room) -> List[Dict]:
    """Aggregate: how many DISTINCT people hesitated between each adjacent pair."""
    buckets: Dict[str, Dict] = {}
    for participant in room.participants.values():
        counted = set()
        for hesitation in participant.hesitations:
            bucket = buckets.setdefault(hesitation.pair,
                                        {"people": set(), "events": 0, "gaps": []})
            bucket["events"] += 1
            bucket["gaps"].append(hesitation.gap_seconds)
            if hesitation.pair not in counted:
                bucket["people"].add(participant.display_name)
                counted.add(hesitation.pair)

    report = [{
        "pair": pair,
        "people_count": len(data["people"]),
        "people": sorted(data["people"]),
        "events": data["events"],
        "avg_rethink_sec": round(sum(data["gaps"]) / len(data["gaps"]), 1),
        "max_rethink_sec": max(data["gaps"]),
    } for pair, data in buckets.items()]
    report.sort(key=lambda item: (-item["people_count"], -item["events"]))
    return report


def build_results(room: Room) -> Dict:
    """Supporting information only — the tool never decides the estimate."""
    participants = list(room.participants.values())
    votes = [p.vote for p in participants if p.vote]
    numeric = [int(v) for v in votes if v != Deck.UNSURE]
    distribution = vote_distribution(room)

    unanimous = (str(numeric[0])
                 if numeric and len(set(numeric)) == 1 and Deck.UNSURE not in votes
                 else None)

    return {
        "participants": len(participants),
        "votes_cast": len(votes),
        "distribution": distribution,
        "min": str(min(numeric)) if numeric else None,
        "max": str(max(numeric)) if numeric else None,
        "average": round(statistics.mean(numeric), 2) if numeric else None,
        "median": statistics.median(numeric) if numeric else None,
        "unanimous": unanimous,
        "unsure_votes": next((d["count"] for d in distribution
                              if d["value"] == Deck.UNSURE), 0),
        "hesitations": hesitation_report(room),
        "notes": [{"name": p.display_name, "vote": p.vote or "-",
                   "note": p.note.strip(), "online": p.online}
                  for p in sorted(participants, key=lambda p: p.display_name)
                  if p.note.strip()],
    }
