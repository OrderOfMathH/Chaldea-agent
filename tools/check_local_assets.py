"""Load the installed root or Alice pixel reader and verify its pinned dependencies."""
import argparse
import json
from pathlib import Path
import sys
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile", choices=("root","alice"), default="root")
    args=parser.parse_args()
    tree=ROOT if args.profile=="root" else ROOT/"installations/alice"
    app=tree/"dev/fgo_automata"
    bridge=tree/"dev/codex_bridge"
    if not (app/"recognition/current_t1_fields03/manifest.json").is_file():
        parser.exit(1,"Missing the optional local recognition resources for "+args.profile+"\n")
    sys.path[:0]=[str(app),str(bridge)]
    from current_t1_publication01 import reader
    profile_plan=app/'plans/alice-max-t1-independent-test-20261029.json'
    plan=json.loads(profile_plan.read_bytes())
    runtime=SimpleNamespace(_check=lambda: {'handoff':{'plan':plan}})
    r=reader(runtime)
    try:
        print(json.dumps(dict(profile=args.profile,resource_manifest_sha256=r.resources_sha256,
                              pinned_dependencies=len(r.meta["dependencies"]),device_calls=0),indent=2))
    finally:
        r.close()
if __name__=="__main__":
    main()

