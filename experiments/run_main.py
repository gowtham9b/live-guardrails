"""Main study: seeds 0-49 x primary configurations and ablations."""

from common import MAIN_SEEDS, RESULTS, write_csv

from sim.controllers import ABLATIONS, PRIMARY
from sim.metrics import run_episode
from sim.params import calibrated


def main() -> None:
    p = calibrated()
    rows = [run_episode(seed, p, name) for name in PRIMARY + ABLATIONS for seed in MAIN_SEEDS]
    write_csv(RESULTS / "main_episodes.csv", rows)
    print(f"wrote {len(rows)} episodes")


if __name__ == "__main__":
    main()
