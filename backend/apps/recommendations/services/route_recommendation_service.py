"""Chooses the best route from per-route risk summaries.

Rules, in order:

1. A route with ANY stretch rated No Travel is unsafe. It is never recommended, whatever its other numbers.
2. A route with no weather forecast anywhere along it cannot be judged ("not assessed"). It is never
   recommended, so a missing forecast can never make a route look better than a measured one.
3. The remaining routes are ranked by, in this order, and each only breaks ties in the one before:
      a. fewest Severe-risk miles
      b. fewest High-risk miles
      c. lowest distance-weighted average risk
      d. shortest travel time
   A full tie keeps the original order (the first route listed wins).
4. If every route is unsafe the answer is "no safe route". Nothing is recommended.

Stretches with no forecast are not counted as any risk level in the ranking. Whenever a route has them,
that is stated as a caveat so the gap is never hidden.
"""

from collections.abc import Sequence

from apps.recommendations.domain import (
    Recommendation,
    RecommendationStatus,
    RouteCandidate,
    RouteStatus,
    RouteVerdict,
)
from apps.risk.domain import RiskLevel


def _miles(value: float) -> str:
    return f"{value:.1f} miles"


def _duration(seconds: float) -> str:
    minutes = round(seconds / 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours} h {minutes:02d} min" if hours else f"{minutes} min"


def _sentence(text: str) -> str:
    return text[0].upper() + text[1:]  # str.capitalize() would lowercase "Route 2"


def _average(candidate: RouteCandidate) -> float:
    average = candidate.summary.average_risk
    if average is None:  # cannot happen for a route with assessed miles; a corrupt summary must not rank
        raise ValueError(f"{candidate.name} has no average risk and cannot be ranked.")
    return average


def _ranking_key(candidate: RouteCandidate) -> tuple[float, float, float, int]:
    """The four ranking measures, rounded so that float noise cannot decide a tie.

    Miles and average risk are compared to 0.001 and travel time to the second. The ranking and the
    explanation of it both use this one function, so they can never disagree.
    """
    summary = candidate.summary
    return (
        round(summary.miles_by_level[RiskLevel.SEVERE], 3),
        round(summary.miles_by_level[RiskLevel.HIGH], 3),
        round(_average(candidate), 3),
        round(summary.duration_seconds),
    )


def _comparison(better: RouteCandidate, worse: RouteCandidate) -> tuple[str, str]:
    """(why ``better`` ranks ahead, why ``worse`` ranks behind), naming the first measure that differs."""
    b_severe, b_high, b_avg, b_seconds = _ranking_key(better)
    w_severe, w_high, w_avg, w_seconds = _ranking_key(worse)
    if b_severe != w_severe:
        return (
            f"it has the fewest Severe-risk miles ({_miles(b_severe)} against {_miles(w_severe)} on {worse.name})",
            f"more Severe-risk miles than {better.name} ({_miles(w_severe)} against {_miles(b_severe)})",
        )
    # From here on the wording is relative to the named route only. The winner is not necessarily the
    # lowest on these later measures across ALL routes (a route that lost on Severe miles may have
    # fewer High miles), so claiming "fewest" or "quickest" would overstate it.
    if b_high != w_high:
        return (
            f"it has the same Severe-risk miles as {worse.name} but fewer High-risk miles ({_miles(b_high)} against {_miles(w_high)})",
            f"same Severe-risk miles as {better.name} but more High-risk miles ({_miles(w_high)} against {_miles(b_high)})",
        )
    if b_avg != w_avg:
        return (
            f"it matches {worse.name} on Severe and High-risk miles but has a lower average risk ({b_avg:.2f} against {w_avg:.2f})",
            f"same Severe and High-risk miles as {better.name} but a higher average risk ({w_avg:.2f} against {b_avg:.2f})",
        )
    if b_seconds != w_seconds:
        return (
            f"it matches {worse.name} on risk and is quicker ({_duration(b_seconds)} against {_duration(w_seconds)})",
            f"same risk as {better.name} but slower ({_duration(w_seconds)} against {_duration(b_seconds)})",
        )
    return (
        f"every measure is equal to {worse.name}, so the first route listed is used",
        f"every measure is equal to {better.name}, which is listed first",
    )


