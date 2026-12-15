#!/usr/bin/env python3
"""エージェントのチーム（役割と連携）の定義を読み、割り当て・予約・承認を扱う。

チームの定義: <リポジトリ>/.testfirst-waterfall/teams/<名前>.json（teambuilding が作る）

サブコマンド:
  presets                               用意している雛形の一覧
  init <名前> --preset <雛形> [--out <パス>] [--force]
                                        雛形からチームの定義を書く（書いたあと validate する）
  list                                  リポジトリのチームの一覧
  validate [<名前またはパス>...]         定義を検査する（省略するとすべて。問題があれば exit 1）
  show <名前>                           役割・メンバー・連携の図を表示する
  brief <名前> <メンバー> [--issue N] [--pr N] [--milestone M]
                                        メンバー（サブエージェント・独立したセッション）に渡す指示書
  resolve [--issue N] [--milestone M]   受け持つチーム（Issue のラベル team:<名前> ＞ Milestone の説明の「チーム」）
  assign <名前> (--milestone M | --issue N) [--clear]
                                        チームを割り当てる（Milestone は説明の「## チーム」、Issue はラベル team:<名前>）
  claim <Issue> --team T --member M     Issue を予約する（コメントの印。先に書いた方が勝つ。負けたら exit 1）
  release <Issue> --team T --member M [--force]
                                        予約を外す（--force はリーダーが止まったメンバーの予約を外すとき）
  verdict <PR> --team T --member M (--approve | --changes) [--body-file F]
                                        レビュー・承認の結果を PR のコメントに記録する（今の head のコミットに対して）
  approvals <PR> [--team T]             レビュアーとリーダーの承認がそろったか（そろわなければ exit 1）
  queue <名前> <メンバー>                そのメンバーの受け持ち（直す PR・レビューする PR・承認してマージする PR）

  共通オプション: --json（機械向けの出力）

GitHub は gh CLI で読み書きする。書くのは assign・claim・release・verdict だけ。
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

PHASES = ["REQ", "BD", "DD", "IMP", "ST"]
KINDS = ("leader", "worker", "reviewer")
APPROVALS = ("team", "human")
AGENTS = ("claude-code", "codex", "any")
NAME_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,39}$")
TEAMS_DIR = Path(".testfirst-waterfall") / "teams"
TEAM_LABEL = "team:"
REVIEW_LABEL = "team-review"       # チームのレビューを待つ PR
APPROVED_LABEL = "team-approved"   # レビュアーとリーダーの承認でマージした PR

MARK_RE = re.compile(r"<!--\s*testfirst-team:(claim|release|verdict)\s+([^>]*?)\s*-->")
AUTHOR_RE = re.compile(r"^>\s*チーム:\s*([a-z0-9-]+)\s*/\s*担当:\s*([a-z0-9-]+)", re.M)
IS_CODEX = ".agents" in Path(__file__).resolve().parts

PRESETS: dict[str, dict] = {
    "standard": {
        "description": "設計1・実装2・レビュー1。要件から実装まで、レビュアーとリーダーの承認でマージする",
        "approval": "team", "max_parallel": 3, "review_rounds": 2,
        "roles": {
            "leader": {"kind": "leader", "count": 1},
            "designer": {"kind": "worker", "count": 1, "phases": ["REQ", "BD", "DD"], "review_by": "reviewer"},
            "implementer": {"kind": "worker", "count": 2, "phases": ["IMP", "ST"], "review_by": "reviewer"},
            "reviewer": {"kind": "reviewer", "count": 1},
        },
    },
    "small": {
        "description": "開発1・レビュー1。直列に進め、別のエージェントのレビューを通してマージする",
        "approval": "team", "max_parallel": 1, "review_rounds": 2,
        "roles": {
            "leader": {"kind": "leader", "count": 1},
            "developer": {"kind": "worker", "count": 1, "phases": PHASES, "review_by": "reviewer"},
            "reviewer": {"kind": "reviewer", "count": 1},
        },
    },
    "design": {
        "description": "設計2・レビュー1。要件定義〜詳細設計の目標向け",
        "approval": "team", "max_parallel": 2, "review_rounds": 2,
        "roles": {
            "leader": {"kind": "leader", "count": 1},
            "designer": {"kind": "worker", "count": 2, "phases": ["REQ", "BD", "DD"], "review_by": "reviewer"},
            "reviewer": {"kind": "reviewer", "count": 1},
        },
    },
    "impl": {
        "description": "実装3・レビュー2。詳細設計が済んだ実装の目標向け",
        "approval": "team", "max_parallel": 3, "review_rounds": 2,
        "roles": {
            "leader": {"kind": "leader", "count": 1},
            "implementer": {"kind": "worker", "count": 3, "phases": ["IMP", "ST"], "review_by": "reviewer"},
            "reviewer": {"kind": "reviewer", "count": 2},
        },
    },
}


# ---------- 定義 ----------

def members(team: dict) -> list[dict]:
    """メンバーの一覧。人数が1なら役割名、2以上なら <役割>-<番号>。"""
    out = []
    for role, spec in (team.get("roles") or {}).items():
        n = spec.get("count", 1) if isinstance(spec, dict) else 1
        n = n if isinstance(n, int) and n >= 1 else 1
        for k in range(1, n + 1):
            out.append({"name": role if n == 1 else f"{role}-{k}", "role": role,
                        "kind": spec.get("kind") if isinstance(spec, dict) else None})
    return out


def member_info(team: dict, member: str) -> dict | None:
    return next((m for m in members(team) if m["name"] == member), None)


def roles_of_kind(team: dict, kind: str) -> list[str]:
    return [r for r, s in (team.get("roles") or {}).items() if isinstance(s, dict) and s.get("kind") == kind]


def leader_of(team: dict) -> str | None:
    """リーダーのメンバー名（役割名と同じ。リーダーは1人）。"""
    roles = roles_of_kind(team, "leader")
    return roles[0] if roles else None


def route(team: dict, phase: str | None) -> str | None:
    """工程を受け持つ作業の役割。受け持つ役割がなければリーダー（自分で行う）。"""
    for role in roles_of_kind(team, "worker"):
        if phase in (team["roles"][role].get("phases") or []):
            return role
    return leader_of(team)


def reviewer_role_for(team: dict, worker_role: str | None) -> str | None:
    """作業の役割の PR をレビューする役割（review_by。省略時、レビュアーの役割が1つならそれ）。"""
    spec = (team.get("roles") or {}).get(worker_role or "", {})
    if spec.get("review_by"):
        return spec["review_by"]
    reviewers = roles_of_kind(team, "reviewer")
    return reviewers[0] if len(reviewers) == 1 else None


def covered_phases(team: dict) -> list[str]:
    got = set()
    for role in roles_of_kind(team, "worker"):
        got.update(team["roles"][role].get("phases") or [])
    return [p for p in PHASES if p in got]


def validate(team: dict, file_stem: str | None = None,
             ci_runners: int | None = None) -> tuple[list[str], list[str]]:
    """(エラー, 警告)。エラーがあればこの定義では動かさない。ci_runners は設定の CI の runner の台数。"""
    errors: list[str] = []
    warnings: list[str] = []
    if not isinstance(team, dict):
        return ["チームの定義が JSON のオブジェクトではありません。"], []
    name = team.get("name")
    if not isinstance(name, str) or not NAME_RE.match(name):
        errors.append(f"name `{name}` は英小文字・数字・ハイフン（40字以内）で書きます。")
    elif file_stem and name != file_stem:
        errors.append(f"name `{name}` がファイル名 `{file_stem}.json` と違います。")
    if team.get("approval", "team") not in APPROVALS:
        errors.append(f"approval は {' / '.join(APPROVALS)} のどれかです（`{team.get('approval')}`）。")
    for key, default in (("max_parallel", 1), ("review_rounds", 2)):
        v = team.get(key, default)
        if not isinstance(v, int) or isinstance(v, bool) or v < 1:
            errors.append(f"{key} は1以上の整数です（`{v}`）。")
    roles = team.get("roles")
    if not isinstance(roles, dict) or not roles:
        return errors + ["roles（役割）がありません。"], warnings

    for role, spec in roles.items():
        if not NAME_RE.match(role):
            errors.append(f"役割名 `{role}` は英小文字・数字・ハイフンで書きます。")
        if not isinstance(spec, dict):
            errors.append(f"役割 `{role}` の定義がオブジェクトではありません。")
            continue
        kind = spec.get("kind")
        if kind not in KINDS:
            errors.append(f"役割 `{role}` の kind は {' / '.join(KINDS)} のどれかです（`{kind}`）。")
        count = spec.get("count", 1)
        if not isinstance(count, int) or isinstance(count, bool) or count < 1:
            errors.append(f"役割 `{role}` の count は1以上の整数です（`{count}`）。")
        if spec.get("agent", "any") not in AGENTS:
            errors.append(f"役割 `{role}` の agent は {' / '.join(AGENTS)} のどれかです（`{spec.get('agent')}`）。")
        for key in ("model", "instructions"):
            if key in spec and not isinstance(spec[key], str):
                errors.append(f"役割 `{role}` の {key} は文字列です。")
        if kind == "worker":
            phases = spec.get("phases")
            if not isinstance(phases, list) or not phases or any(p not in PHASES for p in phases):
                errors.append(f"役割 `{role}` の phases は {', '.join(PHASES)} から選んだ一覧です（`{phases}`）。")
            rb = spec.get("review_by")
            if rb is not None and (rb not in roles or (roles.get(rb) or {}).get("kind") != "reviewer"):
                errors.append(f"役割 `{role}` の review_by `{rb}` は、kind が reviewer の役割ではありません。")
        elif "phases" in spec:
            warnings.append(f"役割 `{role}`（{kind}）の phases は使われません（工程を受け持つのは worker だけ）。")

    leaders = roles_of_kind(team, "leader")
    if len(leaders) != 1:
        errors.append(f"kind が leader の役割はちょうど1つ必要です（{len(leaders)} 個）。")
    elif roles[leaders[0]].get("count", 1) != 1:
        errors.append(f"リーダー `{leaders[0]}` の count は 1 です（マージと承認を1か所にまとめるため）。")

    owner: dict[str, str] = {}
    for role in roles_of_kind(team, "worker"):
        for p in roles[role].get("phases") or []:
            if p in owner and p in PHASES:
                errors.append(f"工程 {p} を `{owner[p]}` と `{role}` の両方が受け持っています（1つにします）。")
            owner.setdefault(p, role)
    if not roles_of_kind(team, "worker"):
        warnings.append("kind が worker の役割がありません。すべての Issue をリーダーが自分で進めます。")
    missing = [p for p in PHASES if p not in owner]
    if missing and roles_of_kind(team, "worker"):
        warnings.append(f"工程 {'・'.join(missing)} を受け持つ役割がありません。その Issue はリーダーが自分で進めます。")

    reviewers = roles_of_kind(team, "reviewer")
    if team.get("approval", "team") == "team":
        if not reviewers:
            errors.append("approval が team のときは、kind が reviewer の役割が必要です"
                          "（レビュアーとリーダーの承認で、人の承認を待たずにマージするため）。")
        for role in roles_of_kind(team, "worker"):
            if not reviewer_role_for(team, role) and reviewers:
                errors.append(f"役割 `{role}` の review_by がありません（レビュアーの役割が複数あるときは指定します）。")

    names = [m["name"] for m in members(team)]
    dup = sorted({n for n in names if names.count(n) > 1})
    if dup:
        errors.append(f"メンバー名が重なっています: {', '.join(dup)}（役割名を変えます）。")
    workers = sum(1 for m in members(team) if m["kind"] == "worker")
    mp = team.get("max_parallel", 1)
    if isinstance(mp, int) and workers and mp > workers:
        warnings.append(f"max_parallel（{mp}）が作業のメンバーの数（{workers}）より多いので、{workers} 件までしか並びません。")
    if isinstance(mp, int) and isinstance(ci_runners, int) and ci_runners >= 1 and mp > ci_runners:
        warnings.append(f"max_parallel（{mp}）が CI の runner の台数（{ci_runners}、設定の ci_runners）より多いので、"
                        f"並べた PR の CI は順に流れ、待ちが伸びます（{ci_runners} 程度にするか、runner を増やします）。")
    return errors, warnings


def ci_runners(root: Path | None = None) -> int | None:
    """設定（.testfirst-waterfall.json）の ci_runners。なければ None。"""
    try:
        cfg = json.loads(((root or git_root()) / ".testfirst-waterfall.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    v = cfg.get("ci_runners")
    return v if isinstance(v, int) and not isinstance(v, bool) else None


def from_preset(name: str, preset: str) -> dict:
    if preset not in PRESETS:
        raise KeyError(f"雛形 `{preset}` はありません（{', '.join(PRESETS)}）。")
    return {"name": name, **json.loads(json.dumps(PRESETS[preset]))}


# ---------- 割り当て ----------

def _labels(obj: dict) -> list[str]:
    return [(x["name"] if isinstance(x, dict) else x) for x in obj.get("labels", [])]


def team_label_of(issue: dict) -> str | None:
    for lbl in _labels(issue):
        if lbl.startswith(TEAM_LABEL) and lbl[len(TEAM_LABEL):]:
            return lbl[len(TEAM_LABEL):]
    return None


TEAM_SECTION_RE = re.compile(r"^(#+)\s*チーム\s*$", re.M)


def team_of_milestone(ms: dict | None) -> str | None:
    """Milestone の説明の「## チーム」の最初の項目。"""
    desc = re.sub(r"<!--.*?-->", "", (ms or {}).get("description") or "", flags=re.S)
    m = TEAM_SECTION_RE.search(desc)
    if not m:
        return None
    rest = desc[m.end():]
    end = re.search(rf"^#{{1,{len(m.group(1))}}}\s", rest, re.M)
    for line in (rest[:end.start()] if end else rest).splitlines():
        s = line.strip().lstrip("-*").strip().strip("`")
        if s:
            return s.split()[0]
    return None


