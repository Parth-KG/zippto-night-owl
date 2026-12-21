"""Download the Zippto Night Owl dataset and unzip it into data/raw/."""

import urllib.request
import zipfile
from pathlib import Path

URL = "https://d2ufls9ug2ki79.cloudfront.net/uploaded/1797833337810-zippto_night_owl_v1.1.zip"
RAW_DIR = Path(__file__).resolve().parent.parent / "data" / "raw"


def main():
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    zip_path = RAW_DIR / "zippto_night_owl_v1.1.zip"
    if not zip_path.exists():
        print(f"Downloading {URL}")
        urllib.request.urlretrieve(URL, zip_path)
    with zipfile.ZipFile(zip_path) as zf:
        zf.extractall(RAW_DIR)
        print("Extracted:", ", ".join(sorted(zf.namelist())))


if __name__ == "__main__":
    main()