def recommend(candidates: Sequence[RouteCandidate]) -> Recommendation:
    if not candidates:
        raise ValueError("At least one route is needed to make a recommendation.")

    if len({c.route_id for c in candidates}) != len(candidates):
        raise ValueError("Route ids must be unique.")

    unsafe = [c for c in candidates if c.summary.has_no_travel]
    not_assessed = [c for c in candidates if c.summary.highest_level is None]
    excluded = {c.route_id for c in (*unsafe, *not_assessed)}
    eligible = [c for c in candidates if c.route_id not in excluded]
    # sorted() is stable, so a full tie keeps the original order.
    ranked = sorted(eligible, key=_ranking_key)

    verdicts: dict[str, RouteVerdict] = {}
    for c in unsafe:
        no_travel = c.summary.miles_by_level[RiskLevel.NO_TRAVEL]
        detail = f"{_miles(no_travel)} are rated No Travel" if no_travel > 0 else "at least one checkpoint is rated No Travel"
        verdicts[c.route_id] = RouteVerdict(c.route_id, RouteStatus.UNSAFE, None, f"Unavailable: {detail}.")
    for c in not_assessed:
        verdicts[c.route_id] = RouteVerdict(
            c.route_id, RouteStatus.NOT_ASSESSED, None, "Not assessed: no weather forecast is available along this route."
        )

    if not ranked:
        return _without_recommendation(candidates, unsafe, not_assessed, verdicts)

    best = ranked[0]
    deciding_factor: str
    if len(ranked) > 1:
        deciding_factor = _comparison(best, ranked[1])[0]
        verdicts[best.route_id] = RouteVerdict(best.route_id, RouteStatus.RECOMMENDED, 1, f"Recommended: {deciding_factor}.")
        for rank, c in enumerate(ranked[1:], start=2):
            verdicts[c.route_id] = RouteVerdict(c.route_id, RouteStatus.ALTERNATIVE, rank, _sentence(_comparison(best, c)[1]) + ".")
    else:
        others = len(candidates) - 1
        deciding_factor = "it is the only route without No Travel conditions" if others else "it is the only route available"
        verdicts[best.route_id] = RouteVerdict(best.route_id, RouteStatus.RECOMMENDED, 1, f"Recommended: {deciding_factor}.")

    message = f"{best.name} is recommended: {deciding_factor}."
    # Answer the obvious question "why not the quicker route?" for every quicker route that ranks lower.
    for c in ranked[1:]:
        if round(c.summary.duration_seconds) < round(best.summary.duration_seconds):
            message += f" {c.name} is quicker but ranks lower: {_comparison(best, c)[1]}."
    if unsafe:
        message += f" {_name_list(unsafe)} {'is' if len(unsafe) == 1 else 'are'} unavailable because of No Travel conditions."
    if not_assessed:
        message += f" {_name_list(not_assessed)} could not be assessed because no forecast is available."

    return Recommendation(
        status=RecommendationStatus.RECOMMENDED,
        recommended_route_id=best.route_id,
        message=message,
        deciding_factor=deciding_factor,
        caveats=_coverage_caveats([*ranked]),
        verdicts=tuple(verdicts[c.route_id] for c in candidates),
    )


def _without_recommendation(
    candidates: Sequence[RouteCandidate],
    unsafe: list[RouteCandidate],
    not_assessed: list[RouteCandidate],
    verdicts: dict[str, RouteVerdict],
) -> Recommendation:
    if len(unsafe) == len(candidates):
        status = RecommendationStatus.NO_SAFE_ROUTE
        message = (
            "No safe route: every route has at least one stretch rated No Travel, so none can be recommended. "
            "Do not dispatch on any of these routes at this departure time."
        )
    else:
        status = RecommendationStatus.WEATHER_UNAVAILABLE
        parts = ["No route can be recommended."]
        if unsafe:
            parts.append(f"{_name_list(unsafe)} {'has' if len(unsafe) == 1 else 'have'} No Travel conditions.")
        parts.append(
            f"No weather forecast is available along {_name_list(not_assessed)}, so "
            f"{'its' if len(not_assessed) == 1 else 'their'} risk cannot be assessed."
        )
        message = " ".join(parts)
    return Recommendation(
        status=status,
        recommended_route_id=None,
        message=message,
        deciding_factor=None,
        caveats=(),
        verdicts=tuple(verdicts[c.route_id] for c in candidates),
    )


def _name_list(candidates: Sequence[RouteCandidate]) -> str:
    names = [c.name for c in candidates]
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


def _coverage_caveats(considered: Sequence[RouteCandidate]) -> tuple[str, ...]:
    return tuple(
        f"{c.name}: no weather forecast for {_miles(c.summary.unknown_miles)} of its {_miles(c.summary.total_distance_miles)}; "
        "the risk on those miles is not assessed."
        for c in considered
        if c.summary.unknown_miles > 0
    )