def team_for(issue: dict | None, milestone: dict | None) -> tuple[str | None, str]:
    """(チーム名, 根拠)。Issue のラベルが Milestone より優先。"""
    t = team_label_of(issue or {})
    if t:
        return t, "Issue のラベル"
    t = team_of_milestone(milestone)
    if t:
        return t, "Milestone の説明の「チーム」"
    return None, "チームの割り当てなし（ひとりで進める）"


def set_team_section(desc: str, team: str | None) -> str:
    """Milestone の説明の「## チーム」を書き換える（なければ末尾に足す。None なら消す）。"""
    desc = desc or ""
    m = TEAM_SECTION_RE.search(desc)
    block = (f"## チーム\n<!-- achieve / plan の --assign が書く。.testfirst-waterfall/teams/<名前>.json。"
             f"Issue のラベル team:<名前> が優先 -->\n- {team}\n") if team else ""
    if m:
        rest = desc[m.end():]
        end = re.search(rf"^#{{1,{len(m.group(1))}}}\s", rest, re.M)
        tail = rest[end.start():] if end else ""
        head = desc[:m.start()]
        return (head + block + ("\n" + tail if tail and block else tail)).rstrip() + "\n"
    if not team:
        return desc
    return (desc.rstrip() + "\n\n" if desc.strip() else "") + block


