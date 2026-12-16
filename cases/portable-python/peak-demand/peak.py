"""Find the earliest three-hour window with the greatest total energy use."""

from collections import deque
import csv
import json
from pathlib import Path
import sys


def summarize(rows):
    window = deque()
    total = current = hours = 0
    peak = start = None
    for row in rows:
        if int(row["hour"]) != hours or hours >= 24:
            raise ValueError("Expected consecutive hours from 0 through 23")
        hours += 1
        energy = sum(int(row[site]) for site in ("north_kwh", "south_kwh", "west_kwh"))
        total += energy
        window.append(energy)
        current += energy
        if len(window) > 3:
            current -= window.popleft()
        if len(window) == 3 and (peak is None or current > peak):
            peak, start = current, hours - 3
    if hours != 24:
        raise ValueError("Expected exactly 24 hourly readings per site")
    return {"day_kwh": total, "peak_kwh": peak, "start_hour": start, "window_hours": 3}


if __name__ == "__main__":
    with Path(sys.argv[1]).open(encoding="utf-8", newline="") as stream:
        result = summarize(csv.DictReader(stream))
    Path(sys.argv[2]).write_bytes((json.dumps(result, sort_keys=True) + "\n").encode("ascii"))
