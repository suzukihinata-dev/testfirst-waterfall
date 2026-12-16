#!/usr/bin/env python3
"""リポジトリへ入れるファイルの正本（GitHub のプラグインのリポジトリ）を取り込む。

setup は、インストール済みのプラグインのフォルダではなく、GitHub のリポジトリの版（タグ `v<版>`）を正本として、
対象のリポジトリにファイルを入れ・更新する。どの版を入れたかは `.testfirst-waterfall.json` の `upstream` に記録し、
次の更新では、その版（基準）と比べて「手を加えていない古いファイル」と「リポジトリで書き換えたファイル」を見分ける。

サブコマンド（対象のリポジトリの中で実行する。GitHub は gh CLI で読む）:
  fetch   正本の版を決めて取り込み、版・コミット・展開先と、プラグイン側の注意を出す（書き換えない）
  status  正本と対象のリポジトリを比べ、ファイルごとの状態を出す（書き換えない）
  apply   安全なものだけ書き込む（追加・手を加えていない古いファイルの置き換え・節と行の追記）。
          リポジトリで書き換えたもの・基準が不明で違うもの・設定のキー・削除の候補は触らず、報告する。
          最後に `.testfirst-waterfall.json` の `upstream` に取り込んだ版を記録する
  ci      設定の `runs_on` と `ci_single_job` を、リポジトリのワークフローに書く（GitHub には接続しない。旧名 runs-on）

ワークフローの `runs-on:` は、リポジトリごとに選ぶ（runner の台数や置き場所が違うため）。比べるときは無視し、
書き込むときは設定の `runs_on`（ワークフローのファイル名 → ラベル。`default` は全体の既定）、なければ今のファイルの値を残す。
Link check の起動のきっかけ（`types:`）も同じに扱う。設定 `ci_single_job` が true なら、本文と base の編集だけ（`[edited]`）にする
（PR の作成と push の検査は Test のジョブの中で行う）。

共通オプション:
  --repo OWNER/NAME   正本のリポジトリ（既定: .testfirst-waterfall.json の upstream.repo → plugin.json の repository）
  --ref REF           取り込む版（タグ・ブランチ・コミット。既定: 最新の v* タグ。タグがなければ既定のブランチ）
  --codex / --no-codex  Codex 用のファイルも対象にするか（既定: .testfirst-waterfall.json の agents に codex があるか）
  --json              機械向けの出力
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path, PurePosixPath

PLUGIN_NAME = "testfirst-waterfall"
PLUGIN_SUBDIR = f"plugins/{PLUGIN_NAME}"          # 正本のリポジトリの中のプラグインの場所
ASSETS = "skills/setup/assets"                    # プラグインの中の、リポジトリへ入れるファイルの場所
CONFIG_NAME = ".testfirst-waterfall.json"
CONFIG_ASSET = "testfirst-waterfall.json"
SECTIONS = {"claude-md-section.md": "CLAUDE.md", "codex/agents-md-section.md": "AGENTS.md"}
LINES = {"gitignore-section.txt": ".gitignore"}
TEST_YML = ".github/workflows/test.yml"
LINK_YML = ".github/workflows/link-check.yml"
LINK_TYPES_ALL = "[opened, edited, synchronize, reopened, ready_for_review]"
LINK_TYPES_SINGLE = "[edited]"
CODEX_PREFIX = "codex/"
SECTION_RE = re.compile(r"<!-- testfirst-waterfall:begin -->.*?<!-- testfirst-waterfall:end -->", re.S)
SETUP_BLOCK_RE = re.compile(r"(# --- setup: begin ---\n)(.*?)(^[ \t]*# --- setup: end ---)", re.S | re.M)
WORKFLOWS = ".github/workflows/"
# テストのコマンドの行（step の名前から run: まで。間に if: や env: があってもよい）
RUN_TESTS_RE = re.compile(r"(- name: Run tests\n(?:[ \t]+(?!run:)[^\n]*\n)*?[ \t]+run:)([^\n]*)")
RUN_PR_RE = re.compile(r"(- name: Run PR tests\n(?:[ \t]+(?!run:)[^\n]*\n)*?[ \t]+run:)([^\n]*)")
RUN_CHANGED_RE = re.compile(r"(- name: Run changed tests\n(?:[ \t]+(?!run:)[^\n]*\n)*?[ \t]+run:)([^\n]*)")
RUNS_ON_RE = re.compile(r"^([ \t]*runs-on:)([^\n]*)$", re.M)
TYPES_RE = re.compile(r"^([ \t]*types:)([^\n]*)$", re.M)
VERSION_RE = re.compile(r"^v?(\d+)\.(\d+)\.(\d+)$")
PLUGIN_ROOT = Path(__file__).resolve().parents[3]

LABELS = {
    "missing": "追加",
    "same": "最新",
    "outdated": "更新（手を加えていない古い版）",
    "customized": "要確認（リポジトリで書き換えている）",
    "differs": "要確認（基準の記録がなく、正本と違う）",
    "missing-keys": "要確認（設定に足りないキー）",
    "removed": "削除の候補（正本からなくなった）",
    "removed-customized": "削除の候補（正本からなくなり、リポジトリで書き換えている）",
}
SAFE = {"missing", "outdated"}


# ---------- 版 ----------

def parse_version(text: str | None) -> tuple[int, int, int] | None:
    m = VERSION_RE.match((text or "").strip())
    return (int(m.group(1)), int(m.group(2)), int(m.group(3))) if m else None


def latest_tag(tags: list[str]) -> str | None:
    versioned = [(parse_version(t), t) for t in tags if t.startswith("v") and parse_version(t)]
    return max(versioned)[1] if versioned else None


def repo_slug(text: str | None) -> str | None:
    """`owner/name`、`https://github.com/owner/name(.git)`、`git@github.com:owner/name.git` を owner/name に。"""
    if not text:
        return None
    m = re.search(r"(?:github\.com[/:])?([\w.-]+)/([\w.-]+?)(?:\.git)?/?$", text.strip())
    return f"{m.group(1)}/{m.group(2)}" if m else None


def plugin_version(root: Path) -> str | None:
    try:
        return json.loads((root / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8")).get("version")
    except (OSError, ValueError):
        return None


# ---------- 取り込み ----------

def extract_plugin(tar_path: Path, dest: Path, subdir: str = PLUGIN_SUBDIR) -> Path:
    """GitHub の tarball（先頭に <owner>-<repo>-<sha>/ が付く）から、プラグインのフォルダだけを dest に展開する。
    通常のファイルだけを書き、絶対パス・`..`・リンクは書かない。"""
    dest.mkdir(parents=True, exist_ok=True)
    prefix = subdir.strip("/") + "/"
    with tarfile.open(tar_path, "r:*") as tf:
        for m in tf.getmembers():
            parts = PurePosixPath(m.name).parts
            if len(parts) < 2:
                continue
            rel = "/".join(parts[1:])
            if not rel.startswith(prefix):
                continue
            inner = PurePosixPath(rel[len(prefix):])
            if inner.is_absolute() or ".." in inner.parts:
                raise ValueError(f"展開できないパスです: {m.name}")
            if not m.isfile():
                continue
            out = dest.joinpath(*inner.parts)
            out.parent.mkdir(parents=True, exist_ok=True)
            src = tf.extractfile(m)
            out.write_bytes(src.read() if src else b"")
            out.chmod(0o755 if m.mode & 0o111 else 0o644)
    if not (dest / ".claude-plugin" / "plugin.json").exists():
        raise ValueError(f"正本に {subdir}/.claude-plugin/plugin.json がありません")
    return dest


def _gh_bytes(*args: str) -> bytes:
    res = subprocess.run(["gh", *args], capture_output=True)
    if res.returncode != 0:
        raise RuntimeError(f"gh {' '.join(args)}: {res.stderr.decode('utf-8', 'replace').strip()}")
    return res.stdout


def _gh(*args: str) -> str:
    return _gh_bytes(*args).decode("utf-8")


def resolve_ref(repo: str, ref: str | None) -> tuple[str, str]:
    """(版の名前, コミット)。ref がなければ最新の v* タグ、タグがなければ既定のブランチ。"""
    if not ref:
        tags = _gh("api", "--paginate", f"repos/{repo}/tags?per_page=100", "--jq", ".[].name").split()
        ref = latest_tag(tags) or _gh("api", f"repos/{repo}", "--jq", ".default_branch").strip()
    assert ref
    commit = _gh("api", f"repos/{repo}/commits/{ref}", "--jq", ".sha").strip()
    return ref, commit


def download(repo: str, commit: str) -> Path:
    """正本のコミットのプラグインのフォルダを、一時フォルダに展開して返す（同じコミットは使い回す）。"""
    cache = Path(tempfile.gettempdir()) / "testfirst-waterfall-upstream" / repo.replace("/", "__") / commit
    if (cache / ".complete").exists():
        return cache
    work = Path(tempfile.mkdtemp(prefix="tfw-"))
    try:
        tar = work / "src.tar.gz"
        tar.write_bytes(_gh_bytes("api", f"repos/{repo}/tarball/{commit}"))
        root = extract_plugin(tar, work / "plugin")
        (root / ".complete").write_text(commit, encoding="utf-8")
        if cache.exists():
            shutil.rmtree(cache)
        cache.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(root), str(cache))
    finally:
        shutil.rmtree(work, ignore_errors=True)
    return cache


def load_upstream(repo: str, ref: str | None) -> dict:
    name, commit = resolve_ref(repo, ref)
    root = download(repo, commit)
    return {"repo": repo, "ref": name, "commit": commit, "version": plugin_version(root), "root": str(root)}


# ---------- プラグイン側の注意 ----------

def marketplace_sources(home: Path, plugin: str = PLUGIN_NAME) -> list[dict]:
    """このプラグインを含むマーケットプレイスと、その取得元（github / directory など）。"""
    try:
        known = json.loads((home / ".claude" / "plugins" / "known_marketplaces.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    out = []
    for name, m in known.items():
        src = m.get("source") or {}
        loc = Path(m.get("installLocation") or src.get("path") or "")
        try:
            listed = json.loads((loc / ".claude-plugin" / "marketplace.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if any(p.get("name") == plugin for p in listed.get("plugins", [])):
            out.append({"marketplace": name, "source": src.get("source"),
                        "where": src.get("repo") or src.get("url") or src.get("path")})
    return out


def warnings_for(up: dict, installed: str | None, sources: list[dict]) -> list[str]:
    out = []
    ref_v, up_v, in_v = parse_version(up["ref"]), parse_version(up.get("version")), parse_version(installed)
    if ref_v and up_v and ref_v != up_v:
        out.append(f"タグ {up['ref']} の plugin.json の版が {up.get('version')} です（版を上げずにタグを打った可能性）。")
    if up_v and in_v and in_v < up_v:
        out.append(f"インストール済みのプラグイン（{installed}）が正本（{up.get('version')}）より古いです。"
                   "先にプラグインを更新し（claude plugin marketplace update <マーケットプレイス> → "
                   f"claude plugin update {PLUGIN_NAME}@<マーケットプレイス> → /reload-plugins）、setup をやり直してください。")
    elif up_v and in_v and in_v > up_v:
        out.append(f"インストール済みのプラグイン（{installed}）が正本（{up.get('version')}）より新しいです"
                   "（まだタグを打っていない版）。リポジトリ側は正本の版に合わせます。")
    for s in sources:
        if s["source"] not in ("github", "git", "url"):
            out.append(f"プラグインを、マーケットプレイス「{s['marketplace']}」の {s['source']}（{s['where']}）から入れています。"
                       "GitHub のリポジトリからの取得に切り替えると、プラグインも正本と同じ版で更新できます"
                       "（マーケットプレイスの README の「入れる」）。")
    return out


# ---------- 比べる ----------

def entries(assets: Path, codex: bool) -> list[dict]:
    """正本の assets の各ファイルと、対象のリポジトリでの置き先・扱い。"""
    out = []
    for f in sorted(p for p in assets.rglob("*") if p.is_file() and "__pycache__" not in p.parts):
        rel = f.relative_to(assets).as_posix()
        if rel.startswith(CODEX_PREFIX) and not codex:
            continue
        if rel == CONFIG_ASSET:
            out.append({"src": rel, "dst": CONFIG_NAME, "kind": "config"})
        elif rel in SECTIONS:
            out.append({"src": rel, "dst": SECTIONS[rel], "kind": "section"})
        elif rel in LINES:
            out.append({"src": rel, "dst": LINES[rel], "kind": "lines"})
        elif rel == TEST_YML:
            out.append({"src": rel, "dst": rel, "kind": "test-yml"})
        elif rel == LINK_YML:
            out.append({"src": rel, "dst": rel, "kind": "link-yml"})
        elif rel.startswith(WORKFLOWS) and rel.endswith((".yml", ".yaml")):
            out.append({"src": rel, "dst": rel, "kind": "workflow"})
        else:
            dst = rel[len(CODEX_PREFIX):] if rel.startswith(CODEX_PREFIX) else rel
            out.append({"src": rel, "dst": dst, "kind": "file"})
    return out


def _read(p: Path) -> str | None:
    try:
        return p.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None


def section_of(text: str | None) -> str | None:
    m = SECTION_RE.search(text or "")
    return m.group(0) if m else None


def normalize_workflow(text: str | None) -> str | None:
    """runs-on は、リポジトリごとに選ぶので比べない。"""
    if text is None:
        return None
    return RUNS_ON_RE.sub(r"\1 <runs-on>", text)


def normalize_test_yml(text: str | None) -> str | None:
    """言語の準備（setup: begin〜end）とテストのコマンドは、リポジトリごとに書き換えるので比べない。"""
    if text is None:
        return None
    text = SETUP_BLOCK_RE.sub(r"\1\3", normalize_workflow(text))
    text = RUN_CHANGED_RE.sub(r"\1 <changed_tests_command>", text)
    text = RUN_PR_RE.sub(r"\1 <pr_test_command>", text)
    return RUN_TESTS_RE.sub(r"\1 <test_command>", text)


def normalize_link_yml(text: str | None) -> str | None:
    """Link check の起動のきっかけ（ci_single_job で変わる）と runs-on は比べない。"""
    if text is None:
        return None
    return TYPES_RE.sub(r"\1 <types>", normalize_workflow(text), count=1)


def pr_tests_command(test_command: str) -> str:
    """PR で流すテストのコマンド（重いテストの印 slow を除く）。印で外せない言語は全テスト。"""
    cmd = test_command.strip()
    if "pytest" in cmd and not re.search(r"pytest\b.*\s-m\s", cmd):
        return f'{cmd} -m "not slow"'
    return cmd


def changed_tests_command(test_command: str) -> str:
    """変わったテストのファイルだけを流すコマンド（$CHANGED_TESTS にファイルが入る）。渡せない言語は全テスト。"""
    cmd = test_command.strip()
    if "pytest" in cmd or re.search(r"\b(jest|vitest)\b", cmd) or cmd.startswith("yarn"):
        return f"{cmd} $CHANGED_TESTS"
    if re.match(r"^(npm|pnpm)( run)? test\b", cmd):   # npm は「--」のあとの引数をテストの実行に渡す
        return f"{cmd} $CHANGED_TESTS" if " -- " in cmd else f"{cmd} -- $CHANGED_TESTS"
    return cmd


def merge_test_yml(current: str, new: str) -> str:
    """新しい test.yml に、今のリポジトリの言語の準備とテストのコマンドを残す。"""
    block = SETUP_BLOCK_RE.search(current)
    run = RUN_TESTS_RE.search(current)
    changed = RUN_CHANGED_RE.search(current)
    pr_run = RUN_PR_RE.search(current)
    out = new
    if block:
        out = SETUP_BLOCK_RE.sub(lambda m: m.group(1) + block.group(2) + m.group(3), out, count=1)
    if run:
        out = RUN_TESTS_RE.sub(lambda m: m.group(1) + run.group(2), out, count=1)
        cmd = changed.group(2) if changed else " " + changed_tests_command(run.group(2))
        out = RUN_CHANGED_RE.sub(lambda m: m.group(1) + cmd, out, count=1)
        pr_cmd = pr_run.group(2) if pr_run else " " + pr_tests_command(run.group(2))
        out = RUN_PR_RE.sub(lambda m: m.group(1) + pr_cmd, out, count=1)
    return out


def runs_on_value(cfg: dict | None, workflow: str) -> str | None:
    """設定の runs_on から、ワークフロー（ファイル名、拡張子なし）の runs-on の値（YAML の書き方）。なければ None。"""
    table = (cfg or {}).get("runs_on")
    if not isinstance(table, dict):
        return None
    v = table.get(workflow, table.get("default"))
    if isinstance(v, list) and v and all(isinstance(x, str) and x.strip() for x in v):
        return "[" + ", ".join(x.strip() for x in v) + "]"
    if isinstance(v, str) and v.strip():
        return v.strip()
    return None


def link_types_value(cfg: dict | None) -> str | None:
    """設定 ci_single_job から、Link check の types の値。設定になければ None（今のファイルの値を残す）。"""
    v = (cfg or {}).get("ci_single_job")
    if isinstance(v, bool):
        return LINK_TYPES_SINGLE if v else LINK_TYPES_ALL
    return None


def keep_link_types(current: str | None, new: str, value: str | None) -> str:
    if value is None and current:
        m = TYPES_RE.search(current)
        value = m.group(2).strip() if m else None
    return TYPES_RE.sub(lambda m: f"{m.group(1)} {value}", new, count=1) if value else new


def set_runs_on(text: str, value: str) -> str:
    return RUNS_ON_RE.sub(lambda m: f"{m.group(1)} {value}", text)


def keep_runs_on(current: str | None, new: str, value: str | None) -> str:
    """書き込むワークフローの runs-on：設定にあればその値、なければ今のファイルの値（すべて同じときだけ）。"""
    if value is None and current:
        found = {m.group(2).strip() for m in RUNS_ON_RE.finditer(current)}
        value = found.pop() if len(found) == 1 else None
    return set_runs_on(new, value) if value else new


def _view(kind: str, text: str | None) -> str | None:
    if kind == "section":
        return section_of(text)
    if kind == "test-yml":
        return normalize_test_yml(text)
    if kind == "workflow":
        return normalize_workflow(text)
    if kind == "link-yml":
        return normalize_link_yml(text)
    return text


def classify(current: str | None, new: str | None, base: str | None, base_known: bool) -> str:
    if current is None:
        return "missing"
    if current == new:
        return "same"
    if base_known and base is not None and current == base:
        return "outdated"
    return "customized" if base_known else "differs"


def missing_lines(current: str | None, new: str) -> list[str]:
    have = {ln.strip() for ln in (current or "").splitlines()}
    return [ln for ln in new.splitlines() if ln.strip() and not ln.lstrip().startswith("#") and ln.strip() not in have]


def missing_keys(current: str | None, new: str) -> list[str]:
    try:
        cur = json.loads(current or "{}")
    except ValueError:
        cur = {}
    return [k for k in json.loads(new) if k not in cur]


def plan_sync(repo_root: Path, new_root: Path, base_root: Path | None, codex: bool) -> list[dict]:
    """ファイルごとの状態。base_root（前回取り込んだ版）がなければ、正本と違うものは「基準不明」。"""
    new_assets = new_root / ASSETS
    base_assets = base_root / ASSETS if base_root else None
    items = []
    for e in entries(new_assets, codex):
        cur_text = _read(repo_root / e["dst"])
        new_text = _read(new_assets / e["src"]) or ""
        item = dict(e, src_path=str(new_assets / e["src"]))
        if e["kind"] == "lines":
            lack = missing_lines(cur_text, new_text)
            item.update(status="missing" if lack else "same", detail=lack)
        elif e["kind"] == "config":
            if cur_text is None:
                item.update(status="missing", detail=[])
            else:
                lack = missing_keys(cur_text, new_text)
                item.update(status="missing-keys" if lack else "same", detail=lack)
        else:
            base_text = _read(base_assets / e["src"]) if base_assets else None
            item["status"] = classify(_view(e["kind"], cur_text), _view(e["kind"], new_text),
                                      _view(e["kind"], base_text), base_assets is not None)
            item["detail"] = []
        items.append(item)
    if base_assets:   # 前回の版にあって、正本からなくなったファイル
        now = {e["dst"] for e in items}
        for e in entries(base_assets, codex):
            if e["kind"] != "file" or e["dst"] in now:
                continue
            cur = _read(repo_root / e["dst"])
            if cur is None:
                continue
            status = "removed" if cur == _read(base_assets / e["src"]) else "removed-customized"
            items.append(dict(e, src_path=None, status=status, detail=[]))
    return items


# ---------- 書き込む ----------

def _config(repo_root: Path) -> dict | None:
    try:
        return json.loads((repo_root / CONFIG_NAME).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def apply_sync(repo_root: Path, items: list[dict], skip: set[str] = frozenset()) -> list[dict]:
    """安全なもの（追加・手を加えていない古い版の置き換え・節と行の追記）だけ書く。書いたものを返す。"""
    done = []
    cfg = _config(repo_root)
    for it in items:
        if it["status"] not in SAFE or it["dst"] in skip:
            continue
        dst = repo_root / it["dst"]
        src = Path(it["src_path"])
        dst.parent.mkdir(parents=True, exist_ok=True)
        cur = _read(dst)
        if it["kind"] in ("file", "config"):
            shutil.copyfile(src, dst)
            shutil.copymode(src, dst)
        elif it["kind"] in ("test-yml", "workflow", "link-yml"):
            new = src.read_text(encoding="utf-8")
            if it["kind"] == "test-yml" and cur is not None:
                new = merge_test_yml(cur, new)
            if it["kind"] == "link-yml":
                new = keep_link_types(cur, new, link_types_value(cfg))
            new = keep_runs_on(cur, new, runs_on_value(cfg, Path(it["dst"]).stem))
            dst.write_text(new, encoding="utf-8")
        elif it["kind"] == "section":
            section = src.read_text(encoding="utf-8").strip()
            if cur is None:
                dst.write_text(section + "\n", encoding="utf-8")
            elif section_of(cur):
                dst.write_text(SECTION_RE.sub(lambda _: section, cur, count=1), encoding="utf-8")
            else:
                dst.write_text(cur.rstrip("\n") + ("\n\n" if cur.strip() else "") + section + "\n", encoding="utf-8")
        elif it["kind"] == "lines":
            text = (cur or "")
            if text and not text.endswith("\n"):
                text += "\n"
            dst.write_text(text + "\n".join(it["detail"]) + "\n", encoding="utf-8")
        done.append(it)
    return done


def write_runs_on(repo_root: Path, names: list[str]) -> list[dict]:
    """設定の runs_on と ci_single_job を、プラグインが入れるワークフロー（names）に書く。変えたものを返す。"""
    cfg = _config(repo_root)
    if cfg is None:
        raise SystemExit(f"{CONFIG_NAME} がありません。")
    changed = []
    for name in names:
        path = repo_root / WORKFLOWS / name
        text = _read(path)
        if text is None:
            continue
        new, notes = text, []
        value = runs_on_value(cfg, Path(name).stem)
        if value is not None and set_runs_on(new, value) != new:
            new = set_runs_on(new, value)
            notes.append(f"runs-on: {value}")
        types = link_types_value(cfg) if f"{WORKFLOWS}{name}" == LINK_YML else None
        if types is not None and keep_link_types(None, new, types) != new:
            new = keep_link_types(None, new, types)
            notes.append(f"types: {types}")
        if new != text:
            path.write_text(new, encoding="utf-8")
            changed.append({"file": f"{WORKFLOWS}{name}", "runs_on": value, "changes": notes})
    return changed


def record(repo_root: Path, up: dict) -> bool:
    """取り込んだ版を .testfirst-waterfall.json の upstream に書く（次の更新の基準になる）。"""
    path = repo_root / CONFIG_NAME
    if not path.exists():
        return False
    cfg = json.loads(path.read_text(encoding="utf-8"))
    cfg["upstream"] = {"repo": up["repo"], "ref": up["ref"], "commit": up["commit"], "version": up.get("version")}
    path.write_text(json.dumps(cfg, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return True


# ---------- 出力 ----------

def format_header(up: dict, warnings: list[str]) -> list[str]:
    out = [f"- 正本: {up['repo']} {up['ref']}（版 {up.get('version')}、コミット {up['commit'][:7]}）"]
    return out + [f"- ⚠ {w}" for w in warnings]


def format_status(up: dict, base: dict | None, warnings: list[str], items: list[dict], applied=None) -> str:
    out = format_header(up, warnings)
    out.insert(1, f"- 基準（前回取り込んだ版）: {base['ref']}（コミット {base['commit'][:7]}）" if base
               else "- 基準（前回取り込んだ版）: 記録なし（正本と違うファイルは、書き換えたかどうかを判定できない）")
    out.append("")
    if applied is not None:
        out.append(f"## 書き込んだもの（{len(applied)} 件）")
        out += [f"- {it['dst']}（{LABELS[it['status']]}）" for it in applied] or ["- なし"]
        out.append("")
        items = [it for it in items if it not in applied and it["status"] != "same"]
        out.append("## 残り（人の判断が必要）")
    else:
        same = sum(1 for it in items if it["status"] == "same")
        items = [it for it in items if it["status"] != "same"]
        out.append(f"## 状態（最新 {same} 件は省略）")
    if not items:
        return "\n".join(out + ["- なし", ""])
    out += ["", "| 状態 | ファイル | 補足 |", "|---|---|---|"]
    for it in items:
        note = "、".join(it["detail"]) if it["detail"] else ""
        if it["kind"] == "test-yml":
            note = ("追加後に、言語の準備とテストのコマンドを書き換える" if it["status"] == "missing"
                    else "言語の準備・テストのコマンド・runs-on は今のものを残す")
        if it["kind"] in ("workflow", "link-yml") and it["status"] != "missing":
            note = (note + " " if note else "") + "runs-on は設定の runs_on（なければ今のもの）"
        if it["kind"] == "link-yml" and it["status"] != "missing":
            note += "、types は設定の ci_single_job（なければ今のもの）"
        if it["kind"] == "section":
            note = (note + " " if note else "") + "testfirst-waterfall:begin〜end の節だけ"
        out.append(f"| {LABELS[it['status']]} | `{it['dst']}` | {note} |")
    review = [it for it in items if it["status"] in ("customized", "differs") and it["src_path"]]
    if review:
        out += ["", "差分の見方（要確認のもの）:"]
        out += [f"- diff -u {it['dst']} {it['src_path']}" for it in review]
    return "\n".join(out + [""])


# ---------- 実行 ----------

def _git_root() -> Path:
    res = subprocess.run(["git", "rev-parse", "--show-toplevel"], capture_output=True, text=True)
    if res.returncode != 0:
        raise SystemExit("git のリポジトリの中で実行してください。")
    return Path(res.stdout.strip())


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("ci", "runs-on"):
        ro = sub.add_parser(name, help="設定の runs_on と ci_single_job を、ワークフローに書く")
        ro.add_argument("--json", action="store_true")
    for name in ("fetch", "status", "apply"):
        p = sub.add_parser(name)
        p.add_argument("--repo")
        p.add_argument("--ref")
        p.add_argument("--json", action="store_true")
        if name != "fetch":
            p.add_argument("--codex", dest="codex", action="store_true", default=None)
            p.add_argument("--no-codex", dest="codex", action="store_false")
        if name == "apply":
            p.add_argument("--skip", action="append", default=[], help="書き込まないファイル（置き先のパス）")
    args = ap.parse_args(argv)

    repo_root = _git_root()
    if args.cmd in ("ci", "runs-on"):
        names = sorted(p.name for p in (PLUGIN_ROOT / ASSETS / WORKFLOWS).glob("*.yml"))
        changed = write_runs_on(repo_root, names)
        print(json.dumps(changed, ensure_ascii=False, indent=2) if args.json else
              "\n".join(f"- {c['file']}: {'、'.join(c['changes'])}" for c in changed) or "変更はありません。")
        return 0
    cfg = {}
    if (repo_root / CONFIG_NAME).exists():
        cfg = json.loads((repo_root / CONFIG_NAME).read_text(encoding="utf-8"))
    recorded = cfg.get("upstream") or {}
    repo = repo_slug(args.repo) or repo_slug(recorded.get("repo"))
    if not repo:
        try:
            repo = repo_slug(json.loads((PLUGIN_ROOT / ".claude-plugin" / "plugin.json")
                                        .read_text(encoding="utf-8")).get("repository"))
        except (OSError, ValueError):
            repo = None
    if not repo:
        print("正本のリポジトリが分かりません。--repo OWNER/NAME を指定してください。", file=sys.stderr)
        return 2
    try:
        up = load_upstream(repo, args.ref)
        warnings = warnings_for(up, plugin_version(PLUGIN_ROOT), marketplace_sources(Path.home()))
        if args.cmd == "fetch":
            r = dict(up, installed_version=plugin_version(PLUGIN_ROOT), warnings=warnings)
            print(json.dumps(r, ensure_ascii=False, indent=2) if args.json else
                  "\n".join(format_header(up, warnings) + [f"- インストール済みのプラグイン: {r['installed_version']}",
                                                            f"- 展開先: {up['root']}"]))
            return 0
        base = None
        if recorded.get("commit") and repo_slug(recorded.get("repo")) == repo:
            base = dict(recorded, root=str(download(repo, recorded["commit"])))
    except (RuntimeError, ValueError) as e:
        print(f"正本を取り込めませんでした: {e}", file=sys.stderr)
        return 1

    codex = args.codex if args.codex is not None else "codex" in cfg.get("agents", [])
    items = plan_sync(repo_root, Path(up["root"]), Path(base["root"]) if base else None, codex)
    applied = None
    if args.cmd == "apply":
        applied = apply_sync(repo_root, items, set(args.skip))
        record(repo_root, up)
    if args.json:
        print(json.dumps({"upstream": up, "base": base, "warnings": warnings, "items": items,
                          "applied": [it["dst"] for it in applied] if applied is not None else None},
                         ensure_ascii=False, indent=2))
    else:
        print(format_status(up, base, warnings, items, applied))
    return 0


if __name__ == "__main__":
    sys.exit(main())
