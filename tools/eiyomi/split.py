"""Split kanalizer-dataset into train / dev / held-out by a salted hash of the word.

The input is dataset.jsonl, or dataset_relabeled.jsonl (the same words with rewritten
readings; see train_joint.py).

The split depends only on the word and the salt, not on the order of the lines,
so it stays the same when the file is re-downloaded or reordered.
Held-out is for the final measurement only: rule tuning must not read it, and a
table or model used to measure on dev / held-out must be built from train.jsonl
(the bundled ones are built from the whole dataset, see extract.py).

Usage: python tools/eiyomi/split.py DATASET.jsonl OUT_DIR
Writes OUT_DIR/train.jsonl, dev.jsonl and heldout.jsonl and prints the counts
(never the rows).
"""
import argparse
import hashlib
import json
from pathlib import Path

SALT = "eikana-split-v1"  # the former name of the package; changing it would change the split
TRAIN_PERCENT = 80
DEV_PERCENT = 10  # the remaining 10 % is held-out


def bucket(word: str) -> str:
    """Return "train", "dev" or "heldout" for a word."""
    digest = hashlib.sha256((SALT + "\0" + word).encode("utf-8")).digest()
    n = int.from_bytes(digest[:8], "big") % 100
    if n < TRAIN_PERCENT:
        return "train"
    if n < TRAIN_PERCENT + DEV_PERCENT:
        return "dev"
    return "heldout"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("dataset", type=Path)
    parser.add_argument("out_dir", type=Path)
    args = parser.parse_args()
    args.out_dir.mkdir(parents=True, exist_ok=True)
    names = ("train", "dev", "heldout")
    outputs = {name: open(args.out_dir / f"{name}.jsonl", "w", encoding="utf-8", newline="\n")
               for name in names}
    counts = dict.fromkeys(names, 0)
    try:
        with open(args.dataset, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                row = json.loads(line)
                name = bucket(row["word"])
                outputs[name].write(json.dumps(row, ensure_ascii=False) + "\n")
                counts[name] += 1
    finally:
        for out in outputs.values():
            out.close()
    print(" ".join(f"{name}={counts[name]}" for name in names))


if __name__ == "__main__":
    main()
