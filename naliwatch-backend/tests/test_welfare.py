from datetime import date
from types import SimpleNamespace as W

from app.services.welfare import blockers, compare_routes

TODAY = date(2026, 12, 25)


def worker(until, fit=True):
    return W(training_valid_until=until, medical_fit=fit, fit_valid_until=until)


def test_clearance():
    assert blockers(worker(TODAY), TODAY) == []
    assert len(blockers(worker(date(2026, 12, 24)), TODAY)) == 2
    assert len(blockers(worker(TODAY, fit=False), TODAY)) == 1
    assert blockers(None, TODAY)


def test_batched_route_is_shorter_for_neighbours():
    r = compare_routes([[29.10, 75.70], [29.15, 75.72], [29.151, 75.721], [29.20, 75.75]])
    assert r["optimised"]["km"] < r["unoptimised"]["km"]
