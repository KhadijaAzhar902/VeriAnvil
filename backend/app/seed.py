"""Seeds one clearly synthetic example benchmark (original content, no third-party material)."""
from sqlalchemy import select

from app.core.db import SessionLocal
from app.models import Benchmark, Task


def seed() -> None:
    with SessionLocal() as db:
        if db.scalar(select(Benchmark).where(Benchmark.name == "synthetic-demo")):
            print("already seeded")
            return
        b = Benchmark(name="synthetic-demo", description="Synthetic example benchmark for local development.",
                      source="synthetic")
        b.tasks = [
            Task(slug="fizzbuzz", title="Implement FizzBuzz", instructions="Write fizzbuzz(n) returning a list of strings.",
                 environment={"image": "python:3.12-slim", "timeout_s": 30, "memory_mb": 256}),
            Task(slug="word-count", title="Word frequency counter", instructions="Return word counts for a string.",
                 environment={"image": "python:3.12-slim", "timeout_s": 30, "memory_mb": 256}),
        ]
        db.add(b)
        db.commit()
        print("seeded", b.id)


if __name__ == "__main__":
    seed()
