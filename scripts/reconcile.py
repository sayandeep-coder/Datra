"""Owner-run: reconcile source/accepted/rejected/database counts. python -m scripts.reconcile"""
from database.reconcile import main

if __name__ == "__main__":
    raise SystemExit(main())
