"""skills/setup/scripts/upstream.py のテスト（GitHub には接続しない）。"""
import io
import json
import sys
import tarfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills" / "setup" / "scripts"))
import upstream as u  # noqa: E402

YML = """jobs:
  test:
    steps:
      - uses: actions/checkout@v4
      # --- setup: begin ---
{setup}      # --- setup: end ---
      - name: Run tests
        run: {cmd}
{tail}"""


def yml(setup="      - uses: actions/setup-python@v5\n", cmd="python3 -m pytest -q", tail=""):
    return YML.format(setup=setup, cmd=cmd, tail=tail)


def make_root(path: Path, files: dict, version="0.9.0") -> Path:
    (path / ".claude-plugin").mkdir(parents=True)
    (path / ".claude-plugin" / "plugin.json").write_text(json.dumps({"version": version}))
    for rel, text in files.items():
        f = path / u.ASSETS / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(text, encoding="utf-8")
    return path


SECTION_OLD = "<!-- testfirst-waterfall:begin -->\nold\n<!-- testfirst-waterfall:end -->\n"
SECTION_NEW = "<!-- testfirst-waterfall:begin -->\nnew\n<!-- testfirst-waterfall:end -->\n"
BASE = {"DEVELOPMENT_RULES.md": "rules v1", "scripts/gen_tasks.py": "gen v1", "scripts/old.py": "old",
        "scripts/old2.py": "old2", "claude-md-section.md": SECTION_OLD, ".github/workflows/test.yml": yml(),
        "testfirst-waterfall.json": json.dumps({"test_command": "x"}), "gitignore-section.txt": "__pycache__/\n"}
NEW = {"DEVELOPMENT_RULES.md": "rules v2", "scripts/gen_tasks.py": "gen v2", "scripts/new.py": "new",
       "claude-md-section.md": SECTION_NEW, ".github/workflows/test.yml": yml(tail="  tooling: {}\n"),
       "testfirst-waterfall.json": json.dumps({"test_command": "x", "stale_days": 3}),
       "gitignore-section.txt": "# comment\n__pycache__/\n.pytest_cache/\n",
       "codex/.codex/hooks.json": "{}", "codex/agents-md-section.md": SECTION_NEW}


@pytest.fixture
def roots(tmp_path):
    base = make_root(tmp_path / "base", BASE, "0.8.1")
    new = make_root(tmp_path / "new", NEW)
    repo = tmp_path / "repo"
    repo.mkdir()
    for rel, text in {
        "DEVELOPMENT_RULES.md": "rules v1",                      # 手を加えていない → 置き換える
        "scripts/gen_tasks.py": "gen v1 + 手直し",               # 書き換えている → 要確認
        "scripts/old.py": "old",                                 # 正本からなくなった
        "scripts/old2.py": "old2 + 手直し",
        "CLAUDE.md": "# Project\n\n" + SECTION_OLD,              # 節だけ置き換える
        ".github/workflows/test.yml": yml(setup="      - uses: actions/setup-node@v4\n", cmd="npm test"),
        ".testfirst-waterfall.json": json.dumps({"test_command": "npm test"}),
        ".gitignore": "node_modules\n__pycache__/",
    }.items():
        (repo / rel).parent.mkdir(parents=True, exist_ok=True)
        (repo / rel).write_text(text, encoding="utf-8")
    return base, new, repo


def by_dst(items):
    return {it["dst"]: it for it in items}


def test_latest_tag_compares_versions_not_strings():
    assert u.latest_tag(["v0.9.1", "v0.10.0", "v0.8.1", "latest", "0.11.0", "v1.0"]) == "v0.10.0"
    assert u.latest_tag(["main"]) is None


@pytest.mark.parametrize("text", ["o/n", "https://github.com/o/n", "https://github.com/o/n.git",
                                  "git@github.com:o/n.git", "https://github.com/o/n/"])
def test_repo_slug(text):
    assert u.repo_slug(text) == "o/n"


