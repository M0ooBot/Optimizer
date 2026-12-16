"""Portable mission observation representation for saved and live evidence."""

DENSE_EVIDENCE = {"strips", "strip_profile", "strip_rows"}


def observation_summary(value):
    """Retain the portable observation used by the benchmark batch transport."""
    if isinstance(value, dict):
        return {key: observation_summary(item) for key, item in value.items() if key not in DENSE_EVIDENCE}
    if isinstance(value, (list, tuple)):
        return [observation_summary(item) for item in value]
    return value
