"""Verify the extracted release file manifest without installing anything."""
from hashlib import sha256
from pathlib import Path
import json


def main():
    root=Path(__file__).resolve().parent
    manifest=json.loads((root/"SHA256SUMS.json").read_text(encoding="utf-8"))
    for item in manifest["files"]:
        target=(root/item["path"]).resolve(strict=True)
        if not target.is_relative_to(root) or not target.is_file():
            raise SystemExit("Out-of-bounds release path: "+item["path"])
        with target.open("rb") as stream:
            digest=sha256()
            while chunk:=stream.read(1024*1024):
                digest.update(chunk)
        if target.stat().st_size!=item["bytes"] or digest.hexdigest()!=item["sha256"]:
            raise SystemExit("Checksum mismatch: "+item["path"])
    print("Verified",len(manifest["files"]),"release files.")


if __name__=="__main__":
    main()