# ---------- 予約（claim）と承認（verdict） ----------

def _attrs(text: str) -> dict[str, str]:
    return dict(kv.split("=", 1) for kv in text.split() if "=" in kv)


def marks(comments: list[dict]) -> list[dict]:
    """コメントの印を、コメントの順（id の昇順）に。"""
    out = []
    for c in sorted(comments, key=lambda x: x.get("id", 0)):
        for kind, attrs in MARK_RE.findall(c.get("body") or ""):
            out.append({"type": kind, "id": c.get("id"), **_attrs(attrs)})
    return out


def owner_from_comments(comments: list[dict]) -> dict | None:
    """予約しているメンバー（{"team", "member", "id"}）。予約のない間に書かれた最初の claim が勝つ。"""
    owner = None
    for mk in marks(comments):
        if mk["type"] == "claim" and owner is None:
            owner = {"team": mk.get("team"), "member": mk.get("member"), "id": mk["id"]}
        elif mk["type"] == "release" and owner and mk.get("member") == owner["member"]:
            owner = None
    return owner


def claim_body(team: str, member: str) -> str:
    return f"<!-- testfirst-team:claim team={team} member={member} -->\n🤖 チーム `{team}` の `{member}` が着手します。"


def release_body(team: str, member: str, by: str) -> str:
    return (f"<!-- testfirst-team:release team={team} member={member} by={by} -->\n"
            f"🤖 チーム `{team}` の `{member}` の予約を外しました" + ("。" if by == member else f"（`{by}` が外した）。"))


def verdict_body(team: str, member: str, role: str, kind: str, verdict: str, sha: str, note: str) -> str:
    head = "承認" if verdict == "approve" else "修正の依頼"
    who = "リーダー" if kind == "leader" else "レビュアー"
    return (f"<!-- testfirst-team:verdict team={team} member={member} role={role} kind={kind} "
            f"verdict={verdict} sha={sha} -->\n### 🤖 {who} `{member}` の{head}（{sha[:7]}）\n\n{note.strip()}\n")


def author_of(pr: dict) -> tuple[str | None, str | None]:
    m = AUTHOR_RE.search(pr.get("body") or "")
    return (m.group(1), m.group(2)) if m else (None, None)


