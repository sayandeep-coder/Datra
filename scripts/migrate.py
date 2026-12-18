"""Owner-run: review/apply SQL migrations. python -m scripts.migrate [--apply]"""
from database.migrate import main

if __name__ == "__main__":
    raise SystemExit(main())
