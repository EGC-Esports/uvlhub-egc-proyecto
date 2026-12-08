"""Pass/fail thresholds for the load tests (DEC-018, issue #38).

Loaded next to the real locustfiles (Locust accepts a comma-separated ``-f``)::

    locust -f app/features/auth/tests/locustfile.py,tests/locust_thresholds.py ...

It defines no User class, only two command-line options and a ``quitting``
listener that decides the exit code from the final statistics:

* ``--max-fail-ratio`` (``LOCUST_MAX_FAIL_RATIO``): highest share of failed
  requests that still passes, between 0 and 1. Default 0.01 (1 %). By default
  Locust fails on a single error, which against a real deployment reached over
  the internet turns one network blip into a red release.
* ``--max-p95`` (``LOCUST_MAX_P95``): highest 95th percentile response time in
  milliseconds across all requests. 0 disables the check, which is the default
  until the team fixes the limit from a baseline run against preproduction.

A run that made no request at all also fails: it means the target was not
reached, not that the application is fast.
"""

import logging

from locust import events

logger = logging.getLogger(__name__)


@events.init_command_line_parser.add_listener
def add_threshold_options(parser):
    parser.add_argument(
        "--max-fail-ratio",
        type=float,
        default=0.01,
        env_var="LOCUST_MAX_FAIL_RATIO",
        help="Highest share of failed requests (0-1) that still passes. Default 0.01.",
    )
    parser.add_argument(
        "--max-p95",
        type=int,
        default=0,
        env_var="LOCUST_MAX_P95",
        help="Highest 95th percentile response time in ms. 0 disables the check.",
    )


def threshold_violations(total, max_fail_ratio: float, max_p95: int) -> list[str]:
    """Return a human-readable line per broken threshold, empty if all pass."""
    if total.num_requests == 0:
        return ["no request was made: the target host was not reached"]

    violations = []
    if total.fail_ratio > max_fail_ratio:
        violations.append(f"failure ratio {total.fail_ratio:.2%} is above the limit of {max_fail_ratio:.2%}")

    if max_p95 > 0:
        p95 = total.get_response_time_percentile(0.95)
        if p95 > max_p95:
            violations.append(f"95th percentile of {p95} ms is above the limit of {max_p95} ms")

    return violations


@events.quitting.add_listener
def check_thresholds(environment, **_kwargs):
    options = environment.parsed_options
    if options is None:
        # Library use (no command line): leave Locust's own exit code alone.
        return

    violations = threshold_violations(environment.stats.total, options.max_fail_ratio, options.max_p95)
    for violation in violations:
        logger.error("Load test threshold broken: %s", violation)

    # Setting it always, also to 0, replaces Locust's default of failing on the
    # first error with the ratio above.
    environment.process_exit_code = 1 if violations else 0