def approval_status(team: dict, pr: dict, comments: list[dict]) -> dict:
    """PR の今の head に対する、レビュアーとリーダーの承認の状況。

    approved: 作者でないレビュアー（作者の役割の review_by）の最新の判定が承認で、修正の依頼が残っておらず、
              そのあとにリーダーが承認している。
    rounds:   これまでにレビュアーが修正を依頼した回数（コミットごとに数える）。
    """
    _, author = author_of(pr)
    sha = pr.get("headRefOid") or ""
    info = member_info(team, author) if author else None
    want = reviewer_role_for(team, info["role"] if info else None)
    leader = leader_of(team)
    verdicts = [mk for mk in marks(comments) if mk["type"] == "verdict" and mk.get("team") == team.get("name")]
    latest_rev: dict[str, dict] = {}
    latest_lead = None
    changes_shas = set()
    for v in verdicts:
        if v.get("kind") == "reviewer":
            if v.get("verdict") == "changes":
                changes_shas.add(v.get("sha"))
            if v.get("sha") == sha and v.get("member") != author and (want is None or v.get("role") == want):
                latest_rev[v["member"]] = v
        elif v.get("kind") == "leader" and v.get("member") == leader and v.get("sha") == sha:
            latest_lead = v
    rev_ok = bool(latest_rev) and all(v["verdict"] == "approve" for v in latest_rev.values())
    changes = any(v["verdict"] == "changes" for v in latest_rev.values())
    last_rev_id = max((v["id"] for v in latest_rev.values()), default=0)
    lead_ok = bool(latest_lead and latest_lead["verdict"] == "approve" and latest_lead["id"] > last_rev_id)
    missing = []
    if not author:
        missing.append("PR の本文に `> チーム: <名前> / 担当: <メンバー>` がない")
    elif not info:
        missing.append(f"担当 `{author}` がチームのメンバーにいない")
    if not rev_ok:
        missing.append("修正の依頼が残っている" if changes else f"レビュアー（{want or '?'}）の承認がない（今の head {sha[:7]}）")
    if not lead_ok:
        missing.append(f"リーダー（{leader}）の承認がない（レビュアーの承認のあと、今の head {sha[:7]}）")
    return {"pr": pr.get("number"), "sha": sha, "author": author, "author_role": info["role"] if info else None,
            "reviewer_role": want, "reviewer_ok": rev_ok, "changes_requested": changes,
            "leader_ok": lead_ok, "rounds": len(changes_shas),
            "approved": bool(info) and rev_ok and lead_ok, "approval": team.get("approval", "team"),
            "missing": [] if (info and rev_ok and lead_ok) else missing}


def queue_for(team: dict, member: str, prs: list[dict], comments_of: dict[int, list[dict]]) -> dict:
    """メンバーの受け持ち。prs はチームのレビュー待ち（ラベル team-review）の Open な PR。"""
    info = member_info(team, member)
    if not info:
        raise KeyError(f"`{member}` はチーム `{team.get('name')}` のメンバーではありません"
                       f"（{', '.join(m['name'] for m in members(team))}）。")
    fix, review, approve, escalate = [], [], [], []
    rounds_max = team.get("review_rounds", 2)
    for pr in prs:
        t, author = author_of(pr)
        if t and t != team.get("name"):
            continue
        cm = comments_of.get(pr["number"], [])
        st = approval_status(team, pr, cm)
        holder = owner_from_comments(cm)   # レビュアーは PR を予約してからレビューする（重ねて見ない）
        row = {"pr": pr["number"], "title": pr.get("title", ""), "author": author, "url": pr.get("url"),
               "rounds": st["rounds"], "missing": st["missing"], "reviewer": (holder or {}).get("member")}
        if info["kind"] == "worker" and author == member and st["changes_requested"]:
            fix.append(row)
        elif info["kind"] == "reviewer" and author != member and not pr.get("isDraft") \
                and st["reviewer_role"] in (None, info["role"]) and not st["reviewer_ok"] \
                and not st["changes_requested"] and (holder is None or holder["member"] == member):
            review.append(row)
        elif info["kind"] == "leader":
            if st["reviewer_ok"] and not st["leader_ok"]:
                approve.append(row)
            elif st["changes_requested"] and st["rounds"] >= rounds_max:
                escalate.append(row)
    return {"team": team.get("name"), "member": member, "role": info["role"], "kind": info["kind"],
            "fix": fix, "review": review, "approve": approve, "escalate": escalate}


# ---------- 指示書（brief） ----------

def _cmd(name: str) -> str:
    return f"$testfirst-{name}" if IS_CODEX else f"/testfirst-waterfall:{name}"


def _skill(name: str) -> str:
    return f"testfirst-{name}" if IS_CODEX else name


def _script() -> str:
    return f'python3 "{Path(__file__).resolve()}"'


