"""List committed paths for an on-demand, scheduled, release, or pull-request review."""

import argparse
import json
import os
import re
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


def release_commit(repo, ref, label):
    """Resolve only a full commit ID or an exact local tag, never a branch tip."""
    if not ref:
        raise ValueError(f"release review requires --{label}")
    try:
        if re.fullmatch(r"(?:[0-9a-fA-F]{40}|[0-9a-fA-F]{64})", ref):
            if commit(repo, ref, label) == ref.lower():
                return ref.lower()
            raise ValueError("expected a commit ID")
        tag = "refs/tags/" + ref.removeprefix("refs/tags/")
        git(repo, "check-ref-format", tag)
        oid = git(repo, "show-ref", "--verify", "--hash", tag).decode("ascii").strip()
        return commit(repo, oid, label)
    except ValueError as error:
        raise ValueError(f"release review needs a local tag or full commit ID for --{label}: {ref!r}") from error


def scope(repo, mode, base_ref, head_ref):
    repo = repo.resolve(strict=True)
    top = Path(os.fsdecode(git(repo, "rev-parse", "--show-toplevel")).removesuffix("\n"))
    if top != repo:
        raise ValueError("--repo must be the checkout root")
    if mode == "pr" and base_ref is None:
        raise ValueError("--base is required for a pull-request review")

    if mode == "release":
        base = release_commit(repo, base_ref, "base")
        head = release_commit(repo, head_ref, "head")
    else:
        head = commit(repo, "HEAD" if head_ref is None else head_ref, "head")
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
    parser.add_argument("--mode", choices=("pr", "scheduled", "manual", "release"), required=True)
    parser.add_argument("--base", help="base ref, required for pr and release")
    parser.add_argument("--head", help="local target (default HEAD except release, which requires two exact tags or commit IDs)")
    args = parser.parse_args()
    try:
        print(json.dumps(scope(args.repo, args.mode, args.base, args.head)))
    except (OSError, ValueError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