def test_status_tells_untouched_old_files_from_customized_ones(roots):
    base, new, repo = roots
    items = by_dst(u.plan_sync(repo, new, base, codex=False))
    assert items["DEVELOPMENT_RULES.md"]["status"] == "outdated"
    assert items["scripts/gen_tasks.py"]["status"] == "customized"
    assert items["scripts/new.py"]["status"] == "missing"
    assert items["scripts/old.py"]["status"] == "removed"
    assert items["scripts/old2.py"]["status"] == "removed-customized"
    assert items["CLAUDE.md"]["status"] == "outdated"
    # 言語の準備とテストのコマンドの違いは、書き換えとみなさない
    assert items[".github/workflows/test.yml"]["status"] == "outdated"
    assert items[".testfirst-waterfall.json"] == {**items[".testfirst-waterfall.json"],
                                                  "status": "missing-keys", "detail": ["stale_days"]}
    assert items[".gitignore"]["detail"] == [".pytest_cache/"]
    assert ".codex/hooks.json" not in items and "AGENTS.md" not in items


def test_without_a_recorded_base_differences_need_a_decision(roots):
    _, new, repo = roots
    items = by_dst(u.plan_sync(repo, new, None, codex=False))
    assert items["DEVELOPMENT_RULES.md"]["status"] == "differs"
    assert items["scripts/new.py"]["status"] == "missing"
    assert "scripts/old.py" not in items


def test_apply_writes_only_safe_items_and_keeps_project_specific_parts(roots):
    base, new, repo = roots
    items = u.plan_sync(repo, new, base, codex=True)
    done = {it["dst"] for it in u.apply_sync(repo, items, skip={"scripts/new.py"})}
    assert done == {"DEVELOPMENT_RULES.md", "CLAUDE.md", ".github/workflows/test.yml", ".gitignore",
                    ".codex/hooks.json", "AGENTS.md"}
    assert (repo / "DEVELOPMENT_RULES.md").read_text() == "rules v2"
    assert (repo / "scripts/gen_tasks.py").read_text() == "gen v1 + 手直し"
    assert not (repo / "scripts/new.py").exists()
    assert (repo / "scripts/old.py").exists()                       # 削除は人が決める
    assert (repo / "CLAUDE.md").read_text() == "# Project\n\n" + SECTION_NEW.strip() + "\n"
    test_yml = (repo / ".github/workflows/test.yml").read_text()
    assert "setup-node" in test_yml and "run: npm test" in test_yml and "tooling" in test_yml
    assert (repo / ".gitignore").read_text() == "node_modules\n__pycache__/\n.pytest_cache/\n"
    assert json.loads((repo / ".testfirst-waterfall.json").read_text()) == {"test_command": "npm test"}
    assert (repo / "AGENTS.md").read_text() == SECTION_NEW
    # もう一度比べると、残るのは人の判断が必要なものだけ
    left = {it["dst"]: it["status"] for it in u.plan_sync(repo, new, base, codex=True) if it["status"] != "same"}
    assert left == {"scripts/gen_tasks.py": "customized", "scripts/new.py": "missing",
                    "scripts/old.py": "removed", "scripts/old2.py": "removed-customized",
                    ".testfirst-waterfall.json": "missing-keys"}


def test_apply_appends_a_section_to_an_existing_file_without_markers(tmp_path):
    new = make_root(tmp_path / "new", {"claude-md-section.md": SECTION_NEW})
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "CLAUDE.md").write_text("# Project\n")
    u.apply_sync(repo, u.plan_sync(repo, new, None, codex=False))
    assert (repo / "CLAUDE.md").read_text() == "# Project\n\n" + SECTION_NEW


def test_fresh_install_copies_the_config_and_records_the_version(tmp_path):
    new = make_root(tmp_path / "new", {"testfirst-waterfall.json": json.dumps({"review": "approve"})})
    repo = tmp_path / "repo"
    repo.mkdir()
    u.apply_sync(repo, u.plan_sync(repo, new, None, codex=False))
    assert u.record(repo, {"repo": "o/n", "ref": "v0.9.0", "commit": "abc", "version": "0.9.0", "root": "/x"})
    cfg = json.loads((repo / ".testfirst-waterfall.json").read_text())
    assert cfg == {"review": "approve", "upstream": {"repo": "o/n", "ref": "v0.9.0", "commit": "abc",
                                                     "version": "0.9.0"}}


