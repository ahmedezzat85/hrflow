"""What the Release workflow may release (AGENTS.md, "Branches and Releases"): a hotfix is production plus the fix and
nothing from main, and a release is refused while a hotfix is missing from main."""
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / ".github" / "scripts" / "release-plan.sh"


def _bash():
    if os.name != "nt":
        return shutil.which("bash")
    # On Windows "bash" on PATH may be WSL; use the one that comes with Git.
    git = shutil.which("git")
    found = [p / "bin" / "bash.exe" for p in Path(git).parents if (p / "bin" / "bash.exe").exists()] if git else []
    return str(found[0]) if found else None


BASH = _bash()
needs_bash = pytest.mark.skipif(BASH is None, reason="needs Git's bash")


class Repo:
    """origin/main and origin/production are plain refs here; v1.4.17 is live and main is one commit ahead."""

    def __init__(self, path):
        self.path = path
        self.git("init", "-q", "-b", "main")
        self.live = self.commit("live")
        self.git("tag", "v1.4.17")
        self.set("production", self.live)
        self.new = self.commit("unreleased work")
        self.set("main", self.new)

    def git(self, *args):
        env = dict(os.environ, GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")
        for who in ("AUTHOR", "COMMITTER"):
            env.update({f"GIT_{who}_NAME": "t", f"GIT_{who}_EMAIL": "t@example.com"})
        return subprocess.run(["git", *args], cwd=self.path, env=env, check=True, capture_output=True, text=True).stdout.strip()

    def commit(self, message):
        self.git("commit", "-q", "--allow-empty", "-m", message)
        return self.git("rev-parse", "HEAD")

    def set(self, branch, sha):
        self.git("update-ref", f"refs/remotes/origin/{branch}", sha)

    def hotfix(self):
        self.git("switch", "-q", "--detach", "origin/production")
        sha = self.commit("urgent fix")
        self.set("production", sha)
        self.git("switch", "-q", "main")
        return sha

    def plan(self, *args):
        done = subprocess.run([BASH, SCRIPT.as_posix(), *args], cwd=self.path, capture_output=True, text=True)
        return done.returncode, dict(re.findall(r"^(\w+)=(.*)$", done.stdout, flags=re.M)), done.stderr


@pytest.fixture
def repo(tmp_path):
    return Repo(tmp_path)


@needs_bash
def test_a_hotfix_leaves_out_the_work_on_main(repo):
    fix = repo.hotfix()
    code, out, _ = repo.plan("hotfix", "minor", "")
    assert code == 0
    assert out == {"branch": "production", "sha": fix, "last": "v1.4.17", "next": "v1.4.18"}
    assert repo.new not in repo.git("rev-list", out["sha"])


@needs_bash
def test_a_hotfix_needs_a_fix_on_production(repo):
    code, out, err = repo.plan("hotfix")
    assert code == 1 and not out and "Nothing to release" in err


@needs_bash
@pytest.mark.parametrize("bump, version", [("minor", "v1.5.0"), ("major", "v2.0.0")])
def test_a_release_takes_the_latest_main(repo, bump, version):
    code, out, _ = repo.plan("release", bump)
    assert code == 0 and (out["sha"], out["next"]) == (repo.new, version)


@needs_bash
def test_a_release_from_main_is_never_a_patch(repo):
    assert repo.plan("release", "patch")[0] == 1


@needs_bash
def test_a_release_can_take_an_earlier_tested_commit_of_main(repo):
    repo.set("main", repo.commit("newer work"))
    code, out, _ = repo.plan("release", "minor", repo.new[:10])
    assert code == 0 and out["sha"] == repo.new


@needs_bash
def test_a_commit_that_is_not_on_main_is_refused(repo):
    fix = repo.hotfix()
    assert repo.plan("release", "minor", fix)[0] == 1
    assert repo.plan("release", "minor", "main; echo")[0] == 1


@needs_bash
def test_a_release_is_refused_until_the_hotfix_is_merged_back(repo):
    repo.hotfix()
    code, out, err = repo.plan("release", "minor")
    assert code == 1 and not out and "urgent fix" in err

    # A squash looks merged, but git cannot see that production is in it.
    repo.set("main", repo.commit("squashed merge-back"))
    assert repo.plan("release", "minor")[0] == 1

    repo.git("merge", "-q", "--no-ff", "origin/production", "-m", "merge back")
    repo.set("main", repo.git("rev-parse", "HEAD"))
    repo.git("tag", "v1.4.18", "origin/production")
    code, out, _ = repo.plan("release", "minor")
    assert code == 0 and out["next"] == "v1.5.0"


@needs_bash
def test_releasing_the_same_commit_twice_is_refused(repo):
    repo.set("production", repo.new)
    assert repo.plan("release", "minor")[0] == 1


def test_a_refusal_stops_the_workflow():
    release = (ROOT / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")
    step = release.split("- name: Work out what to release", 1)[1].split("- name:", 1)[0]
    assert "set -o pipefail" in step.split("release-plan.sh", 1)[0]


def test_only_the_production_branch_is_deployed():
    deploy = (ROOT / ".github" / "workflows" / "deploy-prod.yml").read_text(encoding="utf-8")
    assert '--is-ancestor "$SHA" origin/production' in deploy
    assert '"$SHA" origin/main' not in deploy


def test_production_moves_together_with_the_tag_and_is_never_forced():
    release = (ROOT / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")
    push = [line.strip() for line in release.splitlines() if line.strip().startswith("git push") and "refs/" in line]
    assert push == ['git push --atomic origin "$SHA:refs/heads/production" "refs/tags/$NEXT"']
