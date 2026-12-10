"""CLI entrypoint for `python -m src.clinical_trials`."""

from src.clinical_trials.trial_simulator import main

if __name__ == "__main__":
    raise SystemExit(main())