def _tar(path: Path, members: dict) -> Path:
    with tarfile.open(path, "w:gz") as tf:
        for name, data in members.items():
            info = tarfile.TarInfo(name)
            if data is None:
                info.type, info.linkname = tarfile.SYMTYPE, "/etc/passwd"
                tf.addfile(info)
            else:
                info.size = len(data)
                info.mode = 0o755 if name.endswith(".py") else 0o644
                tf.addfile(info, io.BytesIO(data))
    return path


def test_extract_takes_only_the_plugin_folder(tmp_path):
    top = "o-n-abc123/plugins/testfirst-waterfall/"
    tar = _tar(tmp_path / "a.tgz", {top + ".claude-plugin/plugin.json": b'{"version": "0.9.0"}',
                                    top + "skills/setup/assets/scripts/gen_tasks.py": b"print()",
                                    top + "skills/setup/assets/link": None,
                                    "o-n-abc123/README.md": b"x"})
    root = u.extract_plugin(tar, tmp_path / "out")
    assert u.plugin_version(root) == "0.9.0"
    assert (root / "skills/setup/assets/scripts/gen_tasks.py").stat().st_mode & 0o111
    assert not (root / "skills/setup/assets/link").exists()
    assert not (root / "README.md").exists()


def test_extract_refuses_paths_that_escape(tmp_path):
    tar = _tar(tmp_path / "a.tgz", {"o-n-abc/plugins/testfirst-waterfall/../../../evil": b"x"})
    with pytest.raises(ValueError):
        u.extract_plugin(tar, tmp_path / "out")


def test_warnings_for_an_old_plugin_a_mismatched_tag_and_a_local_marketplace():
    up = {"ref": "v0.9.0", "version": "0.8.1"}
    w = u.warnings_for(up, "0.8.0", [{"marketplace": "m", "source": "directory", "where": "/p"},
                                     {"marketplace": "g", "source": "github", "where": "o/n"}])
    assert any("版を上げずにタグ" in x for x in w)
    assert any("より古い" in x for x in w)
    assert sum("directory" in x for x in w) == 1 and not any("「g」" in x for x in w)
    assert u.warnings_for({"ref": "v0.9.0", "version": "0.9.0"}, "0.9.0", []) == []


def test_marketplace_sources_finds_the_marketplace_that_lists_the_plugin(tmp_path):
    for name, plugin in (("mine", u.PLUGIN_NAME), ("other", "x")):
        d = tmp_path / name / ".claude-plugin"
        d.mkdir(parents=True)
        (d / "marketplace.json").write_text(json.dumps({"plugins": [{"name": plugin}]}))
    known = {"mine": {"source": {"source": "directory", "path": str(tmp_path / "mine")}},
             "other": {"source": {"source": "github", "repo": "a/b"}, "installLocation": str(tmp_path / "other")}}
    (tmp_path / ".claude" / "plugins").mkdir(parents=True)
    (tmp_path / ".claude" / "plugins" / "known_marketplaces.json").write_text(json.dumps(known))
    assert u.marketplace_sources(tmp_path) == [{"marketplace": "mine", "source": "directory",
                                                "where": str(tmp_path / "mine")}]


# ---------- runs-on と、変わったテストだけを流すコマンド（v0.12.0） ----------

NEW_YML = """jobs:
  test:
    runs-on: ubuntu-latest
    steps:
      # --- setup: begin ---
      - uses: actions/setup-python@v5
      # --- setup: end ---
      - name: Run tests
        if: steps.plan.outputs.full == 'true'
        run: python3 -m pytest -q
      - name: Run changed tests
        if: steps.plan.outputs.full != 'true'
        env:
          CHANGED_TESTS: x
        run: python3 -m pytest -q $CHANGED_TESTS
"""
OLD_YML = """jobs:
  test:
    runs-on: ubuntu-latest
    steps:
      # --- setup: begin ---
      - uses: actions/setup-python@v5
      # --- setup: end ---
      - name: Run tests
        run: python3 -m pytest -q
  tooling:
    runs-on: ubuntu-latest
"""
SYNC = "jobs:\n  sync:\n    runs-on: ubuntu-latest\n    steps: []\n"
SYNC_NEW = "jobs:\n  sync:\n    runs-on: ubuntu-latest\n    steps: [new]\n"


