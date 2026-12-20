"""Work the queue with the UnderCover Agent: uv run -m agent [--cap 5] [CLM-1001]"""

import argparse
import sys

from dotenv import load_dotenv

from agent.api import ApiError
from agent.harness import work_claim, work_queue


def main(args: list[str]) -> None:
    """Work the claim named on the command line, or the waiting claims up to a cap."""
    parser = argparse.ArgumentParser(
        prog="uv run -m agent", description="Work the claims queue."
    )
    parser.add_argument("claim_id", nargs="?", help="work this one claim")
    parser.add_argument("--cap", type=int, help="work at most this many claims")
    options = parser.parse_args(args)
    if options.cap is not None and options.cap < 1:
        parser.error("--cap must be at least 1")
    if options.claim_id:
        try:
            print(work_claim(options.claim_id))
        except ApiError as error:  # the backend wouldn't start the claim
            print(f"{options.claim_id}  not started: {error}")
    else:
        print(work_queue(options.cap))


if __name__ == "__main__":
    load_dotenv(override=True)
    main(sys.argv[1:])