def brief(team: dict, member: str, issue: int | None = None, pr: int | None = None,
          milestone: str | None = None, repo_root: str | None = None) -> str:
    info = member_info(team, member)
    if not info:
        raise KeyError(f"`{member}` はチーム `{team.get('name')}` のメンバーではありません"
                       f"（{', '.join(m['name'] for m in members(team))}）。")
    t = team["name"]
    spec = team["roles"][info["role"]]
    leader = leader_of(team)
    root = repo_root or "<リポジトリ>"
    wt = f"{Path(root).parent}/{Path(root).name}-{member}" if repo_root else f"../<リポジトリ名>-{member}"
    sc = _script()
    out = [f"# チーム `{t}` のメンバー `{member}`（役割 `{info['role']}`・{info['kind']}）への指示書", ""]
    if team.get("description"):
        out += [f"チームの方針：{team['description']}", ""]
    out += [
        "## 共通のルール",
        f"- リポジトリ：`{root}`。手順とルールは `{_skill('workflow')}` スキル（`DEVELOPMENT_RULES.md`）に従う。フックにブロックされたら回避しない。",
        f"- 作業ツリーは自分専用にする。ほかのメンバーと同じ作業ツリーでブランチを切り替えない。"
        f"サブエージェントとして worktree で起動されたならそのまま使う。そうでなければ "
        f"`git -C {root} worktree add --detach {wt} origin/develop` を作り、その中で作業する。",
        "- マージ、Milestone の説明の編集、まとめレビューの Issue の編集は、リーダーだけが行う。",
        f"- 自分が予約していない Issue に手を付けない（予約は `{sc} claim`）。",
        "- 作業の終わりに、リーダーへの報告として、次を最後のメッセージに書く：Issue・PR の番号、ゲートの確認結果、"
        "置いた仮定、起票した Issue、止まった理由（あれば）。",
    ]
    if info["kind"] == "worker":
        phases = "・".join(spec.get("phases") or [])
        out += ["", "## あなたの仕事（作業）",
                f"- 受け持つ工程：{phases}。Issue は1件ずつ、1つのブランチと1つの PR で進める。"]
        if issue:
            out += [f"- 担当する Issue：#{issue}（リーダーが予約済み。予約の確認："
                    f"`{sc} claim {issue} --team {t} --member {member}` が exit 0 なら自分のもの）。"]
        out += [
            f"1. `{_cmd('start')} {issue or '<番号>'} --as {member}` の手順で着手する（予約、担当、ブランチ）。",
            f"2. `{_skill('workflow')}` スキルの `references/phases.md` の、その工程の作業を行う（IMP は `references/tdd-loop.md` の Canon TDD）。",
            "   - 小さい判断は、いちばん妥当な読み方で進め、PR の本文の `## 仮定（まとめレビューで確認）` に書く。",
            "   - 重い判断（範囲や方針が変わる、下流の多くの Issue の前提になる）は、ラベル `decision` の Issue を起票し、"
            "この Issue の blocked by に登録して止まり、リーダーに報告する。",
            f"3. `{_cmd('finish')} --as {member}` の手順でゲートを確かめ、PR を作る。本文に "
            f"`> チーム: {t} / 担当: {member}` を入れ、ラベル `{REVIEW_LABEL}` を付ける。マージはしない。",
            "4. CI が失敗したら直して push する。2回直しても通らなければ止まって報告する。",
            f"5. レビュアーから修正の依頼が来たら（`{sc} queue {t} {member}` の「直す PR」）、同じブランチで直して push し、"
            "PR に何を直したかをコメントする。develop と衝突したら、feature ブランチで `git merge origin/develop` して直す（rebase しない）。",
        ]
    elif info["kind"] == "reviewer":
        out += ["", "## あなたの仕事（レビュー）",
                "- 作者とは別の目で確かめる。作者の説明や PR の本文の結論をそのまま信じず、Issue・設計書・差分・テストの実行結果から判断する。",
                "- コードや設計書を直さない（修正は作者が行う）。マージしない。"]
        if pr:
            out += [f"- レビューする PR：#{pr}"]
        out += [
            f"0. PR を予約する：`{sc} claim {pr or '<PR>'} --team {t} --member {member}`（exit 1 ならほかのレビュアーが見ているので、次の PR へ）。",
            f"1. `gh pr view {pr or '<PR>'}` と、閉じる Issue、その親の設計書を読む。差分は `gh pr diff {pr or '<PR>'}`。",
            f"2. 自分の作業ツリーで `gh pr checkout {pr or '<PR>'}` し、`.testfirst-waterfall.json` の `test_command` を実行する。",
            f"3. `{_skill('workflow')}` スキルの `references/review.md` の「チームのレビュー」の観点で確かめる"
            "（工程のゲート、設計書との整合、テストの質、仮定の妥当さ、範囲の外の変更がないか）。",
            f"4. 結果を記録する：問題がなければ `{sc} verdict {pr or '<PR>'} --team {t} --member {member} --approve --body-file <メモ>`、"
            f"直してほしい点があれば `--changes`（直す点を具体的に、ファイルと行で）。",
            "5. 判断に迷う点（設計の方針そのもの、範囲の外）は修正の依頼にせず、メモに「リーダーへ」として書く。",
        ]
    else:
        out += ["", "## あなたの仕事（リーダー）",
                f"- `{_cmd('achieve')} {milestone or '<Milestone>'} --assign {t}` の「チームで進める」の手順に従う。",
                "- 着手できる Issue を、工程を受け持つ役割のメンバーに予約して割り当てる。受け持つ役割がない工程は自分で進める。",
                f"- レビュアーの承認のあと、機械のゲート（CI・分け直し・Draft でない）と目標の範囲を確かめ、"
                f"`{sc} verdict <PR> --team {t} --member {leader} --approve` で承認し、"
                f"`{sc} approvals <PR>` が通ったらマージする。",
                "- Milestone の説明・まとめレビュー・マージは、あなただけが行う（同時に書き換えないため）。"]
    if spec.get("instructions"):
        out += ["", "## この役割への追加の指示", spec["instructions"].strip()]
    return "\n".join(out) + "\n"


def show(team: dict) -> str:
    t = team["name"]
    leader = leader_of(team)
    out = [f"# チーム `{t}`", ""]
    if team.get("description"):
        out += [team["description"], ""]
    mode = team.get("approval", "team")
    out.append("- 承認：" + ("`team`（レビュアーとリーダーが承認した PR は、人の承認を待たずにマージする）" if mode == "team"
                          else "`human`（AI のレビューのあともまとめレビューで人が確かめる）"))
    out.append(f"- 同時に進める Issue：最大 {team.get('max_parallel', 1)} 件、レビューの往復：最大 {team.get('review_rounds', 2)} 回")
    out += ["", "## 役割", "", "| 役割 | 種類 | メンバー | 受け持つ工程 | レビューする役割 | エージェント | モデル |",
            "|---|---|---|---|---|---|---|"]
    for role, spec in team["roles"].items():
        ms = ", ".join(m["name"] for m in members(team) if m["role"] == role)
        phases = "・".join(spec.get("phases") or []) if spec.get("kind") == "worker" else "―"
        rb = reviewer_role_for(team, role) if spec.get("kind") == "worker" else "―"
        out.append(f"| {role} | {spec.get('kind')} | {ms} | {phases} | {rb or '（なし）'} | "
                   f"{spec.get('agent', 'any')} | {spec.get('model', '既定')} |")
    out += ["", "## 連携", "", "```mermaid", "flowchart LR", f"  L[\"{leader}（リーダー）\"]"]
    shown: set[str] = set()
    for role in roles_of_kind(team, "worker"):
        out.append(f"  L -->|予約して割り当て| {role}[\"{role}\"]")
        rv = reviewer_role_for(team, role)
        if rv:
            out.append(f"  {role} -->|PR・{REVIEW_LABEL}| " + (rv if rv in shown else f"{rv}[\"{rv}\"]"))
            out.append(f"  {rv} -.->|修正の依頼| {role}")
            if rv not in shown:
                out.append(f"  {rv} -->|承認| L")
            shown.add(rv)
        else:
            out.append(f"  {role} -->|PR| L")
    out.append("  L -->|承認してマージ| D[(develop)]")
    if mode == "human":
        out.append("  D -.-> H[\"まとめレビュー（人）\"]")
    out.append("```")
    missing = [p for p in PHASES if p not in covered_phases(team)]
    if missing and roles_of_kind(team, "worker"):
        out += ["", f"受け持つ役割のない工程（リーダーが自分で進める）：{'・'.join(missing)}"]
    return "\n".join(out) + "\n"