@pytest.mark.parametrize("cmd,expected", [
    ("python3 -m pytest -q", "python3 -m pytest -q $CHANGED_TESTS"),
    ("npm test", "npm test -- $CHANGED_TESTS"),
    ("npm test -- --silent", "npm test -- --silent $CHANGED_TESTS"),
    ("npx vitest run", "npx vitest run $CHANGED_TESTS"),
    ("cargo test", "cargo test"),
    ("./gradlew test", "./gradlew test"),
])
def test_changed_tests_command(cmd, expected):
    assert u.changed_tests_command(cmd) == expected


def test_runs_on_is_not_a_customization_and_is_kept_on_update(tmp_path):
    base = make_root(tmp_path / "base", {".github/workflows/test.yml": OLD_YML,
                                         ".github/workflows/sync-tasks.yml": SYNC})
    new = make_root(tmp_path / "new", {".github/workflows/test.yml": NEW_YML,
                                       ".github/workflows/sync-tasks.yml": SYNC_NEW})
    repo = tmp_path / "repo"
    (repo / ".github/workflows").mkdir(parents=True)
    # runner を mac-mini に変え、Node のテストにしているリポジトリ（設定に runs_on はない）
    (repo / ".github/workflows/test.yml").write_text(
        OLD_YML.replace("ubuntu-latest", "[self-hosted, mac-mini]")
        .replace("python3 -m pytest -q", "npm test").replace("setup-python@v5", "setup-node@v4"))
    (repo / ".github/workflows/sync-tasks.yml").write_text(SYNC.replace("ubuntu-latest", "[self-hosted, mac-mini]"))
    items = by_dst(u.plan_sync(repo, new, base, codex=False))
    assert items[".github/workflows/test.yml"]["status"] == "outdated"
    assert items[".github/workflows/sync-tasks.yml"]["status"] == "outdated"
    u.apply_sync(repo, list(items.values()))
    test_yml = (repo / ".github/workflows/test.yml").read_text()
    assert "runs-on: [self-hosted, mac-mini]" in test_yml and "tooling" not in test_yml
    assert "setup-node@v4" in test_yml
    assert "        run: npm test\n" in test_yml and "run: npm test -- $CHANGED_TESTS" in test_yml
    assert "if: steps.plan.outputs.full == 'true'" in test_yml
    assert (repo / ".github/workflows/sync-tasks.yml").read_text() == SYNC_NEW.replace(
        "ubuntu-latest", "[self-hosted, mac-mini]")
    # 次の更新でも、書き換えとはみなさない
    left = {it["dst"]: it["status"] for it in u.plan_sync(repo, new, new, codex=False)}
    assert left[".github/workflows/test.yml"] == "same" and left[".github/workflows/sync-tasks.yml"] == "same"


