import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "hooks" / "scripts"))

from guard import DEFAULTS, check_bash, check_file  # noqa: E402

GUARD = ROOT / "hooks" / "scripts" / "guard.py"


def on(branch):
    return lambda cwd: branch


CFG = dict(DEFAULTS)


def bash(cmd, branch="feature/R1-0018-x"):
    return check_bash(cmd, "/repo", CFG, on(branch))


# ---------- commit ----------

@pytest.mark.parametrize("branch", ["main", "develop"])
def test_commit_on_protected_branch_is_blocked(branch):
    assert bash('git commit -m "feat(R1-0018): x"', branch)


def test_commit_on_feature_branch_with_valid_message_is_allowed():
    assert bash('git commit -m "test(R1-0018): 正しいパスワードで true [red]"') is None


@pytest.mark.parametrize("msg", ["fix bug", "feat: no id", "feat(R1-18): short id", "wip(R1-0018): x"])
def test_commit_with_invalid_message_is_blocked(msg):
    assert bash(f'git commit -m "{msg}"')


def test_backlog_id_and_breaking_marker_are_accepted():
    assert bash('git commit -m "docs(BL-0020)!: 調査メモ"') is None


def test_heredoc_message_is_checked():
    ok = "git commit -m \"$(cat <<'EOF'\nrefactor(R1-0018): 抽出\n\n本文\nEOF\n)\""
    ng = "git commit -m \"$(cat <<'EOF'\nいい感じにした\nEOF\n)\""
    assert bash(ok) is None
    assert bash(ng)


def test_message_from_file_or_editor_is_not_checked():
    assert bash("git commit -F msg.txt") is None
    assert bash("git commit --amend --no-edit") is None


@pytest.mark.parametrize("cmd", [
    'git commit --no-verify -m "feat(R1-0018): x"',
    'git commit -n -m "feat(R1-0018): x"',
    'git commit -anm "feat(R1-0018): x"',
])
def test_commit_no_verify_is_blocked(cmd):
    assert bash(cmd)


@pytest.mark.parametrize("sub", ["merge feature/x", "cherry-pick abc", "revert abc", "rebase feature/x", "am p.patch"])
def test_history_changing_commands_on_protected_branch_are_blocked(sub):
    assert bash(f"git {sub}", "develop")
    assert bash(f"git {sub}", "feature/R1-0018-x") is None


# ---------- push ----------

@pytest.mark.parametrize("cmd", [
    "git push origin main",
    "git push origin HEAD:develop",
    "git push origin feature/x:refs/heads/develop",
    "git push --all origin",
    "git push origin :main",
    "git push origin --delete develop",
])
def test_push_to_protected_branch_is_blocked(cmd):
    assert bash(cmd)


def test_bare_push_uses_current_branch():
    assert bash("git push", "develop")
    assert bash("git push -u origin HEAD") is None


@pytest.mark.parametrize("cmd", [
    "git push --force origin feature/R1-0018-x",
    "git push -f",
    "git push origin +feature/R1-0018-x",
    "git push --no-verify",
])
def test_force_and_no_verify_push_are_blocked(cmd):
    assert bash(cmd)


def test_force_with_lease_is_allowed_only_on_feature_branch():
    assert bash("git push --force-with-lease") is None
    assert bash("git push --force-with-lease origin release/R1", "release/R1")


def test_tags_can_be_pushed():
    assert bash("git push origin v1.0.0", "main") is None


# ---------- 複合コマンド・その他 ----------

def test_compound_commands_are_each_checked():
    assert bash('npm test && git push origin develop')
    assert bash('echo "git push origin main"') is None


def test_git_global_options_are_skipped():
    assert bash('git -C sub -c core.x=y push origin main')


def test_non_git_commands_are_allowed():
    assert bash("pytest -q") is None


@pytest.mark.parametrize("cmd", [
    "echo x >> docs/TASK.md",
    "sed -i 's/a/b/' docs/ARCHIVE.md",
    "cat x | tee docs/TASK.md",
    "rm docs/TASK.md",
    "echo 'flowchart LR' > docs/DEPENDENCIES.md",
])
def test_writing_generated_files_from_shell_is_blocked(cmd):
    assert bash(cmd)