# ---------- GitHub とファイル ----------

def _gh(*args: str, stdin: str | None = None) -> str:
    res = subprocess.run(["gh", *args], capture_output=True, text=True, input=stdin)
    if res.returncode != 0:
        raise RuntimeError(res.stderr.strip() or f"gh {' '.join(args)} が失敗しました")
    return res.stdout


def _json_stream(text: str) -> list:
    dec, pos, items = json.JSONDecoder(), 0, []
    while True:
        while pos < len(text) and text[pos].isspace():
            pos += 1
        if pos >= len(text):
            return items
        obj, pos = dec.raw_decode(text, pos)
        items.extend(obj if isinstance(obj, list) else [obj])


def git_root() -> Path:
    res = subprocess.run(["git", "rev-parse", "--show-toplevel"], capture_output=True, text=True)
    return Path(res.stdout.strip() or ".")


def team_path(name_or_path: str, root: Path | None = None) -> Path:
    p = Path(name_or_path)
    if p.suffix == ".json" or "/" in name_or_path:
        return p
    return (root or git_root()) / TEAMS_DIR / f"{name_or_path}.json"


def load_team(name_or_path: str, root: Path | None = None) -> dict:
    p = team_path(name_or_path, root)
    if not p.exists():
        raise FileNotFoundError(f"チーム `{name_or_path}` の定義がありません（{p}）。"
                                f"`{_cmd('teambuilding')} {name_or_path}` で作ります。")
    return json.loads(p.read_text(encoding="utf-8"))


def load_valid_team(name: str) -> dict:
    team = load_team(name)
    errors, _ = validate(team, team_path(name).stem)
    if errors:
        raise ValueError(f"チーム `{name}` の定義に問題があります:\n- " + "\n- ".join(errors))
    return team


def _repo() -> str:
    return _gh("repo", "view", "--json", "nameWithOwner", "--jq", ".nameWithOwner").strip()


def comments(repo: str, number: int) -> list[dict]:
    return _json_stream(_gh("api", "--paginate", f"repos/{repo}/issues/{number}/comments?per_page=100"))


def post_comment(repo: str, number: int, body: str) -> dict:
    return json.loads(_gh("api", "-X", "POST", f"repos/{repo}/issues/{number}/comments", "-F", "body=@-", stdin=body))


def pr_view(number: int) -> dict:
    return json.loads(_gh("pr", "view", str(number), "--json", "number,title,body,headRefOid,isDraft,url,labels,state"))


def resolve_milestone(spec: str, milestones: list[dict]) -> dict:
    spec = spec.strip()
    m = re.search(r"/milestone/(\d+)", spec) or re.fullmatch(r"#?(\d+)", spec)
    for ms in milestones:
        if (m and ms.get("number") == int(m.group(1))) or ms.get("title") == spec:
            return ms
    raise KeyError(f"Milestone `{spec}` が見つかりません。")


def _milestones(repo: str) -> list[dict]:
    return _json_stream(_gh("api", "--paginate", f"repos/{repo}/milestones?state=all&per_page=100"))


# ---------- コマンド ----------

def _print(obj, text: str, as_json: bool) -> None:
    print(json.dumps(obj, ensure_ascii=False, indent=2) if as_json else text.rstrip())


def cmd_validate(targets: list[str], as_json: bool) -> int:
    root = git_root()
    if not targets:
        targets = sorted(str(p) for p in (root / TEAMS_DIR).glob("*.json"))
        if not targets:
            print(f"チームの定義がありません（{TEAMS_DIR}/）。")
            return 0
    results, bad = [], False
    for t in targets:
        p = team_path(t, root)
        try:
            team = json.loads(p.read_text(encoding="utf-8"))
            errors, warnings = validate(team, p.stem, ci_runners(root))
        except (OSError, json.JSONDecodeError) as e:
            errors, warnings = [f"読めません: {e}"], []
        bad |= bool(errors)
        results.append({"path": str(p), "errors": errors, "warnings": warnings})
    lines = []
    for r in results:
        lines.append(f"## {r['path']}：{'問題あり' if r['errors'] else 'OK'}")
        lines += [f"- ✗ {e}" for e in r["errors"]] + [f"- ⚠ {w}" for w in r["warnings"]]
    _print(results, "\n".join(lines), as_json)
    return 1 if bad else 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--json", action="store_true", help="機械向けの出力")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("presets", parents=[common])
    p = sub.add_parser("init", parents=[common])
    p.add_argument("name")
    p.add_argument("--preset", default="standard")
    p.add_argument("--out")
    p.add_argument("--force", action="store_true")
    sub.add_parser("list", parents=[common])
    p = sub.add_parser("validate", parents=[common])
    p.add_argument("targets", nargs="*")
    p = sub.add_parser("show", parents=[common])
    p.add_argument("name")
    p = sub.add_parser("brief", parents=[common])
    p.add_argument("name")
    p.add_argument("member")
    p.add_argument("--issue", type=lambda x: int(x.lstrip("#")))
    p.add_argument("--pr", type=lambda x: int(x.lstrip("#")))
    p.add_argument("--milestone")
    p = sub.add_parser("resolve", parents=[common])
    p.add_argument("--issue", type=lambda x: int(x.lstrip("#")))
    p.add_argument("--milestone")
    p = sub.add_parser("assign", parents=[common])
    p.add_argument("name", nargs="?")
    p.add_argument("--milestone")
    p.add_argument("--issue", type=lambda x: int(x.lstrip("#")))
    p.add_argument("--clear", action="store_true")
    for name in ("claim", "release"):
        p = sub.add_parser(name, parents=[common])
        p.add_argument("issue", type=lambda x: int(x.lstrip("#")))
        p.add_argument("--team", required=True)
        p.add_argument("--member", required=True)
        if name == "release":
            p.add_argument("--force", action="store_true")
            p.add_argument("--by")
    p = sub.add_parser("verdict", parents=[common])
    p.add_argument("pr", type=lambda x: int(x.lstrip("#")))
    p.add_argument("--team", required=True)
    p.add_argument("--member", required=True)
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--approve", action="store_true")
    g.add_argument("--changes", action="store_true")
    p.add_argument("--body-file")
    p = sub.add_parser("approvals", parents=[common])
    p.add_argument("pr", type=lambda x: int(x.lstrip("#")))
    p.add_argument("--team")
    p = sub.add_parser("queue", parents=[common])
    p.add_argument("name")
    p.add_argument("member")
    a = ap.parse_args(argv)

    try:
        return _run(a)
    except (KeyError, ValueError, FileNotFoundError, RuntimeError) as e:
        print(f"エラー: {e.args[0] if e.args else e}", file=sys.stderr)
        return 2


