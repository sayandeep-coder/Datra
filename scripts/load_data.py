"""Owner-run: load processed CSVs. python -m scripts.load_data [--yes]"""
from database.loaders import main

if __name__ == "__main__":
    raise SystemExit(main())
