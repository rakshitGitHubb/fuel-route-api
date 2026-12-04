"""Import the OPIS fuel price CSV into FuelStation.

* Canadian rows are dropped (the assignment is USA-only).
* The file has several quotes per OPIS ID (same stop, different price); we keep
  the lowest, i.e. the price a cost-minimising driver would actually pay.
* The CSV has no coordinates, so each stop is placed at its city centre via the
  offline GeoNames gazetteer. Stops whose city cannot be found are skipped.
"""

import csv
from decimal import Decimal
from pathlib import Path

from django.core.management.base import BaseCommand

from routing.models import FuelStation
from routing.services import places

DEFAULT_CSV = Path(places.PLACES_FILE).parent / "fuel_prices.csv"


class Command(BaseCommand):
    help = "Load fuel stations from the OPIS CSV (idempotent)"

    def add_arguments(self, parser):
        parser.add_argument("csv_path", nargs="?", default=str(DEFAULT_CSV))

    def handle(self, *args, csv_path, **opts):
        best: dict[int, dict] = {}
        with open(csv_path, encoding="utf-8", newline="") as fh:
            for row in csv.DictReader(fh):
                state = row["State"].strip().upper()
                if state not in places.STATE_CODES:
                    continue
                opis_id, price = int(row["OPIS Truckstop ID"]), Decimal(row["Retail Price"]).quantize(Decimal("0.0001"))
                if opis_id not in best or price < best[opis_id]["price"]:
                    best[opis_id] = {
                        "name": row["Truckstop Name"].strip(),
                        "address": row["Address"].strip(),
                        "city": row["City"].strip(),
                        "state": state,
                        "price": price,
                    }

        stations, unplaced = [], []
        for opis_id, s in best.items():
            coords = places.lookup(s["city"], s["state"])
            if coords is None:
                unplaced.append(f'{s["city"]}, {s["state"]}')
                continue
            stations.append(FuelStation(opis_id=opis_id, latitude=coords[0], longitude=coords[1], **s))

        FuelStation.objects.all().delete()
        FuelStation.objects.bulk_create(stations, batch_size=1000)
        self.stdout.write(self.style.SUCCESS(f"Loaded {len(stations)} US stations"))
        if unplaced:
            self.stdout.write(self.style.WARNING(f"Skipped {len(unplaced)} with unknown city: {sorted(set(unplaced))[:10]}..."))
