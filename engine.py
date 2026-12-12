"""Reconcile event keys, report conflicts and aggregate accepted observations."""
from statistics import median


def analyze(rows, limit):
    events = {}
    for row in rows:
        events.setdefault(row["event"], set()).add((row["period"], row["minutes"]))
    periods = {}
    for observations in events.values():
        if len(observations) == 1:
            period, minutes = next(iter(observations))
            periods.setdefault(period, []).append(minutes)
    if not periods:
        raise ValueError("No unambiguous observations.")
    conflicts = sum(len(values) > 1 for values in events.values())
    details = [dict(period=key, count=len(values), median=median(values),
                    mean=round(sum(values)/len(values), 2), over=sum(v > limit for v in values))
               for key, values in sorted(periods.items())]
    accepted = sum(item["count"] for item in details)
    return dict(metric=accepted, unit="unique events", details=details,
                summary=f"Excluded {len(rows)-accepted} rows including {conflicts} conflicting keys. Over counts use a {limit} minute threshold.")
