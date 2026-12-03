"""Publish the golden sets and the v3 videos to a public Hugging Face dataset repo.

Usage (log in first with `hf auth login`; never paste the token anywhere else):

    uv run python scripts/publish_hf.py --repo <hf-user>/clipstream-moderation-golden

Every video is checked against data/golden/v3/video_meta/manifest.jsonl before upload, so
the published files are exactly the ones the committed results were computed from.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from evalsuite.video.build import read_manifest  # noqa: E402
from evalsuite.video.ffmpeg import sha256_file  # noqa: E402

CARD = ROOT / "docs" / "hf_dataset_card.md"


def verify(media_root: Path) -> list[Path]:
    manifest = read_manifest(ROOT / "data/golden/v3/video_meta/manifest.jsonl")
    files = []
    for entry in manifest.values():
        path = media_root / entry.video
        if not path.exists():
            sys.exit(f"missing {path}: run `evalsuite build-videos --dataset v3` first")
        if sha256_file(path) != entry.sha256:
            sys.exit(f"{path} does not match the manifest: rebuild or re-download it")
        files.append(path)
    return files


def combined_cases(version_dir: Path) -> str:
    """Every slice of one golden set as a single JSONL text (pending cases excluded).

    The datasets library infers column types per file, so a field that is null in one
    slice and a string in another fails to load. One file per config avoids that.
    """
    lines = []
    for f in sorted(version_dir.glob("*.jsonl")):
        lines += [ln for ln in f.read_text(encoding="utf-8").splitlines() if ln.strip()]
    return "\n".join(lines) + "\n"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", required=True, help="<hf-user>/<dataset-name>")
    ap.add_argument("--media-root", type=Path, default=ROOT / "media")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    videos = verify(args.media_root)
    print(f"verified {len(videos)} videos against the manifest")
    if args.dry_run:
        return

    from huggingface_hub import HfApi

    api = HfApi()
    api.create_repo(args.repo, repo_type="dataset", private=False, exist_ok=True)
    api.upload_file(path_or_fileobj=str(CARD), path_in_repo="README.md",
                    repo_id=args.repo, repo_type="dataset")
    for version in ("v1", "v2", "v3"):
        api.upload_folder(folder_path=str(ROOT / "data/golden" / version),
                          path_in_repo=f"data/{version}", repo_id=args.repo,
                          repo_type="dataset", ignore_patterns=["pending/**"],
                          commit_message=f"golden set {version}")
    for version in ("v1", "v2", "v3"):
        api.upload_file(path_or_fileobj=combined_cases(ROOT / "data/golden" / version).encode(),
                        path_in_repo=f"cases/{version}.jsonl", repo_id=args.repo,
                        repo_type="dataset", commit_message=f"combined cases {version}")
    api.upload_folder(folder_path=str(ROOT / "policies"), path_in_repo="policies",
                      repo_id=args.repo, repo_type="dataset", commit_message="policies")
    api.upload_folder(folder_path=str(args.media_root / "v3"), path_in_repo="videos/v3",
                      repo_id=args.repo, repo_type="dataset", allow_patterns=["*.mp4"],
                      commit_message="v3 videos")
    print(f"published https://huggingface.co/datasets/{args.repo}")


if __name__ == "__main__":
    main()
