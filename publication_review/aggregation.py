"""Four independent half-point readings of the frozen introduction rubric."""

INTRO_RUNS = 4
MIN_VALID_INTRO_RUNS = 3


def summarize(scores, dimensions):
    """Preserve all four slot positions, including missing readings."""
    ticks = {
        run: [round(2 * value) for value in row]
        for run, row in enumerate(scores, 1) if row is not None
    }
    n = len(ticks)
    totals = [sum(ticks[r]) / 2 if r in ticks else None for r in range(1, INTRO_RUNS + 1)]
    summary = {
        "planned_runs": INTRO_RUNS, "min_valid_runs": MIN_VALID_INTRO_RUNS, "valid_runs": n,
        "run_totals": totals, "medoid_run": None, "medoid_total": None,
        "total_min": None, "total_max": None, "below_two_count": None, "boundary_dimensions": None,
    }
    if n < MIN_VALID_INTRO_RUNS:
        return summary, None, None
    sums = [sum(col) for col in zip(*ticks.values())]
    # Insertion order is slot order. min() selects the earliest tied medoid.
    medoid = min(ticks, key=lambda r: sum(abs(t * n - s) for t, s in zip(ticks[r], sums)))
    items = {}
    for j, dim in enumerate(dimensions):
        values = [row[j] for row in ticks.values()]
        lo, hi = min(values), max(values)
        items[dim] = {
            "score": round(sums[j] / (2 * n), 4),
            "medoid_score": ticks[medoid][j] / 2,
            "run_scores": [row[j] if row is not None else None for row in scores],
            "boundary_warning": hi - lo >= 2 or lo < 4 <= hi,
        }
    valid_totals = [t for t in totals if t is not None]
    summary.update(
        medoid_run=medoid, medoid_total=totals[medoid - 1],
        total_min=min(valid_totals), total_max=max(valid_totals),
        below_two_count=sum(s < 4 * n for s in sums),
        boundary_dimensions=[dim for dim in dimensions if items[dim]["boundary_warning"]],
    )
    return summary, round(sum(sums) / (2 * n), 4), items
