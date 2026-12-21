"""Online answer eligibility for experiment one. All clocks use request time."""
from dataclasses import dataclass
from math import isfinite

DAY = 86400


@dataclass(frozen=True)
class ReusePolicy:
    subject: bool = False
    ttl_minutes: int | None = None
    budget: float | None = None
    # A frozen tuple of (domain, observed notices per historical day).
    daily_counts: tuple[tuple[str, int], ...] = ()

    def __post_init__(self):
        if self.ttl_minutes is not None:
            if self.ttl_minutes <= 0 or not isfinite(self.ttl_minutes) or self.budget is not None:
                raise ValueError("Fixed TTL must be positive and exclusive of exposure gating")
        if self.budget is not None:
            if not isfinite(self.budget) or self.budget <= 0 or not self.daily_counts:
                raise ValueError("Adaptive gating requires a positive budget and history")
            if any(n <= 0 or not isfinite(n) for _, n in self.daily_counts):
                raise ValueError("Missing historical update rate")

    def window(self, domain: str, now: float, notices: int) -> tuple[float, float]:
        """Return the stamp to store at query start and the oldest eligible stamp.

        Adaptive stamp differences equal twice the exposure times DAY. The
        stamp embeds the notice count, so ordinary hits cannot extend validity.
        """
        if self.budget is not None:
            daily = dict(self.daily_counts)[domain]
            stamp = daily * now + DAY * notices
            return stamp, stamp - 2 * DAY * self.budget
        if self.ttl_minutes is not None:
            return now, now - 60 * self.ttl_minutes
        return now, -float("inf")
