"""Rebuild the database from data/: uv run -m backend.seed"""

from backend.db import seed

if __name__ == "__main__":
    print(f"Seeded {seed()} claims")