def test_reading_generated_files_is_allowed():
    assert bash("cat docs/TASK.md") is None
    assert bash("git diff docs/TASK.md") is None


# ---------- ファイル編集 ----------

def test_editing_generated_files_is_blocked(tmp_path):
    (tmp_path / ".testfirst-waterfall.json").write_text("{}")
    assert check_file(str(tmp_path / "docs" / "TASK.md"), str(tmp_path))
    assert check_file("docs/ARCHIVE.md", str(tmp_path))
    assert check_file("docs/DEPENDENCIES.md", str(tmp_path))
    assert check_file(str(tmp_path / "docs" / "design.md"), str(tmp_path)) is None


def test_repos_without_config_are_not_guarded(tmp_path):
    assert check_file(str(tmp_path / "docs" / "TASK.md"), str(tmp_path)) is None


# ---------- 実プロセス（stdin JSON → exit code） ----------

def run_hook(mode, payload):
    return subprocess.run([sys.executable, str(GUARD), mode], input=json.dumps(payload),
                          capture_output=True, text=True)


@pytest.fixture
def repo(tmp_path):
    def git(*a):
        subprocess.run(["git", *a], cwd=tmp_path, check=True, capture_output=True)
    git("init", "-q", "-b", "develop")
    git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "--allow-empty", "-m", "init")
    (tmp_path / ".testfirst-waterfall.json").write_text(json.dumps({"protected_branches": ["main", "develop"]}))
    return tmp_path


def test_process_blocks_with_exit_2_and_reason(repo):
    r = run_hook("bash", {"tool_name": "Bash", "cwd": str(repo),
                          "tool_input": {"command": 'git commit -m "feat(R1-0018): x"'}})
    assert r.returncode == 2 and "develop" in r.stderr


def test_process_allows_outside_configured_repo(tmp_path):
    r = run_hook("bash", {"tool_name": "Bash", "cwd": str(tmp_path),
                          "tool_input": {"command": "git push origin main"}})
    assert r.returncode == 0


def test_session_start_injects_rules_only_in_configured_repo(repo, tmp_path_factory):
    assert "TDD" in run_hook("session", {"cwd": str(repo)}).stdout
    other = tmp_path_factory.mktemp("other")
    assert run_hook("session", {"cwd": str(other)}).stdout == ""


def test_broken_input_never_blocks():
    r = subprocess.run([sys.executable, str(GUARD), "bash"], input="not json",
                       capture_output=True, text=True)
    assert r.returncode == 0


def test_cd_into_configured_repo_is_guarded(repo, tmp_path_factory):
    outside = tmp_path_factory.mktemp("outside")
    r = run_hook("bash", {"tool_name": "Bash", "cwd": str(outside),
                          "tool_input": {"command": f"cd {repo} && git push origin develop"}})
    assert r.returncode == 2
    r = run_hook("bash", {"tool_name": "Bash", "cwd": str(outside),
                          "tool_input": {"command": f"git -C {repo} commit -m 'feat(R1-0018): x'"}})
    assert r.returncode == 2


@pytest.mark.parametrize("cmd", [
    'git commit -m "$1"',
    'git commit -m "$MSG"',
    'git commit -m "$(cat msg.txt)"',
    'git commit -m "feat(R1-0018): ${TITLE}"',
])
def test_commit_message_through_variables_is_blocked_with_clear_reason(cmd):
    msg = bash(cmd)
    assert msg and "直接" in msg


def test_dollar_inside_single_quotes_is_literal():
    assert bash("git commit -m 'feat(R1-0018): $5 の割引を追加'") is None


# ---------- Codex 対応 ----------

from guard import check_patch, patch_paths  # noqa: E402

PATCH_TASK = """*** Begin Patch
*** Update File: docs/TASK.md
@@
-old
+new
*** End Patch"""

PATCH_OK = """*** Begin Patch
*** Add File: fizzbuzz/json_out.py
+print(1)
*** Update File: README.md
*** Move to: docs/README.md
*** End Patch"""


def test_patch_paths_lists_every_touched_file():
    assert patch_paths(PATCH_OK) == ["fizzbuzz/json_out.py", "README.md", "docs/README.md"]


