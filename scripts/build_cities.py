"""Turn the reviewed proposal into config/cities.yml.

uv run python scripts/build_cities.py
"""

from pathlib import Path

import yaml

from aqcourt.config import load_yaml

PROPOSAL = Path("data/raw/feasibility/proposed_cities.yml")
OUTPUT = Path("config/cities.yml")


def main() -> None:
    cities = []
    for city in load_yaml(PROPOSAL)["cities"]:
        cities.append(
            {
                "city_id": city["name"].lower().replace(" ", "-"),
                "name": city["name"],
                "country_code": city["country_code"],
                "lat": city["lat"],
                "lon": city["lon"],
                "monitors": [
                    {
                        "location_id": sensor["location_id"],
                        "sensor_id": sensor["sensor_id"],
                        "name": sensor["name"],
                        "lat": sensor["lat"],
                        "lon": sensor["lon"],
                        "kind": "reference" if sensor["is_monitor"] else "low-cost",
                        "provider": sensor["provider"],
                        "licence": ", ".join(sensor["licences"]),
                    }
                    for sensor in city["sensors"]
                ],
            }
        )
    with OUTPUT.open("w", encoding="utf-8") as handle:
        yaml.safe_dump({"cities": cities}, handle, sort_keys=False, allow_unicode=True)
    print(f"wrote {len(cities)} cities to {OUTPUT}")


if __name__ == "__main__":
    main()
