from trips.services.recommendation import RouteScore, compare, explain, format_duration, rank
from trips.services.risk import RiskLevel

H, S, N, L = RiskLevel.HIGH, RiskLevel.SEVERE, RiskLevel.NO_TRAVEL, RiskLevel.LOW


def score(rid, hours, **miles) -> RouteScore:
    levels = {RiskLevel[k.upper()]: v for k, v in miles.items()}
    return RouteScore(route_id=rid, name=f"Route {rid}", duration_s=hours * 3600, distance_mi=500, miles_by_level=levels)


def ids(scores):
    return [s.route_id for s in rank(scores)]


def test_fewest_severe_miles_beats_faster_route():
    fast = score("A", 8, low=450, severe=50)
    slow = score("B", 10, low=500)
    assert ids([fast, slow]) == ["B", "A"]


def test_high_miles_break_severe_tie():
    a = score("A", 8, low=400, high=100)
    b = score("B", 9, low=480, high=20)
    assert ids([a, b]) == ["B", "A"]


def test_average_risk_breaks_high_tie():
    a = score("A", 8, low=100, moderate=400)
    b = score("B", 9, low=400, moderate=100)
    assert ids([a, b]) == ["B", "A"]


def test_travel_time_is_final_tiebreaker():
    a = score("A", 9, low=500)
    b = score("B", 8, low=500)
    c = score("C", 8.5, low=500)
    assert ids([a, b, c]) == ["B", "C", "A"]


def test_no_travel_miles_are_worse_than_severe():
    a = score("A", 8, low=480, no_travel=20)
    b = score("B", 8, low=400, severe=100)
    assert ids([a, b]) == ["B", "A"]


def test_tiny_differences_are_ignored():
    a = score("A", 8, low=499.8, high=0.2)
    b = score("B", 9, low=500)
    assert ids([a, b]) == ["A", "B"]  # 0.2 mi of High is within tolerance; faster wins


def test_average_risk_is_distance_weighted():
    s = score("A", 1, low=300, high=100)
    assert s.avg_risk == (2 * 100) / 400
    assert s.max_level is H


def test_compare_reports_deciding_criterion():
    outcome, index = compare(score("A", 8, low=500), score("B", 8, low=450, severe=50))
    assert outcome == -1 and index == 1


def test_explanation_tradeoff():
    ranked = rank([score("A", 8, low=450, high=50), score("B", 9, low=500), score("C", 10, low=500)])
    out = explain(ranked)
    assert out["route_id"] == "B" and out["verdict"] == "tradeoff"
    assert "1 h" in out["headline"]
    assert {c["route_id"] for c in out["comparisons"]} == {"A", "C"}


def test_explanation_no_travel_warning():
    ranked = rank([score("A", 8, low=480, no_travel=20), score("B", 8, low=470, no_travel=30)])
    assert explain(ranked)["verdict"] == "no_travel"


def test_format_duration():
    assert format_duration(45 * 60) == "45 min"
    assert format_duration(2 * 3600) == "2 h"
    assert format_duration(3 * 3600 + 5 * 60) == "3 h 5 min"