def _run(a) -> int:  # noqa: C901 （サブコマンドの振り分け）
    if a.cmd == "presets":
        rows = [{"preset": k, "description": v["description"],
                 "roles": {r: s.get("count", 1) for r, s in v["roles"].items()}} for k, v in PRESETS.items()]
        _print(rows, "\n".join(f"- `{r['preset']}`：{r['description']}（"
                               + "、".join(f"{k}×{n}" for k, n in r["roles"].items()) + "）" for r in rows), a.json)
        return 0
    if a.cmd == "init":
        team = from_preset(a.name, a.preset)
        errors, _ = validate(team)
        if errors:
            raise ValueError("\n".join(errors))
        out = Path(a.out) if a.out else team_path(a.name)
        if out.exists() and not a.force:
            raise ValueError(f"{out} はもうあります（上書きするなら --force）。")
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(team, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"wrote {out}")
        return 0
    if a.cmd == "list":
        rows = []
        for p in sorted((git_root() / TEAMS_DIR).glob("*.json")):
            try:
                team = json.loads(p.read_text(encoding="utf-8"))
                errors, _ = validate(team, p.stem)
                rows.append({"name": p.stem, "description": team.get("description", ""), "ok": not errors,
                             "members": [m["name"] for m in members(team)]})
            except (OSError, json.JSONDecodeError):
                rows.append({"name": p.stem, "description": "（読めない）", "ok": False, "members": []})
        _print(rows, "\n".join(f"- `{r['name']}`{'' if r['ok'] else '（⚠ 定義に問題あり）'}：{r['description']}"
                               f"（{', '.join(r['members'])}）" for r in rows) or "チームの定義はまだありません。", a.json)
        return 0
    if a.cmd == "validate":
        return cmd_validate(a.targets, a.json)
    if a.cmd == "show":
        team = load_team(a.name)
        errors, warnings = validate(team, team_path(a.name).stem, ci_runners())
        text = show(team) if not errors else ""
        text += "".join(f"\n- ✗ {e}" for e in errors) + "".join(f"\n- ⚠ {w}" for w in warnings)
        _print({**team, "members": members(team), "errors": errors, "warnings": warnings}, text, a.json)
        return 1 if errors else 0
    if a.cmd == "brief":
        team = load_valid_team(a.name)
        print(brief(team, a.member, a.issue, a.pr, a.milestone, str(git_root())), end="")
        return 0

    repo = _repo()
    if a.cmd == "resolve":
        issue = json.loads(_gh("api", f"repos/{repo}/issues/{a.issue}")) if a.issue else None
        ms = issue.get("milestone") if issue else None
        if a.milestone:
            ms = resolve_milestone(a.milestone, _milestones(repo))
        name, why = team_for(issue, ms)
        r = {"team": name, "source": why}
        if name:
            team = load_team(name)
            errors, _ = validate(team, name)
            r.update({"errors": errors, "leader": leader_of(team),
                      "members": members(team), "covered_phases": covered_phases(team)})
        _print(r, f"{name or '（なし）'} — {why}", a.json)
        return 0
    if a.cmd == "assign":
        if not (a.milestone or a.issue) or bool(a.milestone) == bool(a.issue):
            raise ValueError("--milestone か --issue のどちらか1つを指定します。")
        name = None if a.clear else a.name
        if not a.clear:
            if not a.name:
                raise ValueError("チームの名前を指定します（外すなら --clear）。")
            load_valid_team(a.name)
        if a.milestone:
            ms = resolve_milestone(a.milestone, _milestones(repo))
            new = set_team_section(ms.get("description") or "", name)
            _gh("api", "-X", "PATCH", f"repos/{repo}/milestones/{ms['number']}", "-F", "description=@-", stdin=new)
            team = load_team(name) if name else None
            from milestone_scan import scope_of  # 対象の工程（同じフォルダ）
            sc, _ = scope_of(ms)
            uncovered = [p for p in (sc or []) if team and p not in covered_phases(team)]
            print(f"Milestone「{ms['title']}」の担当チーム: {name or '（なし）'}"
                  + (f"\n⚠ 対象の工程のうち {'・'.join(uncovered)} を受け持つ役割がありません（リーダーが自分で進めます）。"
                     if uncovered else ""))
        else:
            issue = json.loads(_gh("api", f"repos/{repo}/issues/{a.issue}"))
            old = [x for x in _labels(issue) if x.startswith(TEAM_LABEL)]
            args = ["issue", "edit", str(a.issue)]
            for x in old:
                if x != f"{TEAM_LABEL}{name}":
                    args += ["--remove-label", x]
            if name:
                _gh("label", "create", f"{TEAM_LABEL}{name}", "--color", "0E8A16",
                    "--description", f"チーム {name} が受け持つ", "--force")
                args += ["--add-label", f"{TEAM_LABEL}{name}"]
            if len(args) > 3:
                _gh(*args)
            print(f"Issue #{a.issue} の担当チーム: {name or '（なし）'}")
        return 0
    if a.cmd == "claim":
        team = load_valid_team(a.team)
        if not member_info(team, a.member):
            raise KeyError(f"`{a.member}` はチーム `{a.team}` のメンバーではありません。")
        before = owner_from_comments(comments(repo, a.issue))
        if before and before["member"] != a.member:
            print(f"#{a.issue} は `{before['member']}`（チーム {before['team']}）が予約済みです。")
            return 1
        if before:
            print(f"#{a.issue} はもう `{a.member}` が予約しています。")
            return 0
        mine = post_comment(repo, a.issue, claim_body(a.team, a.member))
        after = owner_from_comments(comments(repo, a.issue))
        if after and after["member"] == a.member:
            target = json.loads(_gh("api", f"repos/{repo}/issues/{a.issue}"))
            if "pull_request" not in target:   # Issue は担当も付ける（next が予約を読む対象になる）
                _gh("issue", "edit", str(a.issue), "--add-assignee", "@me")
            print(f"#{a.issue} を `{a.member}` が予約しました。")
            return 0
        _gh("api", "-X", "DELETE", f"repos/{repo}/issues/comments/{mine['id']}")
        print(f"#{a.issue} は `{(after or {}).get('member')}` が先に予約しました（この予約は取り消しました）。")
        return 1
    if a.cmd == "release":
        owner = owner_from_comments(comments(repo, a.issue))
        if not owner:
            print(f"#{a.issue} に予約はありません。")
            return 0
        if owner["member"] != a.member:
            print(f"#{a.issue} を予約しているのは `{owner['member']}` です（`{a.member}` ではない）。")
            return 1
        by = a.by or a.member
        if by != a.member and not a.force:
            raise ValueError("ほかのメンバーの予約を外すには --force（リーダーだけが使う）。")
        post_comment(repo, a.issue, release_body(owner["team"] or a.team, a.member, by))
        target = json.loads(_gh("api", f"repos/{repo}/issues/{a.issue}"))
        if "pull_request" not in target and target.get("state") == "open":   # 着手できる Issue に戻す
            _gh("issue", "edit", str(a.issue), "--remove-assignee", "@me")
        print(f"#{a.issue} の `{a.member}` の予約を外しました。")
        return 0
    if a.cmd == "verdict":
        team = load_valid_team(a.team)
        info = member_info(team, a.member)
        if not info or info["kind"] not in ("reviewer", "leader"):
            raise ValueError(f"`{a.member}` はレビュアーでもリーダーでもありません（判定を記録できるのはこの2つ）。")
        pr = pr_view(a.pr)
        _, author = author_of(pr)
        if author == a.member:
            raise ValueError("自分の PR は判定できません。")
        if info["kind"] == "leader" and a.changes is False:
            st = approval_status(team, pr, comments(repo, a.pr))
            if not st["reviewer_ok"]:
                raise ValueError("レビュアーの承認（今の head）がまだないので、リーダーは承認できません: "
                                 + "、".join(st["missing"]))
        note = Path(a.body_file).read_text(encoding="utf-8") if a.body_file else ""
        verdict = "approve" if a.approve else "changes"
        post_comment(repo, a.pr, verdict_body(a.team, a.member, info["role"], info["kind"], verdict,
                                              pr["headRefOid"], note or "（メモなし）"))
        print(f"PR #{a.pr} に `{a.member}` の{'承認' if a.approve else '修正の依頼'}を記録しました（{pr['headRefOid'][:7]}）。")
        return 0
    if a.cmd == "approvals":
        pr = pr_view(a.pr)
        name = a.team or author_of(pr)[0]
        if not name:
            raise ValueError("PR の本文にチームがありません（`> チーム: <名前> / 担当: <メンバー>`）。--team で指定できます。")
        team = load_valid_team(name)
        st = approval_status(team, pr, comments(repo, a.pr))
        if pr.get("isDraft"):
            st["approved"] = False
            st["missing"].append("PR が Draft")
        text = (f"PR #{a.pr}（{st['sha'][:7]}）：" + ("承認がそろっています" if st["approved"] else "まだ承認がそろっていません")
                + "".join(f"\n- {m}" for m in st["missing"])
                + f"\n- レビューの往復：{st['rounds']} / {team.get('review_rounds', 2)} 回")
        _print(st, text, a.json)
        return 0 if st["approved"] else 1
    if a.cmd == "queue":
        team = load_valid_team(a.name)
        prs = json.loads(_gh("pr", "list", "--state", "open", "--label", REVIEW_LABEL, "--limit", "100",
                             "--json", "number,title,body,headRefOid,isDraft,url"))
        cm = {pr["number"]: comments(repo, pr["number"]) for pr in prs}
        q = queue_for(team, a.member, prs, cm)
        lines = [f"# `{a.member}`（{q['role']}）の受け持ち"]
        for key, title in (("fix", "直す PR（修正の依頼あり）"), ("review", "レビューする PR"),
                           ("approve", "承認してマージする PR（レビュアーの承認済み）"),
                           ("escalate", "往復の上限に達した PR（人の判断へ）")):
            if key in ("fix",) and q["kind"] != "worker" or key == "review" and q["kind"] != "reviewer" \
                    or key in ("approve", "escalate") and q["kind"] != "leader":
                continue
            lines += ["", f"## {title}（{len(q[key])}）"]
            lines += [f"- PR #{r['pr']} {r['title']}（担当 {r['author']}、往復 {r['rounds']}）" for r in q[key]] or ["- なし"]
        _print(q, "\n".join(lines), a.json)
        return 0
    raise ValueError(f"不明なコマンド {a.cmd}")


if __name__ == "__main__":
    sys.exit(main())
