"""Download and validate the requested CelesTrak catalog; never overwrite on error."""
import argparse
import hashlib
import sys
from datetime import datetime, timezone
from pathlib import Path
from urllib.request import Request, urlopen

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from skyfield.api import load
from starrynet.tle_driver import CELESTRAK, parse_tle


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=Path('data/starlink-celestrak.tle'))
    args = parser.parse_args()
    try:
        with urlopen(Request(CELESTRAK, headers={'User-Agent': 'StarryNet-local/1.0'}),
                     timeout=18) as response:
            raw = response.read(10_000_001)
        if len(raw) > 10_000_000:
            raise ValueError('catalog exceeds 10 MB')
        catalog = parse_tle(raw, load.timescale(builtin=True))
    except (OSError, ValueError) as error:
        parser.exit(1, f'CelesTrak fetch or validation failed: {error}\n')
    args.output.parent.mkdir(parents=True, exist_ok=True)
    temporary = args.output.with_suffix(args.output.suffix + '.tmp')
    temporary.write_bytes(raw)
    temporary.replace(args.output)
    fetched = datetime.now(timezone.utc).isoformat(timespec='seconds')
    args.output.with_suffix('.source.txt').write_text(f'{CELESTRAK}\n{fetched}\n', encoding='utf-8')
    print(f'CelesTrak: {len(catalog)} satellites; SHA256 {hashlib.sha256(raw).hexdigest()}')
    print(args.output.resolve())


if __name__ == '__main__':
    main()
