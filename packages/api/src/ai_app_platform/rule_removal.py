"""Break each rule of a change in turn and see its tests fail.

The procedure is "Checking that tests catch a removed rule" in the template's specs/11-local-development.md.

Usage, from the repository root, with the local PostgreSQL running:

    uv run --project apps/api python -m ai_app_platform.rule_removal REMOVALS.toml [--keep]

REMOVALS.toml lists the removals, each a `[[removal]]` table, and may name further ignored files
the setup needs:

    copy = ["apps/api/vendor"]  # optional: ignored files or folders beyond infra/local/.env

    [[removal]]
    name = "a code is fixed once another record uses the entry"
    file = "apps/api/services/reference_list_service.py"
    old = '''text that appears exactly once in the file'''
    new = '''what it becomes'''
    tests = ["tests/integration/test_reference_list_service.py", "-k", "code_cannot_change"]
    # Only for a lock kept for the lock order alone, which no test can catch (99-generation-rules.md, Concurrency):
    expected = "kept only for the lock order: every pairing before any point"

A file under the API folder (`--api-dir`, `apps/api` by default) runs its `tests` as pytest
arguments there; one under the web folder (`--web-dir`, `apps/web`) as Vitest arguments there.
`infra/local/.env` is copied and loaded when the repository has one; otherwise the tests take
their settings from the environment the tool runs in.

The tool works in a worktree beside the repository, `<repository>-removals`, never in the working
copy. It brings the change across with the files git does not track, runs each set of tests once
unbroken, then makes each removal alone, runs its tests in their own process group with a time
limit, and restores the file. It reports each removal, checks that nothing is left behind, and
removes the worktree unless `--keep` is given. The exit status is 0 only when every removal was
caught, or survived as expected.

It uses only the standard library, so it runs in any environment that has the package installed.
"""

import argparse
import os
import shutil
import signal
import subprocess
import sys
import tomllib
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

TIMEOUT_SECONDS = 180
ENV_FILE = "infra/local/.env"


@dataclass(frozen=True)
class Layout:
    """Where the API and the web interface are, relative to the repository root."""

    api: str = "apps/api"
    web: str = "apps/web"


@dataclass(frozen=True)
class Removal:
    """One rule broken: the text replaced in a file, and the tests that should then fail."""

    name: str
    file: str
    old: str
    new: str
    tests: tuple[str, ...]
    expected: str | None


@dataclass(frozen=True)
class Plan:
    """What a removals file asks for: the removals and the further ignored files to copy."""

    removals: tuple[Removal, ...]
    copy: tuple[str, ...]


def suite(removal: Removal, layout: Layout) -> str:
    """Which suite runs the removal's tests: `api` or `web`, from the folder its file is in."""
    if removal.file.startswith(f"{layout.api}/"):
        return "api"
    if removal.file.startswith(f"{layout.web}/"):
        return "web"
    raise ValueError(f"{removal.name}: {removal.file} is in neither {layout.api} nor {layout.web}")


def child_environment() -> dict[str, str]:
    """The tool's environment without the virtual environment it runs in, so the worktree's own is used."""
    return {name: value for name, value in os.environ.items() if name != "VIRTUAL_ENV"}


def run(command: Sequence[str], cwd: Path, *, check: bool = True) -> subprocess.CompletedProcess[str]:
    """Run one of the tool's own commands, capturing its output."""
    return subprocess.run(  # noqa: S603 - the tool's own commands
        list(command), cwd=cwd, check=check, capture_output=True, text=True, env=child_environment()
    )


def read_plan(path: Path, layout: Layout) -> Plan:
    """The removals the file lists, each checked to belong to a suite, and any further files to copy."""
    with path.open("rb") as file:
        document = tomllib.load(file)
    removals = tuple(
        Removal(
            name=str(table["name"]),
            file=str(table["file"]),
            old=str(table["old"]),
            new=str(table["new"]),
            tests=tuple(str(argument) for argument in table["tests"]),
            expected=str(table["expected"]) if "expected" in table else None,
        )
        for table in document.get("removal", [])
    )
    if not removals:
        raise SystemExit(f"{path} lists no [[removal]]")
    for removal in removals:
        suite(removal, layout)
    return Plan(removals=removals, copy=tuple(str(name) for name in document.get("copy", [])))


def copy_across(source: Path, target: Path) -> None:
    """Copy a file or a folder into the worktree, making its parent folders."""
    target.parent.mkdir(parents=True, exist_ok=True)
    if source.is_dir():
        shutil.copytree(source, target, symlinks=True)
    else:
        shutil.copy2(source, target)


def make_worktree(repository: Path, worktree: Path, plan: Plan, layout: Layout) -> None:
    """Fill the worktree: the last commit with the change being checked, staged, and the files it needs."""
    run(["git", "worktree", "add", "--detach", str(worktree)], repository)
    change = subprocess.run(  # noqa: S603, S607 - git, with bytes so a binary change survives
        ["git", "diff", "HEAD", "--binary"], cwd=repository, check=True, capture_output=True
    ).stdout
    if change:
        subprocess.run(["git", "apply", "--binary"], cwd=worktree, input=change, check=True)  # noqa: S603, S607
    untracked = run(["git", "ls-files", "--others", "--exclude-standard", "-z"], repository).stdout.split("\0")
    for name in filter(None, untracked):
        copy_across(repository / name, worktree / name)
    for name in (ENV_FILE, *plan.copy):
        if (repository / name).exists() and not (worktree / name).exists():
            copy_across(repository / name, worktree / name)
    # Staged, so a removal left behind shows as an unstaged change.
    run(["git", "add", "-A"], worktree)
    # The web interface's installed packages are linked rather than copied, after staging, so they are not part of it.
    modules = f"{layout.web}/node_modules"
    if (repository / modules).is_dir():
        (worktree / modules).symlink_to(repository / modules)
    if (worktree / layout.api / "pyproject.toml").exists():
        run(["uv", "sync", "--directory", layout.api], worktree)


