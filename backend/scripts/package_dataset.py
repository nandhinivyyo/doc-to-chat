import argparse
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core.config import get_settings  # noqa: E402
from app.services.bootstrap_restore import create_dataset_bundle  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Package existing PDFs, SQLite DB, extracted data, chunks, and FAISS indexes into a seed .tar.gz bundle."
    )
    parser.add_argument(
        "--output",
        default=str(BACKEND_DIR.parent / "dataset_seed_bundle.tar.gz"),
        help="Destination path for the compressed dataset bundle.",
    )
    args = parser.parse_args()
    settings = get_settings()
    stats = create_dataset_bundle(settings, Path(args.output))
    mb = stats["bundle_bytes"] / (1024 * 1024)
    print(f"Packaged {stats['files_packaged']} files into {args.output} ({mb:.2f} MB)")


if __name__ == "__main__":
    main()