def test_runs_on_from_the_config_wins_and_can_be_written_per_workflow(tmp_path):
    repo = tmp_path / "repo"
    (repo / ".github/workflows").mkdir(parents=True)
    (repo / ".github/workflows/test.yml").write_text(NEW_YML)
    (repo / ".github/workflows/sync-tasks.yml").write_text(SYNC)
    cfg = {"runs_on": {"default": ["self-hosted", "mac-mini"], "sync-tasks": "ubuntu-latest"}}
    (repo / ".testfirst-waterfall.json").write_text(json.dumps(cfg))
    changed = u.write_runs_on(repo, ["test.yml", "sync-tasks.yml", "link-check.yml"])
    assert changed == [{"file": ".github/workflows/test.yml", "runs_on": "[self-hosted, mac-mini]",
                        "changes": ["runs-on: [self-hosted, mac-mini]"]}]
    assert "runs-on: [self-hosted, mac-mini]" in (repo / ".github/workflows/test.yml").read_text()
    assert u.runs_on_value({"runs_on": {"default": ""}}, "test") is None
    assert u.runs_on_value({}, "test") is None
    # 書き込み（apply）でも設定が優先する
    new = make_root(tmp_path / "new", {".github/workflows/sync-tasks.yml": SYNC_NEW})
    (repo / ".github/workflows/sync-tasks.yml").write_text(SYNC.replace("ubuntu-latest", "macos"))
    items = u.plan_sync(repo, new, new, codex=False)
    u.apply_sync(repo, [dict(it, status="outdated") for it in items])
    assert "runs-on: ubuntu-latest" in (repo / ".github/workflows/sync-tasks.yml").read_text()


# ---------- PR で流すテストと、1ジョブの CI（v0.13.0） ----------

LINK = """on:
  pull_request:
    types: [opened, edited, synchronize, reopened, ready_for_review]
jobs:
  link:
    runs-on: ubuntu-latest
"""


@pytest.mark.parametrize("cmd,expected", [
    ("python3 -m pytest -q", 'python3 -m pytest -q -m "not slow"'),
    ('python3 -m pytest -q -m "not e2e"', 'python3 -m pytest -q -m "not e2e"'),
    ("npm test", "npm test"),
])
def test_pr_tests_command(cmd, expected):
    assert u.pr_tests_command(cmd) == expected


def test_merge_keeps_or_derives_the_pr_test_command():
    new = NEW_YML.replace("      - name: Run changed tests", "      - name: Run PR tests\n        if: x\n"
                          "        run: python3 -m pytest -q -m \"not slow\"\n      - name: Run changed tests")
    old = OLD_YML.replace("python3 -m pytest -q", "python3 -m pytest -q tests")
    out = u.merge_test_yml(old, new)
    assert 'run: python3 -m pytest -q tests -m "not slow"' in out          # 前の版にはなかった → 作る
    mine = out.replace('tests -m "not slow"', 'tests -m "not e2e"')
    assert 'run: python3 -m pytest -q tests -m "not e2e"' in u.merge_test_yml(mine, new)   # 書き換えたものは残す
    assert u.normalize_test_yml(mine) == u.normalize_test_yml(new)


def test_single_job_sets_the_link_check_triggers(tmp_path):
    repo = tmp_path / "repo"
    (repo / ".github/workflows").mkdir(parents=True)
    (repo / ".github/workflows/link-check.yml").write_text(LINK)
    (repo / ".testfirst-waterfall.json").write_text(json.dumps({"ci_single_job": True}))
    changed = u.write_runs_on(repo, ["link-check.yml"])
    assert changed[0]["changes"] == ["types: [edited]"]
    text = (repo / ".github/workflows/link-check.yml").read_text()
    assert "types: [edited]" in text
    # 1ジョブにしても、正本と比べて書き換えとはみなさない。更新しても残る（設定がなければ今の値）
    assert u.normalize_link_yml(text) == u.normalize_link_yml(LINK)
    base = make_root(tmp_path / "base", {".github/workflows/link-check.yml": LINK})
    new = make_root(tmp_path / "new", {".github/workflows/link-check.yml": LINK + "    steps: [new]\n"})
    (repo / ".testfirst-waterfall.json").write_text(json.dumps({}))
    items = u.plan_sync(repo, new, base, codex=False)
    assert items[0]["kind"] == "link-yml" and items[0]["status"] == "outdated"
    u.apply_sync(repo, items)
    text = (repo / ".github/workflows/link-check.yml").read_text()
    assert "types: [edited]" in text and "steps: [new]" in text
    (repo / ".testfirst-waterfall.json").write_text(json.dumps({"ci_single_job": False}))
    u.write_runs_on(repo, ["link-check.yml"])
    assert "types: [opened, edited, synchronize, reopened, ready_for_review]" in \
        (repo / ".github/workflows/link-check.yml").read_text()