def test_command(removal: Removal, worktree: Path, layout: Layout) -> tuple[list[str], Path]:
    """The command that runs the removal's tests, with the local settings loaded when there are any, and its folder."""
    if suite(removal, layout) == "api":
        tests = [str(worktree / layout.api / ".venv/bin/pytest"), "-q", "-x", "-p", "no:cacheprovider", *removal.tests]
        cwd = worktree / layout.api
    else:
        tests = ["npx", "vitest", "run", *removal.tests]
        cwd = worktree / layout.web
    env_file = worktree / ENV_FILE
    if not env_file.exists():
        return tests, cwd
    return ["bash", "-c", 'set -a; . "$0"; set +a; exec "$@"', str(env_file), *tests], cwd


def tests_pass(command: Sequence[str], cwd: Path, timeout: float = TIMEOUT_SECONDS) -> bool | None:
    """Whether the tests pass, or None when they ran past the limit. The whole process group is ended."""
    process = subprocess.Popen(  # noqa: S603 - the tool's own command
        list(command),
        cwd=cwd,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
        env=child_environment(),
    )
    try:
        return process.wait(timeout=timeout) == 0
    except subprocess.TimeoutExpired:
        return None
    finally:
        # Ending the group, not only the process, so no test run is left holding the test database.
        if process.poll() is None:
            os.killpg(process.pid, signal.SIGKILL)
            process.wait()


def undefined_names(removal: Removal, worktree: Path, layout: Layout) -> bool:
    """Whether the broken Python file names something undefined, which would fail the tests for the wrong reason."""
    if not removal.file.endswith(".py") or suite(removal, layout) != "api":
        return False
    relative = str(Path(removal.file).relative_to(layout.api))
    checked = run(
        ["uv", "run", "--directory", layout.api, "ruff", "check", "--quiet", "--select", "F821,F822,F823", relative],
        worktree,
        check=False,
    )
    return checked.returncode != 0


def remove_one(removal: Removal, worktree: Path, layout: Layout, timeout: float = TIMEOUT_SECONDS) -> str:
    """Break the rule, run its tests, restore the file, and say what happened."""
    path = worktree / removal.file
    original = path.read_text()
    found = original.count(removal.old)
    if found != 1:
        return f"INVALID (the text is found {found} times, not once): {removal.name}"
    path.write_text(original.replace(removal.old, removal.new))
    try:
        if undefined_names(removal, worktree, layout):
            return f"INVALID (the broken file names something undefined): {removal.name}"
        passed = tests_pass(*test_command(removal, worktree, layout), timeout=timeout)
    finally:
        path.write_text(original)
    if passed is None:
        return f"TIMEOUT, counted as a survivor: {removal.name}"
    if not passed:
        return f"caught: {removal.name}"
    if removal.expected:
        return f"survived as expected ({removal.expected}): {removal.name}"
    return f"SURVIVED: {removal.name}"


def check_removals(plan: Plan, worktree: Path, layout: Layout, timeout: float = TIMEOUT_SECONDS) -> bool:
    """Run every removal in a filled worktree, printing each outcome; True only when all were caught or expected."""
    # Each set of tests passes unbroken first, so a test that already fails never counts as catching a removal.
    first_of_each: dict[tuple[str, tuple[str, ...]], Removal] = {}
    for removal in plan.removals:
        first_of_each.setdefault((suite(removal, layout), removal.tests), removal)
    for removal in first_of_each.values():
        if not tests_pass(*test_command(removal, worktree, layout), timeout=timeout):
            print(f"STOPPED: the tests {' '.join(removal.tests)} do not pass before any removal", flush=True)
            return False
    succeeded = True
    for removal in plan.removals:
        outcome = remove_one(removal, worktree, layout, timeout)
        print(outcome, flush=True)
        succeeded = succeeded and outcome.startswith(("caught", "survived as expected"))
    left = run(["git", "diff", "--stat"], worktree).stdout
    if left:
        print(f"LEFT BEHIND:\n{left}", flush=True)
        return False
    print(f"Nothing left behind. {len(plan.removals)} removals.", flush=True)
    return succeeded


def main(arguments: Sequence[str] | None = None) -> int:
    """Make each removal in a worktree and report it; 0 only when every removal was caught or expected."""
    parser = argparse.ArgumentParser(
        prog="python -m ai_app_platform.rule_removal",
        description="Break each rule of a change in turn and see its tests fail.",
    )
    parser.add_argument("removals", type=Path, help="the TOML file listing the removals")
    parser.add_argument("--keep", action="store_true", help="keep the worktree afterwards")
    parser.add_argument("--api-dir", default=Layout.api, help="the API's folder (default: %(default)s)")
    parser.add_argument("--web-dir", default=Layout.web, help="the web interface's folder (default: %(default)s)")
    options = parser.parse_args(arguments)
    layout = Layout(api=options.api_dir.rstrip("/"), web=options.web_dir.rstrip("/"))
    plan = read_plan(options.removals, layout)
    repository = Path(run(["git", "rev-parse", "--show-toplevel"], Path.cwd()).stdout.strip())
    worktree = repository.parent / f"{repository.name}-removals"
    if worktree.exists():
        raise SystemExit(f"{worktree} already exists: remove it with `git worktree remove --force {worktree}`")
    try:
        make_worktree(repository, worktree, plan, layout)
        return 0 if check_removals(plan, worktree, layout) else 1
    finally:
        if not options.keep:
            run(["git", "worktree", "remove", "--force", str(worktree)], repository, check=False)


if __name__ == "__main__":
    sys.exit(main())
