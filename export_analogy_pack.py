"""Export the mechanism definitions and conditional edges from a sandbox bundle."""
import argparse
import json
from pathlib import Path

from structmem.store import RelateMemoryStore


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sandbox_data", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    if args.output.suffix != ".rl" or args.output.exists():
        parser.error("Choose a new output path ending in .rl.")

    source = json.loads(args.sandbox_data.read_text(encoding="utf-8-sig"))
    mechanisms = [
        {"id": key, "name": row["name"], "summary": row["one_line"]}
        for key, row in source["bridges"].items()
    ]
    edges = [
        {
            "from_id": start, "to_id": row["to"], "condition_id": f"{start}:{row['to']}:{position}",
            "trigger": row["trigger"].strip(),
        }
        for start, rows in source["transitions"].items()
        for position, row in enumerate(rows)
        if str(row.get("trigger") or "").strip()
    ]
    store = RelateMemoryStore(str(args.output))
    try:
        stats = store.init_from_seed({
            "id": "analogy-pack", "version": str(source.get("markov_version") or source["version"]),
            "mechanisms": mechanisms, "evolves_to": edges,
        })
    finally:
        store.close()
    print(f"{args.output}: {stats['mechanisms']} mechanisms, {stats['evolves_edges']} directed conditions")
    print(f"Skipped transitions without a stated trigger: {sum(map(len, source['transitions'].values())) - len(edges)}")


if __name__ == "__main__":
    main()
