"""List committed paths for an on-demand, scheduled, or pull-request review."""

import argparse
import json
import os
from pathlib import Path
import subprocess


def git(repo, *args):
    # The caller's repository routing must not override the selected checkout.
    env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
    env.update(GIT_ALLOW_PROTOCOL="", GIT_NO_LAZY_FETCH="1",
               GIT_NO_REPLACE_OBJECTS="1", GIT_OPTIONAL_LOCKS="0")
    result = subprocess.run(
        ["git", "--no-pager", "-C", str(repo), *args],
        capture_output=True,
        env=env,
    )
    if result.returncode:
        details = os.fsdecode(result.stderr).strip()
        raise ValueError(details or f"git {args[0]} failed")
    return result.stdout


def commit(repo, ref, label):
    try:
        return git(repo, "rev-parse", "--verify", "--end-of-options", f"{ref}^{{commit}}").decode("ascii").strip()
    except ValueError as error:
        raise ValueError(f"cannot resolve {label} reference {ref!r} to a local commit: {error}") from error


def scope(repo, mode, base_ref, head_ref):
    repo = repo.resolve(strict=True)
    top = Path(os.fsdecode(git(repo, "rev-parse", "--show-toplevel")).removesuffix("\n"))
    if top != repo:
        raise ValueError("--repo must be the checkout root")
    if mode == "pr" and base_ref is None:
        raise ValueError("--base is required for a pull-request review")

    head = commit(repo, head_ref, "head")
    base = commit(repo, base_ref, "base") if base_ref is not None else None
    if mode == "pr":
        try:
            base = git(repo, "merge-base", base, head).decode("ascii").strip()
        except ValueError as error:
            raise ValueError("base and head have no locally available merge base; provide the relevant history") from error

    if base is None:
        paths = git(repo, "ls-tree", "-r", "--name-only", "-z", head)
    else:
        # Treat a rename as a removal and addition so both paths enter review.
        paths = git(repo, "diff", "--no-ext-diff", "--no-textconv", "--no-renames",
                    "--ignore-submodules=none", "--name-only", "-z", base, head, "--")
    files = sorted({os.fsdecode(path) for path in paths.split(b"\0") if path})
    return {"mode": mode, "base": base, "head": head, "files": files,
            "state": "ready" if files else "unchanged"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, required=True)
    parser.add_argument("--mode", choices=("pr", "scheduled", "manual"), required=True)
    parser.add_argument("--base", help="local compare ref, required in pr mode")
    parser.add_argument("--head", default="HEAD", help="local commit to review (default: HEAD)")
    args = parser.parse_args()
    try:
        print(json.dumps(scope(args.repo, args.mode, args.base, args.head)))
    except (OSError, ValueError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
