"""Run the full ETL pipeline: python pipeline.py --pages 10"""
import argparse
import logging
import time

from src.config import PROCESSED_DIR
from src.extract import extract, load_raw
from src.transform import transform

log = logging.getLogger("pipeline")


def main() -> None:
    parser = argparse.ArgumentParser(description="TMDb -> Postgres movie pipeline")
    parser.add_argument("--pages", type=int, default=5, help="TMDb discover pages to pull (20 movies each)")
    parser.add_argument("--sort-by", default="vote_count.desc",
                        help="TMDb discover sort, e.g. vote_count.desc or popularity.desc")
    parser.add_argument("--raw-file", help="Skip the API and re-process a saved raw JSON file")
    parser.add_argument("--dry-run", action="store_true", help="Extract + transform only, don't write to Postgres")
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)-7s %(name)s: %(message)s")
    start = time.perf_counter()

    # Extract
    if args.raw_file:
        log.info("Using saved raw file %s", args.raw_file)
        raw = load_raw(args.raw_file)
    else:
        raw, _ = extract(pages=args.pages, sort_by=args.sort_by)

    # Transform
    tables = transform(raw)
    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    tables["genre_summary"].to_csv(PROCESSED_DIR / "genre_summary.csv", index=False)
    log.info("Genre summary for this batch:\n%s", tables["genre_summary"].head(10).to_string(index=False))

    # Load
    if args.dry_run:
        log.info("Dry run: skipping load")
    else:
        from src.load import load
        load(tables)

    log.info("Pipeline finished in %.1fs", time.perf_counter() - start)


if __name__ == "__main__":
    main()
