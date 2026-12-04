"""Rebuild routing/data/places.csv.gz from a GeoNames ``US.txt`` dump.

Only needed if you want to refresh the gazetteer:
    curl -O https://download.geonames.org/export/dump/US.zip && unzip US.zip US.txt
    python manage.py build_places US.txt
"""

import csv
import gzip

from django.core.management.base import BaseCommand

from routing.services.places import PLACES_FILE, STATE_CODES, place_key


class Command(BaseCommand):
    help = "Build the compact US places gazetteer from GeoNames US.txt"

    def add_arguments(self, parser):
        parser.add_argument("geonames_txt")

    def handle(self, *args, geonames_txt, **opts):
        best: dict[tuple[str, str], tuple[int, str, str]] = {}
        with open(geonames_txt, encoding="utf-8") as fh:
            for line in fh:
                f = line.split("\t")
                if f[6] != "P" or f[10] not in STATE_CODES:  # populated places in US states only
                    continue
                population = int(f[14] or 0)
                for name in {f[1], f[2]}:  # display name and ASCII name
                    key = (place_key(name), f[10])
                    if key not in best or population > best[key][0]:
                        best[key] = (population, f[4], f[5])
        with gzip.open(PLACES_FILE, "wt", encoding="utf-8", newline="", compresslevel=9) as out:
            writer = csv.writer(out)
            for (key, state), (_, lat, lon) in sorted(best.items()):
                writer.writerow([key, state, lat, lon])  # pre-normalised: loading needs no regex
        self.stdout.write(self.style.SUCCESS(f"{len(best)} places -> {PLACES_FILE}"))
