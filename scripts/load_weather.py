"""Owner-run: load optional weather tables. python -m scripts.load_weather [--yes]"""
from database.weather_loader import main

if __name__ == "__main__":
    raise SystemExit(main())
