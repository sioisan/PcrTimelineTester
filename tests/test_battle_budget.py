from types import SimpleNamespace

from PcrTimelineTester import modes
from PcrTimelineTester.battle_budget import search_battles


def test_ga_estimate_includes_all_restarts_and_review_seeds():
    settings = SimpleNamespace(
        generations=3, population=4, islands=2, restarts=2, samples=5,
    )

    assert search_battles(modes.GA, settings) == ((3 + 1) * 4 * 2 * 2 + 2) * 5


def test_anneal_estimate_counts_iterations_per_restart_and_shared_baseline():
    settings = SimpleNamespace(iterations=30, restarts=3, samples=2)

    assert search_battles(modes.ANNEAL, settings) == (30 * 3 + 2) * 2


def test_cycle_estimate_scales_branch_continuations_by_samples_and_restarts():
    settings = SimpleNamespace(
        depth=4, width=2, candidates=10, polish_limit=0, polish_stalls=0,
        sweep_step=0, battle_time=90, samples=3, restarts=2,
        branch_starts=1, review_seeds=0, timing_radius=0,
    )

    # Main searches use 164 candidate slots each. Branches cover 6 remaining
    # layers across the four saved depths, with 20 candidate slots per layer.
    assert search_battles(modes.CYCLE, settings) == (164 * 2 + 6 * 20 * 2) * 3 + 2 * 3
