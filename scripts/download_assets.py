#!/usr/bin/env python3
"""Download CC0 / Public Domain Earth & space textures for Cosmic Scale HQ.

Sources:
- Solar System Scope (CC BY 4.0 / public astronomy maps)
- NASA Visible Earth / Blue Marble (public domain)

If a download fails or times out (for example in an offline environment),
this script NEVER crashes. It records the availability status in
``assets/textures/manifest.json`` and exits with status 0 so Blender can
automatically fall back to procedural shaders.
"""

from __future__ import annotations

import argparse
import json
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Dict, List, Tuple

ROOT_DIR = Path(__file__).resolve().parent.parent
DEFAULT_TEXTURES_DIR = ROOT_DIR / "assets" / "textures"

# Each texture entry has primary + fallback public-domain / open URLs.
TEXTURE_SPECS: Dict[str, Dict[str, object]] = {
    "earth_albedo": {
        "filename": "earth_albedo_2k.jpg",
        "description": "Earth day albedo color map (Blue Marble / Solar System Scope)",
        "urls": [
            "https://www.solarsystemscope.com/textures/download/2k_earth_daymap.jpg",
            "https://eoimages.gsfc.nasa.gov/images/imagerecords/73000/73909/world.topo.bathy.200412.3x5400x2700.jpg",
        ],
    },
    "earth_clouds": {
        "filename": "earth_clouds_2k.jpg",
        "description": "Earth cloud layer map",
        "urls": [
            "https://www.solarsystemscope.com/textures/download/2k_earth_clouds.jpg",
        ],
    },
    "earth_night": {
        "filename": "earth_night_2k.jpg",
        "description": "Earth night city lights map",
        "urls": [
            "https://www.solarsystemscope.com/textures/download/2k_earth_nightmap.jpg",
            "https://eoimages.gsfc.nasa.gov/images/imagerecords/144000/144898/BlackMarble_2016_01deg.jpg",
        ],
    },
    "earth_normal": {
        "filename": "earth_normal_2k.tif",
        "description": "Earth bump / normal map",
        "urls": [
            "https://www.solarsystemscope.com/textures/download/2k_earth_normal_map.tif",
        ],
    },
    "earth_specular": {
        "filename": "earth_specular_2k.tif",
        "description": "Earth ocean specular map",
        "urls": [
            "https://www.solarsystemscope.com/textures/download/2k_earth_specular_map.tif",
        ],
    },
    "moon_albedo": {
        "filename": "moon_albedo_2k.jpg",
        "description": "Moon surface albedo map",
        "urls": [
            "https://www.solarsystemscope.com/textures/download/2k_moon.jpg",
        ],
    },
    "sun_albedo": {
        "filename": "sun_albedo_2k.jpg",
        "description": "Sun photosphere granulation map",
        "urls": [
            "https://www.solarsystemscope.com/textures/download/2k_sun.jpg",
        ],
    },
}

USER_AGENT = "cosmic-scale-hq/1.0 (+https://github.com/alvianohaffiramadhan/cosmic-scale-hq)"


def is_valid_file(path: Path, min_bytes: int = 8192) -> bool:
    """Return True if path exists and looks large enough to be a real texture."""
    return path.is_file() and path.stat().st_size >= min_bytes


def download_file(urls: List[str], dest: Path, timeout: int = 20) -> Tuple[bool, str]:
    """Attempt downloading from each URL in order. Returns (success, detail)."""
    tmp_path = dest.with_suffix(dest.suffix + ".part")
    last_error = "No URLs provided"

    for url in urls:
        try:
            req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                if getattr(resp, "status", 200) >= 400:
                    last_error = f"HTTP {resp.status} for {url}"
                    continue
                data = resp.read()
                if len(data) < 8192:
                    last_error = f"Downloaded content too small ({len(data)} bytes) from {url}"
                    continue
                tmp_path.write_bytes(data)
                tmp_path.replace(dest)
                return True, f"Downloaded {len(data) / (1024 * 1024):.2f} MB from {url}"
        except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, OSError) as exc:
            last_error = f"{type(exc).__name__}: {exc} ({url})"
            if tmp_path.exists():
                try:
                    tmp_path.unlink()
                except OSError:
                    pass
        except Exception as exc:  # Defensive catch so offline envs never crash
            last_error = f"{type(exc).__name__}: {exc} ({url})"
            if tmp_path.exists():
                try:
                    tmp_path.unlink()
                except OSError:
                    pass

    return False, last_error


def download_all(
    output_dir: Path,
    timeout: int = 20,
    force: bool = False,
) -> Dict[str, object]:
    """Download all textures and write manifest.json."""
    output_dir.mkdir(parents=True, exist_ok=True)
    results: Dict[str, Dict[str, object]] = {}
    ok_count = 0
    fallback_count = 0

    print(f"[download_assets] Target directory: {output_dir}")
    for key, spec in TEXTURE_SPECS.items():
        filename = str(spec["filename"])
        urls = list(spec["urls"])  # type: ignore[arg-type]
        dest = output_dir / filename

        if not force and is_valid_file(dest):
            size_mb = dest.stat().st_size / (1024 * 1024)
            print(f"  [SKIP] {key}: {filename} already exists ({size_mb:.2f} MB)")
            results[key] = {
                "filename": filename,
                "path": str(dest),
                "available": True,
                "source": "cached",
            }
            ok_count += 1
            continue

        print(f"  [GET ] {key}: downloading {filename} ...")
        success, detail = download_file(urls, dest, timeout=timeout)
        if success:
            print(f"  [ OK ] {key}: {detail}")
            results[key] = {
                "filename": filename,
                "path": str(dest),
                "available": True,
                "source": detail,
            }
            ok_count += 1
        else:
            print(f"  [WARN] {key}: failed ({detail}). Procedural fallback will be used.")
            results[key] = {
                "filename": filename,
                "path": str(dest),
                "available": False,
                "source": "procedural_fallback",
                "error": detail,
            }
            fallback_count += 1

    manifest: Dict[str, object] = {
        "textures_dir": str(output_dir),
        "downloaded_or_cached": ok_count,
        "procedural_fallbacks": fallback_count,
        "textures": results,
    }
    manifest_path = output_dir / "manifest.json"
    try:
        manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
        print(f"[download_assets] Saved manifest: {manifest_path}")
    except OSError as exc:
        print(f"[download_assets] [WARN] Could not write manifest.json: {exc}")

    print(
        f"[download_assets] Done: {ok_count}/{len(TEXTURE_SPECS)} textures ready, "
        f"{fallback_count} procedural fallback(s)."
    )
    return manifest


def parse_args(argv: List[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Download NASA / Solar System Scope textures with safe procedural fallback."
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=DEFAULT_TEXTURES_DIR,
        help="Destination folder for textures (default: assets/textures/).",
    )
    parser.add_argument(
        "--timeout",
        type=int,
        default=20,
        help="Per-URL timeout in seconds (default: 20).",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Re-download textures even if they already exist.",
    )
    return parser.parse_args(argv)


def main(argv: List[str] | None = None) -> int:
    args = parse_args(argv if argv is not None else sys.argv[1:])
    try:
        download_all(args.output_dir, timeout=args.timeout, force=args.force)
    except Exception as exc:
        print(f"[download_assets] [WARN] Unexpected error: {exc}")
        print("[download_assets] Continuing safely with Blender procedural fallback.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
