"""Owner-run: python -m scripts.load_enrichment [--yes]  (after migrate --apply for 008)"""
from database.enrichment_loader import main

raise SystemExit(main())
