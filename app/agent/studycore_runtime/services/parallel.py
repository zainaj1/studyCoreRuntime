"""Run independent model calls side by side without exceeding the account's throughput."""

from concurrent.futures import ThreadPoolExecutor
from contextvars import copy_context

MAX_PARALLEL_CALLS = 4


def run_parallel(function, items):
    """Return results in input order. Each worker keeps the caller's job tag for usage logs."""
    items = list(items)
    if len(items) <= 1:
        return [function(item) for item in items]
    with ThreadPoolExecutor(max_workers=min(MAX_PARALLEL_CALLS, len(items))) as pool:
        futures = [pool.submit(copy_context().run, function, item) for item in items]
        try:
            return [future.result() for future in futures]
        except BaseException:
            for future in futures:
                future.cancel()  # Do not pay for calls that have not started.
            raise
