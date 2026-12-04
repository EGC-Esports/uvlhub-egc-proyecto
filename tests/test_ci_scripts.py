"""Unit tests for the convention checks in scripts/ci.

The workflows (and the local git hooks) rely on these scripts to accept or reject
commits and branch names, so a wrong regex would let bad commits through or block
valid ones. scripts/ is not a package, so the modules are loaded from their path.
"""

import importlib.util
import subprocess
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

SCRIPTS_DIR = Path(__file__).resolve().parent.parent / "scripts" / "ci"


def _load(name):
    spec = importlib.util.spec_from_file_location(name, SCRIPTS_DIR / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


commit_msg = _load("check_commit_msg")
branch_name = _load("check_branch_name")
release_notes = _load("release_notes")


@pytest.mark.parametrize(
    "subject",
    [
        "feat(fakenodo): simular publicación de depósito (#12)",
        "fix(dataset): validar columnas obligatorias del CSV (#15)",
        "docs(diario): añadir acta de la reunión del 23 de noviembre (#30)",
        "ci: ejecutar los tests en todas las ramas (#7)",
        "refactor(auth)!: cambiar el modelo de sesión (#40)",
        "Merge branch 'feat/12-fakenodo' into trunk",
        'Revert "feat(fakenodo): simular publicación de depósito (#12)"',
    ],
)
def test_valid_commit_subjects_are_accepted(subject):
    assert commit_msg.is_valid_subject(subject)


@pytest.mark.parametrize(
    "subject",
    [
        "feat(fakenodo): simular publicación de depósito",  # no issue
        "feat(fakenodo): simular publicación de depósito #12",  # issue without brackets
        "feat(fakenodo): simular publicación (#12) de depósito",  # issue not at the end
        "feature(fakenodo): simular publicación de depósito (#12)",  # unknown type
        "Feat(fakenodo): simular publicación de depósito (#12)",  # uppercase type
        "feat(Fakenodo): simular publicación de depósito (#12)",  # uppercase scope
        "feat(fakenodo):simular publicación de depósito (#12)",  # no space after colon
        "feat(fakenodo): (#12)",  # no description
        "arreglos varios",
        "",
    ],
)
def test_invalid_commit_subjects_are_rejected(subject):
    assert not commit_msg.is_valid_subject(subject)


def test_subject_skips_git_comment_lines():
    message = "# Please enter the commit message\n\nfeat(dataset): subir CSV (#3)\n\ncuerpo\n# comentario\n"
    assert commit_msg.subject_from_message(message) == "feat(dataset): subir CSV (#3)"


def test_hook_mode_exit_code(tmp_path, monkeypatch):
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q")
    monkeypatch.chdir(repo)
    good = repo / ".git" / "COMMIT_EDITMSG"
    good.write_text("fix(auth): corregir login (#9)\n", encoding="utf-8")
    bad = repo / ".git" / "MERGE_MSG"
    bad.write_text("corregir login\n", encoding="utf-8")

    assert commit_msg.main([str(good)]) == 0
    assert commit_msg.main([".git/MERGE_MSG"]) == 1  # relative path, as the hook passes it


def test_hook_mode_only_reads_files_inside_the_git_directory(tmp_path, monkeypatch):
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q")
    monkeypatch.chdir(repo)
    outside = tmp_path / "secret.txt"
    outside.write_text("feat(x): y (#1)\n", encoding="utf-8")

    assert commit_msg.main([str(outside)]) == 2
    assert commit_msg.main([".git/../../secret.txt"]) == 2  # path traversal out of .git


@pytest.mark.parametrize("revision", ["--output=pwned.txt", "-p", "HEAD --all", "", "..HEAD", "HEAD;rm -rf /"])
def test_git_mode_rejects_anything_that_is_not_a_revision(tmp_path, monkeypatch, revision):
    _git(tmp_path, "init", "-q")
    _git(tmp_path, "commit", "-q", "--allow-empty", "-m", "feat(x): y (#1)")
    monkeypatch.chdir(tmp_path)

    assert commit_msg.main(["--git", revision]) == 2
    assert not (tmp_path / "pwned.txt").exists()


@pytest.mark.parametrize(
    "revision", ["HEAD", "HEAD~1..HEAD", "abc123...HEAD", "^refs/remotes/origin/trunk", "origin/feat/12-x", "v0.2.0^"]
)
def test_valid_revisions_are_accepted(revision):
    assert commit_msg.safe_revisions([revision]) == [revision]
    assert release_notes.REVISION_PATTERN.fullmatch(revision.lstrip("^"))


def _git(repo, *args):
    subprocess.run(
        ["git", "-c", "user.name=ci", "-c", "user.email=ci@example.com", *args],
        cwd=repo,
        check=True,
        capture_output=True,
    )


def test_git_mode_checks_only_the_given_range(tmp_path, monkeypatch):
    _git(tmp_path, "init", "-q")
    _git(tmp_path, "commit", "-q", "--allow-empty", "-m", "commit heredado sin formato")
    _git(tmp_path, "commit", "-q", "--allow-empty", "-m", "feat(dataset): subir CSV (#3)")
    monkeypatch.chdir(tmp_path)

    # The leading "--" used to swallow the range and check the whole history.
    assert commit_msg.main(["--git", "--", "HEAD~1..HEAD"]) == 0
    assert commit_msg.main(["--git", "HEAD~1..HEAD"]) == 0
    assert commit_msg.main(["--git", "HEAD"]) == 1
    assert commit_msg.main(["--git", "HEAD..HEAD"]) == 0  # nothing new
    assert commit_msg.main(["--git"]) == 2  # a range is mandatory


@pytest.mark.parametrize(
    "name",
    ["main", "trunk", "feat/12-fakenodo", "fix/15-validacion", "ci/3-workflows-en-todas-las-ramas", "docs/30-acta"],
)
def test_valid_branch_names_are_accepted(name):
    assert branch_name.is_valid_branch(name)


@pytest.mark.parametrize(
    "name",
    [
        "test-workflows",
        "feat/fakenodo",  # no issue number
        "feat/12_fakenodo",  # underscore
        "feat/12-Fakenodo",  # uppercase
        "feature/12-fakenodo",  # unknown type
        "build/12-docker",  # build is a commit type, not a branch type
        "develop",
    ],
)
def test_invalid_branch_names_are_rejected(name):
    assert not branch_name.is_valid_branch(name)


@pytest.mark.parametrize(
    "remote_branch",
    ["refs/heads/feat/12-fakenodo", "refs/heads/trunk", "refs/tags/v0.1.0", ""],
)
def test_pre_push_accepts_task_branches_trunk_and_tags(remote_branch):
    assert branch_name.check_pre_push({"PRE_COMMIT_REMOTE_BRANCH": remote_branch}) == 0


def test_pre_push_rejects_badly_named_branches():
    assert branch_name.check_pre_push({"PRE_COMMIT_REMOTE_BRANCH": "refs/heads/test-workflows"}) == 1


def test_pre_push_blocks_main_unless_explicitly_allowed():
    env = {"PRE_COMMIT_REMOTE_BRANCH": "refs/heads/main"}
    assert branch_name.check_pre_push(env) == 1
    assert branch_name.check_pre_push({**env, "ALLOW_PUSH_TO_MAIN": "1"}) == 0


def _pins(path):
    """{package: version} from a requirements file, plain or a hashed lock (``pkg==1.0 \\`` + ``--hash`` lines)."""
    pins = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith(("#", "--")):
            continue
        package, _, version = line.split()[0].partition("==")
        pins[package.lower()] = version
    return pins


def test_pre_commit_hooks_pin_the_same_lint_versions_as_the_ci():
    """The hook and lint.yml must agree, or code that passes locally fails in CI (and vice versa)."""
    import yaml

    root = SCRIPTS_DIR.parent.parent
    pinned = _pins(root / "requirements-lint.in")
    locked = _pins(root / "requirements-lint.txt")
    # The lock that lint.yml installs must be regenerated whenever the .in changes.
    assert {package: locked.get(package) for package in pinned} == pinned

    config = yaml.safe_load((root / ".pre-commit-config.yaml").read_text(encoding="utf-8"))
    revs = {}
    plugins = {}
    for repo in config["repos"]:
        for hook in repo.get("hooks", []):
            if hook["id"] in ("flake8", "black", "isort"):
                revs[hook["id"]] = repo["rev"]
                for dependency in hook.get("additional_dependencies", []):
                    package, _, version = dependency.partition("==")
                    plugins[package.lower()] = version

    assert revs == {tool: pinned[tool] for tool in ("flake8", "black", "isort")}
    assert plugins == {"flake8-pyproject": pinned["flake8-pyproject"]}


def test_release_notes_group_commits_by_type():
    commits = [
        ("a1", "feat(fakenodo): simular depósito (#12)"),
        ("b2", "fix(dataset): validar CSV (#15)"),
        ("c3", "refactor(auth)!: nuevo modelo de sesión (#40)"),
        ("d4", "actualizar cosas"),
    ]
    notes = release_notes.render("v0.2.0", "v0.1.0", commits)

    assert "Cambios desde v0.1.0." in notes
    assert "### Nuevas funcionalidades\n\n- **fakenodo:** simular depósito (#12) (a1)" in notes
    assert "### Correcciones\n\n- **dataset:** validar CSV (#15) (b2)" in notes
    assert "### Cambios incompatibles\n\n- **auth:** nuevo modelo de sesión (#40) (c3)" in notes
    assert "### Otros cambios\n\n- actualizar cosas (d4)" in notes
    assert "### Documentación" not in notes


def test_release_notes_from_git_tags(tmp_path, monkeypatch, capsys):
    _git(tmp_path, "init", "-q")
    _git(tmp_path, "commit", "-q", "--allow-empty", "-m", "feat(auth): login (#1)")
    _git(tmp_path, "tag", "-a", "v0.1.0", "-m", "v0.1.0")
    _git(tmp_path, "commit", "-q", "--allow-empty", "-m", "fix(auth): logout (#2)")
    _git(tmp_path, "tag", "-a", "v0.2.0", "-m", "v0.2.0")
    monkeypatch.chdir(tmp_path)

    assert release_notes.main(["v0.2.0"]) == 0
    notes = capsys.readouterr().out
    assert "Cambios desde v0.1.0." in notes
    assert "**auth:** logout (#2)" in notes
    assert "login" not in notes

    # No earlier tag, and this repository does not contain the UVLHub fork point.
    assert release_notes.main(["v0.1.0"]) == 0
    notes = capsys.readouterr().out
    assert "Primera release del proyecto." in notes
    assert "**auth:** login (#1)" in notes


def test_release_notes_reject_option_like_tags(tmp_path, monkeypatch, capsys):
    _git(tmp_path, "init", "-q")
    _git(tmp_path, "commit", "-q", "--allow-empty", "-m", "feat(x): y (#1)")
    monkeypatch.chdir(tmp_path)

    with pytest.raises(ValueError):
        release_notes.git(["log"], ["--output=pwned.txt"])
    assert release_notes.main(["v0.1.0;rm"]) == 2
    assert release_notes.main(["HEAD", "--since=--output=pwned.txt"]) == 2
    assert not (tmp_path / "pwned.txt").exists()


def test_release_notes_for_the_first_release():
    notes = release_notes.render("v0.1.0", release_notes.FORK_POINT, [])
    assert "Primera release del proyecto: cambios desde el fork de UVLHub." in notes
    assert release_notes.FORK_POINT not in notes


def test_subject_from_message_returns_empty_when_only_comments_or_blank():
    assert commit_msg.subject_from_message("") == ""
    assert commit_msg.subject_from_message("\n# comment line\n   # another comment\n") == ""


def test_branch_name_current_branch_and_cli_entry_modes(tmp_path, monkeypatch, capsys):
    _git(tmp_path, "init", "-q")
    _git(tmp_path, "commit", "-q", "--allow-empty", "-m", "feat(x): init (#1)")
    _git(tmp_path, "checkout", "-q", "-b", "feat/36-test-branch")
    monkeypatch.chdir(tmp_path)

    assert branch_name.current_branch() == "feat/36-test-branch"
    assert branch_name.main([]) == 0
    assert "Nombre de rama válido: feat/36-test-branch" in capsys.readouterr().out

    _git(tmp_path, "checkout", "-q", "-b", "invalid_branch")
    assert branch_name.main([]) == 1
    assert "no sigue la convención" in capsys.readouterr().out

    assert branch_name.main(["fix/36-explicit"]) == 0
    assert branch_name.main(["bad-explicit"]) == 1

    monkeypatch.setenv("PRE_COMMIT_REMOTE_BRANCH", "refs/heads/fix/36-prepush")
    assert branch_name.main(["--pre-push"]) == 0

    monkeypatch.setenv("PRE_COMMIT_REMOTE_BRANCH", "refs/heads/main")
    monkeypatch.delenv("ALLOW_PUSH_TO_MAIN", raising=False)
    assert branch_name.main(["--pre-push"]) == 1


def test_release_notes_commits_between_raises_when_git_log_fails(tmp_path, monkeypatch):
    _git(tmp_path, "init", "-q")
    _git(tmp_path, "commit", "-q", "--allow-empty", "-m", "feat(x): init (#1)")
    monkeypatch.chdir(tmp_path)

    with pytest.raises(RuntimeError, match="git log falló"):
        release_notes.commits_between(None, "nonexistent-tag")
