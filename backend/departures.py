"""Compare the requested departure with the next two hours on the same day."""

START_HOURS = range(7, 20)


def compare_window(counts):
    # Prefer the earliest time on ties, including the original departure.
    offset = min(range(3), key=counts.__getitem__)
    return offset, int(counts[0] - counts[offset])
