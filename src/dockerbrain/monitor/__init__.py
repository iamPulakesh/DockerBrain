"""Monitor — container stats polling and log analysis.

Nothing is imported here on purpose: the Docker SDK is slow to load, and the dashboard
must be able to use light modules such as `snapshot` without paying for it.
"""