def test_apply_patch_touching_generated_file_is_blocked(tmp_path):
    (tmp_path / ".testfirst-waterfall.json").write_text("{}")
    assert check_patch(PATCH_TASK, str(tmp_path))
    assert check_patch(PATCH_TASK.replace("Update", "Delete"), str(tmp_path))
    assert check_patch(PATCH_OK, str(tmp_path)) is None


def test_patch_moving_a_file_onto_generated_path_is_blocked(tmp_path):
    (tmp_path / ".testfirst-waterfall.json").write_text("{}")
    p = "*** Begin Patch\n*** Update File: notes.md\n*** Move to: docs/ARCHIVE.md\n*** End Patch"
    assert check_patch(p, str(tmp_path))


def test_patch_sent_through_bash_heredoc_is_checked(repo):
    cmd = "apply_patch <<'EOF'\n" + PATCH_TASK + "\nEOF"
    r = run_hook("bash", {"tool_name": "Bash", "cwd": str(repo), "tool_input": {"command": cmd}})
    assert r.returncode == 2


def test_codex_apply_patch_payload_is_blocked_by_process(repo):
    r = run_hook("patch", {"tool_name": "apply_patch", "cwd": str(repo),
                           "tool_input": {"command": PATCH_TASK}})
    assert r.returncode == 2 and "TASK.md" in r.stderr


def test_session_for_codex_uses_codex_skill_names(repo):
    out = subprocess.run([sys.executable, str(GUARD), "session", "codex"],
                         input=json.dumps({"cwd": str(repo)}), capture_output=True, text=True).stdout
    assert "$testfirst-plan" in out and "/testfirst-waterfall:plan" not in out


def test_rules_file_next_to_script_is_preferred(tmp_path, repo):
    import shutil
    d = tmp_path / "copy"
    d.mkdir()
    shutil.copy(GUARD, d / "testfirst_guard.py")
    (d / "always-rules.md").write_text("# ローカルのルール TDD\n")
    out = subprocess.run([sys.executable, str(d / "testfirst_guard.py"), "session"],
                         input=json.dumps({"cwd": str(repo)}), capture_output=True, text=True).stdout
    assert "ローカルのルール" in out


# ---------- Codex 用の資材 ----------

CODEX = ROOT / "skills" / "setup" / "assets" / "codex"


