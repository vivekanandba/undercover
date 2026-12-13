"""Work the claims queue: uv run -m agent, or one claim: uv run -m agent CLM-1001"""

import sys
from uuid import uuid4

from agent.main import run, waiting_claims


def main(claim_ids: list[str]) -> None:
    """Work the given claims, or every waiting claim in queue order."""
    for claim_id in claim_ids or waiting_claims():
        print(f"{claim_id}: {run(claim_id, str(uuid4()))}\n", flush=True)


if __name__ == "__main__":
    main(sys.argv[1:])
