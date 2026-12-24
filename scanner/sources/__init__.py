"""One module per source. To add one, write a module with NAME and scan(), then list it here.

scan(fetcher, memory, today) returns a Result. `memory` is a dict that is
private to the source and kept between runs.
"""
from dataclasses import dataclass, field


@dataclass
class Result:
    records: list = field(default_factory=list)  # settlements read in this run
    seen: int | None = None   # items listed by the source; None if unchanged since last run
    closed: list = field(default_factory=list)   # source URLs now known to be closed
    problems: list = field(default_factory=list)  # pages that failed without stopping the source


def all_sources():
    # ftc.py is written and tested but switched off: ftc.gov answers HTTP 403 to
    # GitHub's servers, and Claim Watch does not work around refusals.
    from . import claimdepot, topclassactions
    return [topclassactions, claimdepot]