def test_codex_assets_are_up_to_date():
    r = subprocess.run([sys.executable, str(ROOT / "tools" / "build_codex_assets.py"), "--check"],
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stdout


def test_codex_skills_use_codex_names_only():
    for md in (CODEX / ".agents" / "skills").rglob("*.md"):
        text = md.read_text(encoding="utf-8")
        assert "/testfirst-waterfall:" not in text.replace("Claude Code の `/testfirst-waterfall:setup`", ""), md
        assert "$ARGUMENTS" not in text, md
        assert "$testfirst-setup" not in text and "``/testfirst" not in text, md   # setup は Codex にない
        assert "CLAUDE_PLUGIN_ROOT" not in text, md


def test_codex_references_have_no_plugin_root():
    for f in (CODEX / ".agents" / "skills").rglob("*.md"):
        assert "CLAUDE_PLUGIN_ROOT" not in f.read_text(encoding="utf-8"), f


def test_codex_has_every_command_skill_and_the_scan_script():
    names = {d.name for d in (CODEX / ".agents" / "skills").iterdir()}
    for s in ("plan", "new-milestone", "new-task", "start", "finish", "release", "triage", "achieve", "workflow",
              "teambuilding", "makedecision"):
        assert f"testfirst-{s}" in names
    assert (CODEX / ".agents" / "skills" / "testfirst-workflow" / "scripts" / "milestone_scan.py").exists()
    assert (CODEX / ".agents" / "skills" / "testfirst-workflow" / "scripts" / "team.py").exists()
    assert (CODEX / ".agents" / "skills" / "testfirst-workflow" / "scripts" / "decisions.py").exists()


def test_codex_hooks_json_commands_work_in_a_repo(repo):
    import shutil
    shutil.copytree(CODEX / ".codex", repo / ".codex")
    hooks = json.loads((repo / ".codex" / "hooks.json").read_text())["hooks"]
    patch_cmd = next(h["hooks"][0]["command"] for h in hooks["PreToolUse"] if h["matcher"] == "^apply_patch$")
    bash_cmd = next(h["hooks"][0]["command"] for h in hooks["PreToolUse"] if h["matcher"] == "^Bash$")
    session_cmd = hooks["SessionStart"][0]["hooks"][0]["command"]

    def run(cmd, payload):
        return subprocess.run(["bash", "-c", cmd], cwd=repo, input=json.dumps(payload), capture_output=True, text=True)

    assert run(patch_cmd, {"cwd": str(repo), "tool_input": {"command": PATCH_TASK}}).returncode == 2
    assert run(bash_cmd, {"cwd": str(repo), "tool_input": {"command": 'git commit -m "x"'}}).returncode == 2
    out = run(session_cmd, {"cwd": str(repo)}).stdout
    assert "$testfirst-plan" in out and "TDD" in out



def test_number_style_task_ids_are_accepted():
    assert bash('git commit -m "feat(T-0003): 対象自治体の管理"', "feature/T-0003-municipality") is None
    assert bash('git commit -m "feat(T-3): short"', "feature/T-0003-x")


# ---------- 実装の仮 Issue を作らせない（v0.7.0） ----------

@pytest.mark.parametrize("cmd", [
    'gh issue create --title "x の実装" --label phase:imp --label blocked-by-upstream --body y',
    'gh issue create -t x -l "phase:imp,blocked-by-upstream" -b y',
    'gh issue create --title x --label=blocked-by-upstream,planned --label=PHASE:IMP --body-file /tmp/b.md',
    'cd sub && gh issue create -t x -l phase:imp -l blocked-by-upstream -b y',
])
def test_creating_an_implementation_placeholder_is_blocked(cmd):
    msg = bash(cmd, "feature/T-0001-x")
    assert msg and "実装" in msg and "詳細設計" in msg


@pytest.mark.parametrize("cmd", [
    'gh issue create -t x -l phase:dd -l blocked-by-upstream -b y',
    'gh issue create -t x -l phase:imp -b y',
    'gh issue list --label phase:imp --label blocked-by-upstream',
    'gh issue edit 98 --remove-label blocked-by-upstream',
])
def test_other_issue_commands_are_allowed(cmd):
    assert bash(cmd, "feature/T-0001-x") is None


# ---------- 同じコマンドの中でのブランチの切り替えと、試しのブランチ（v0.13.0） ----------

@pytest.mark.parametrize("switch", ["git switch -c feature/T-0018-x develop", "git checkout -b feature/T-0018-x",
                                    "git switch --create=feature/T-0018-x", "git switch feature/T-0018-x"])
def test_commit_after_switching_in_the_same_command_is_judged_on_the_new_branch(switch):
    cmd = f'{switch} && git add a.py && git commit -m "test(T-0018): 失敗するテスト [red]"'
    assert bash(cmd, branch="develop") is None


def test_switching_to_a_protected_branch_or_restoring_a_file_does_not_unlock_commits():
    assert "禁止" in bash('git switch develop && git commit -m "test(T-0018): x"', branch="feature/T-0018-x")
    # `git checkout <名前>` はファイルの復元と区別できないので、今のブランチ（develop）で判定する
    assert "禁止" in bash('git checkout feature/T-0018-x && git commit -m "test(T-0018): x"', branch="develop")
    assert "禁止" in bash('git checkout -- a.py && git commit -m "test(T-0018): x"', branch="develop")
    # 切り替えたあとの push も、移った先で判定する
    assert bash("git switch -c feature/T-0018-x && git push -u origin HEAD", branch="develop") is None


def test_spike_branches_accept_the_spike_type():
    assert bash('git commit -m "spike(T-0205): venv を tool_cache に置いて測る"', branch="spike/T-0205-ci") is None
    assert "形式が違います" in bash('git commit -m "spike(T-0205): x"', branch="feature/T-0205-ci")
    assert "形式が違います" in bash('git commit -m "spike: x"', branch="spike/T-0205-ci")
