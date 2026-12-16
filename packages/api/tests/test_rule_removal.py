"""The rule-removal tool: each removal made alone in a worktree, its tests run, and the file restored.

Each test builds a small git repository whose `apps/api/.venv/bin/pytest` is a shell script that
passes only while the rule's text is in place, so no uv, pytest or database is needed.
"""

import subprocess
import time
from pathlib import Path

import pytest

from ai_app_platform import rule_removal
from ai_app_platform.rule_removal import Layout, Plan, Removal

STAND_IN_PYTEST = """#!/bin/sh
# Passes while the rule is in place, the change being checked is present and the local settings are loaded.
grep -q 'RULE' rule.txt && grep -q 'CHANGED' change.txt && grep -q 'NEW' new.txt && [ "$REMOVAL_SETTING" = loaded ]
"""


def git(repository: Path, *arguments: str) -> str:
    return subprocess.run(
        ["git", "-c", "user.name=Test", "-c", "user.email=test@example.invalid", *arguments],
        cwd=repository,
        check=True,
        capture_output=True,
        text=True,
    ).stdout


@pytest.fixture
def repository(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A committed repository with an uncommitted change, an untracked file and an ignored settings file."""
    root = tmp_path / "app"
    api = root / "apps" / "api"
    (api / ".venv" / "bin").mkdir(parents=True)
    pytest_script = api / ".venv" / "bin" / "pytest"
    pytest_script.write_text(STAND_IN_PYTEST)
    pytest_script.chmod(0o755)
    (api / "rule.txt").write_text("RULE\nOTHER\nTWICE TWICE\n")
    (api / "change.txt").write_text("before\n")
    (root / ".gitignore").write_text("infra/local/.env\n")
    git(tmp_path, "init", "-q", str(root))
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", "start")
    (api / "change.txt").write_text("CHANGED\n")
    (api / "new.txt").write_text("NEW\n")
    (root / "infra" / "local").mkdir(parents=True)
    (root / "infra" / "local" / ".env").write_text("REMOVAL_SETTING=loaded\n")
    monkeypatch.chdir(root)
    return root


def removals_file(directory: Path, body: str) -> Path:
    path = directory.parent / "removals.toml"
    path.write_text(body)
    return path


CAUGHT = """
[[removal]]
name = "the rule"
file = "apps/api/rule.txt"
old = "RULE"
new = "GONE"
tests = ["tests"]
"""

SURVIVOR = """
[[removal]]
name = "a line no test reads"
file = "apps/api/rule.txt"
old = "OTHER"
new = "ELSE"
tests = ["tests"]
"""


def test_a_caught_removal_passes_and_leaves_nothing(repository: Path, capsys: pytest.CaptureFixture[str]) -> None:
    status = rule_removal.main([str(removals_file(repository, CAUGHT))])

    output = capsys.readouterr().out
    assert status == 0, output
    assert "caught: the rule" in output
    assert "Nothing left behind. 1 removals." in output
    assert not (repository.parent / "app-removals").exists()
    assert (repository / "apps/api/rule.txt").read_text().startswith("RULE")
    assert git(repository, "worktree", "list").count("\n") == 1


def test_a_survivor_fails_the_run(repository: Path, capsys: pytest.CaptureFixture[str]) -> None:
    status = rule_removal.main([str(removals_file(repository, CAUGHT + SURVIVOR))])

    output = capsys.readouterr().out
    assert status == 1
    assert "caught: the rule" in output
    assert "SURVIVED: a line no test reads" in output


def test_an_expected_survivor_is_reported_with_its_reason(repository: Path, capsys: pytest.CaptureFixture[str]) -> None:
    expected = SURVIVOR + 'expected = "kept only for the lock order"\n'

    status = rule_removal.main([str(removals_file(repository, expected))])

    assert status == 0
    assert "survived as expected (kept only for the lock order): a line no test reads" in capsys.readouterr().out


def test_tests_that_fail_unbroken_stop_the_run(repository: Path, capsys: pytest.CaptureFixture[str]) -> None:
    (repository / "apps/api/rule.txt").write_text("no rule here\n")

    status = rule_removal.main([str(removals_file(repository, SURVIVOR))])

    output = capsys.readouterr().out
    assert status == 1
    assert "STOPPED" in output
    assert "SURVIVED" not in output
    assert not (repository.parent / "app-removals").exists()


def test_text_found_more_than_once_is_an_invalid_removal(repository: Path, capsys: pytest.CaptureFixture[str]) -> None:
    twice = CAUGHT.replace('old = "RULE"', 'old = "TWICE"')

    status = rule_removal.main([str(removals_file(repository, twice))])

    assert status == 1
    assert "INVALID (the text is found 2 times, not once): the rule" in capsys.readouterr().out


def test_an_existing_worktree_is_left_alone(repository: Path) -> None:
    (repository.parent / "app-removals").mkdir()

    with pytest.raises(SystemExit, match="already exists"):
        rule_removal.main([str(removals_file(repository, CAUGHT))])

    assert (repository.parent / "app-removals").is_dir()


def test_a_removal_outside_both_suites_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "removals.toml"
    path.write_text(CAUGHT.replace("apps/api/rule.txt", "docs/rule.txt"))

    with pytest.raises(ValueError, match="neither apps/api nor apps/web"):
        rule_removal.read_plan(path, Layout())


def test_a_file_with_no_removals_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "removals.toml"
    path.write_text('copy = ["apps/api/vendor"]\n')

    with pytest.raises(SystemExit, match="lists no"):
        rule_removal.read_plan(path, Layout())


def test_the_plan_reads_the_copies_and_the_folders_given(tmp_path: Path) -> None:
    path = tmp_path / "removals.toml"
    path.write_text('copy = ["packages/api/vendor"]\n' + CAUGHT.replace("apps/api", "packages/api"))

    plan = rule_removal.read_plan(path, Layout(api="packages/api", web="packages/web"))

    assert plan == Plan(
        removals=(Removal("the rule", "packages/api/rule.txt", "RULE", "GONE", ("tests",), None),),
        copy=("packages/api/vendor",),
    )


def test_a_timeout_ends_the_whole_process_group(tmp_path: Path) -> None:
    pid_file = tmp_path / "child.pid"
    command = ["bash", "-c", f'sleep 30 & echo $! > "{pid_file}"; wait']

    started = time.monotonic()
    assert rule_removal.tests_pass(command, tmp_path, timeout=0.5) is None
    assert time.monotonic() - started < 10

    assert not running(int(pid_file.read_text()))


def running(pid: int) -> bool:
    """Whether the process still runs. A killed orphan can stay a zombie until its new parent reaps it."""
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        try:
            state = Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[0]
        except FileNotFoundError:
            return False
        if state in {"Z", "X"}:
            return False
        time.sleep(0.05)
    return True


def test_an_undefined_name_is_an_invalid_removal_and_the_file_is_restored(
    repository: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(rule_removal, "undefined_names", lambda *_: True)

    status = rule_removal.main([str(removals_file(repository, CAUGHT)), "--keep"])

    assert status == 1
    assert "INVALID (the broken file names something undefined): the rule" in capsys.readouterr().out
    worktree = repository.parent / "app-removals"
    assert (worktree / "apps/api/rule.txt").read_text().startswith("RULE")
    git(repository, "worktree", "remove", "--force", str(worktree))


@pytest.mark.parametrize(("source", "undefined"), [("value = 1\nprint(value)\n", False), ("print(value)\n", True)])
def test_ruff_finds_an_undefined_name_in_a_python_file(tmp_path: Path, source: str, undefined: bool) -> None:
    api = tmp_path / "apps" / "api"
    api.mkdir(parents=True)
    (api / "pyproject.toml").write_text('[project]\nname = "probe"\nversion = "0.0.0"\nrequires-python = ">=3.13"\n')
    (api / "broken.py").write_text(source)
    removal = Removal("a name", "apps/api/broken.py", "x", "y", ("tests",), None)

    assert rule_removal.undefined_names(removal, tmp_path, Layout()) is undefined


def test_a_removal_left_behind_fails_the_run(
    repository: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def remove_without_restoring(removal: Removal, worktree: Path, *_: object) -> str:
        (worktree / removal.file).write_text("GONE\n")
        return f"caught: {removal.name}"

    monkeypatch.setattr(rule_removal, "remove_one", remove_without_restoring)

    status = rule_removal.main([str(removals_file(repository, CAUGHT))])

    output = capsys.readouterr().out
    assert status == 1
    assert "LEFT BEHIND" in output
    assert "Nothing left behind" not in output
