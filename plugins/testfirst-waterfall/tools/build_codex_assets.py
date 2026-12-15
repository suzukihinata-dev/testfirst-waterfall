#!/usr/bin/env python3
"""プラグインのスキルとフックから、Codex 用のリポジトリ資材を生成する。

生成先: skills/setup/assets/codex/
  .agents/skills/testfirst-<名前>/   Codex 用に書き換えたスキル（setup 以外）
  .codex/hooks/testfirst_guard.py     hooks/scripts/guard.py のコピー
  .codex/hooks/always-rules.md        context/always-rules.md のコピー

手で書いたもの（生成しない）:
  .codex/hooks.json, agents-md-section.md

使い方:
  python3 tools/build_codex_assets.py           # 生成する
  python3 tools/build_codex_assets.py --check   # 生成物が最新か確かめる（違えば exit 1）
"""
from __future__ import annotations

import re
import shutil
import sys
import tempfile
from filecmp import dircmp
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "skills" / "setup" / "assets" / "codex"
SKILLS = ["workflow", "new-milestone", "new-task", "start", "finish", "release", "plan", "triage", "achieve",
          "teambuilding", "makedecision"]
GENERATED_NOTE = "<!-- testfirst-waterfall プラグインから自動生成（tools/build_codex_assets.py）。直接編集しない。 -->"


def codex_name(name: str) -> str:
    return f"testfirst-{name}"


def _convert_commands(text: str) -> str:
    """/testfirst-waterfall:x を $testfirst-x に。setup は Codex にないので Claude Code のコマンドとして案内する。
    プラグイン内のスクリプトの場所（${CLAUDE_PLUGIN_ROOT}/skills/workflow/scripts/）は、リポジトリ内の Codex 用の場所に。"""
    text = text.replace('"${CLAUDE_PLUGIN_ROOT}/skills/workflow/scripts/',
                        '"$(git rev-parse --show-toplevel)/.agents/skills/testfirst-workflow/scripts/')
    text = re.sub(r"`?/testfirst-waterfall:setup`?", "Claude Code の `/testfirst-waterfall:setup`", text)
    return re.sub(r"/testfirst-waterfall:(?!setup)([a-z-]+)", r"$testfirst-\1", text)


def convert_skill_md(text: str) -> str:
    m = re.match(r"^---\n(.*?)\n---\n(.*)$", text, re.S)
    if not m:
        raise ValueError("frontmatter がありません")
    front, body = m.groups()
    name = re.search(r"^name:\s*(\S+)", front, re.M).group(1)
    desc = re.search(r"^description:.*?(?=^\w[\w-]*:|\Z)", front, re.M | re.S).group(0).rstrip()
    desc = convert_text(desc)
    new_front = f"---\nname: {codex_name(name)}\n{desc}\n---\n"

    body = _convert_commands(body)
    body = body.replace("`workflow` スキル", "`testfirst-workflow` スキル")
    body = body.replace("skills/workflow/references/", "../testfirst-workflow/references/")
    body = body.replace("skills/plan/assets/", "../testfirst-plan/assets/")
    body = re.sub(r"引数: `\$ARGUMENTS`[^\n]*", "引数: ユーザーの依頼文から読み取る。", body)
    body = body.replace("`$ARGUMENTS`", "ユーザーの依頼文")
    return f"{new_front}\n{GENERATED_NOTE}\n{body}"


def convert_text(text: str) -> str:
    text = _convert_commands(text)
    return text.replace("`workflow` スキル", "`testfirst-workflow` スキル")


def build(out: Path) -> None:
    skills_out = out / ".agents" / "skills"
    if skills_out.exists():
        shutil.rmtree(skills_out)
    for name in SKILLS:
        src = ROOT / "skills" / name
        dst = skills_out / codex_name(name)
        for f in sorted(src.rglob("*")):
            if f.is_dir() or "__pycache__" in f.parts:
                continue
            target = dst / f.relative_to(src)
            target.parent.mkdir(parents=True, exist_ok=True)
            if f.name == "SKILL.md":
                target.write_text(convert_skill_md(f.read_text(encoding="utf-8")), encoding="utf-8")
            elif f.suffix == ".md":
                target.write_text(convert_text(f.read_text(encoding="utf-8")), encoding="utf-8")
            else:
                shutil.copy2(f, target)
    hooks_out = out / ".codex" / "hooks"
    hooks_out.mkdir(parents=True, exist_ok=True)
    shutil.copy2(ROOT / "hooks" / "scripts" / "guard.py", hooks_out / "testfirst_guard.py")
    shutil.copy2(ROOT / "context" / "always-rules.md", hooks_out / "always-rules.md")


def differs(a: Path, b: Path) -> list[str]:
    diffs: list[str] = []

    def walk(d: dircmp, prefix: str = "") -> None:
        diffs.extend(prefix + x for x in d.left_only + d.right_only + d.diff_files)
        for sub, sd in d.subdirs.items():
            walk(sd, f"{prefix}{sub}/")

    walk(dircmp(a, b, ignore=["__pycache__"]))
    return diffs


def main() -> int:
    if "--check" in sys.argv:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_out = Path(tmp)
            for keep in (".codex/hooks.json", "agents-md-section.md"):
                if (OUT / keep).exists():
                    (tmp_out / keep).parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(OUT / keep, tmp_out / keep)
            build(tmp_out)
            d = differs(tmp_out, OUT) if OUT.exists() else ["(codex/ がない)"]
            if d:
                print("Codex 用の資材が古いです。python3 tools/build_codex_assets.py を実行してください:\n  " + "\n  ".join(d))
                return 1
            print("Codex 用の資材は最新です。")
            return 0
    build(OUT)
    print(f"wrote {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
