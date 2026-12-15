"""skills/workflow/scripts/team.py のテスト（GitHub には接続しない）。"""
import datetime as dt
import json
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[1] / "skills" / "workflow" / "scripts"
sys.path.insert(0, str(SCRIPTS))
import team as T  # noqa: E402
from milestone_scan import format_next, next_status  # noqa: E402

SHA1, SHA2 = "a" * 40, "b" * 40


def std(name="alpha", **over):
    t = T.from_preset(name, "standard")
    t.update(over)
    return t


# ---------- 定義の検査 ----------

@pytest.mark.parametrize("preset", list(T.PRESETS))
def test_every_preset_is_valid(preset):
    errors, _ = T.validate(T.from_preset("x", preset), "x")
    assert errors == []


def test_members_are_named_by_role_and_number():
    names = [m["name"] for m in T.members(std())]
    assert names == ["leader", "designer", "implementer-1", "implementer-2", "reviewer"]


def test_route_sends_each_phase_to_its_worker_and_uncovered_phase_to_leader():
    t = T.from_preset("d", "design")
    assert T.route(t, "BD") == "designer"
    assert T.route(t, "IMP") == "leader"
    _, warnings = T.validate(t, "d")
    assert any("IMP・ST" in w and "リーダー" in w for w in warnings)


@pytest.mark.parametrize("mutate,needle", [
    (lambda t: t["roles"].pop("leader"), "leader の役割はちょうど1つ"),
    (lambda t: t["roles"]["leader"].update(count=2), "count は 1"),
    (lambda t: t["roles"]["designer"].update(phases=["BD", "IMP"]), "工程 IMP を"),
    (lambda t: t["roles"]["designer"].update(phases=["XX"]), "phases は"),
    (lambda t: t["roles"].pop("reviewer"), "reviewer の役割が必要"),
    (lambda t: t["roles"]["designer"].update(review_by="implementer"), "review_by `implementer`"),
    (lambda t: t.update(approval="auto"), "approval は"),
    (lambda t: t.update(max_parallel=0), "max_parallel"),
    (lambda t: t.update(name="Alpha Team"), "name `Alpha Team`"),
    (lambda t: t["roles"]["designer"].update(agent="gpt"), "agent は"),
])
def test_validate_reports_broken_definitions(mutate, needle):
    t = std()
    mutate(t)
    errors, _ = T.validate(t, t.get("name"))
    assert any(needle in e for e in errors), errors


def test_human_approval_does_not_need_a_reviewer():
    t = std(approval="human")
    t["roles"].pop("reviewer")
    for r in ("designer", "implementer"):
        t["roles"][r].pop("review_by")
    assert T.validate(t, "alpha")[0] == []


def test_two_reviewer_roles_need_review_by():
    t = std()
    t["roles"]["reviewer2"] = {"kind": "reviewer"}
    t["roles"]["designer"].pop("review_by")
    errors, _ = T.validate(t, "alpha")
    assert any("designer" in e and "review_by" in e for e in errors)


def test_file_name_must_match_team_name():
    assert any("ファイル名" in e for e in T.validate(std("alpha"), "beta")[0])


def test_show_draws_the_flow():
    text = T.show(std())
    assert "flowchart LR" in text and "designer -->|PR・team-review| reviewer" in text
    assert "人の承認を待たずにマージ" in text


# ---------- 割り当て ----------

def test_issue_label_wins_over_milestone_section():
    ms = {"description": "## 目的\nx\n\n## チーム\n<!-- 説明 -->\n- alpha\n"}
    assert T.team_for({"labels": [{"name": "team:beta"}]}, ms) == ("beta", "Issue のラベル")
    assert T.team_for({"labels": []}, ms)[0] == "alpha"
    assert T.team_for(None, {"description": "## 目的\nx"})[0] is None


def test_set_team_section_adds_replaces_and_clears():
    desc = "## 目的\nx\n\n## 完了条件\n- y\n"
    added = T.set_team_section(desc, "alpha")
    assert T.team_of_milestone({"description": added}) == "alpha"
    assert added.startswith(desc.rstrip())
    replaced = T.set_team_section(added, "beta")
    assert T.team_of_milestone({"description": replaced}) == "beta" and replaced.count("## チーム") == 1
    middle = T.set_team_section("## チーム\n- alpha\n\n## 完了条件\n- y\n", "beta")
    assert "## 完了条件\n- y" in middle and T.team_of_milestone({"description": middle}) == "beta"
    cleared = T.set_team_section(replaced, None)
    assert "## チーム" not in cleared and "## 完了条件" in cleared


def test_milestone_template_team_section_is_empty_by_default():
    tpl = (Path(__file__).resolve().parents[1] / "skills" / "plan" / "assets" / "milestone-template.md").read_text(
        encoding="utf-8")
    assert "## チーム" in tpl and T.team_of_milestone({"description": tpl}) is None


# ---------- 予約 ----------

def c(i, body):
    return {"id": i, "body": body}


def test_first_claim_wins_and_release_frees_the_issue():
    a, b = T.claim_body("alpha", "implementer-1"), T.claim_body("alpha", "implementer-2")
    assert T.owner_from_comments([c(2, b), c(1, a)])["member"] == "implementer-1"   # id の順
    released = [c(1, a), c(2, b), c(3, T.release_body("alpha", "implementer-1", "implementer-1"))]
    assert T.owner_from_comments(released) is None          # 負けた予約は生き返らない
    again = released + [c(4, b)]
    assert T.owner_from_comments(again)["member"] == "implementer-2"


def test_release_by_someone_else_is_ignored():
    a = T.claim_body("alpha", "implementer-1")
    cm = [c(1, a), c(2, T.release_body("alpha", "implementer-2", "implementer-2"))]
    assert T.owner_from_comments(cm)["member"] == "implementer-1"
    assert T.owner_from_comments([c(1, "ふつうのコメント")]) is None


# ---------- 承認 ----------

def pr(n=10, author="implementer-1", sha=SHA2, team="alpha", draft=False):
    return {"number": n, "title": f"pr{n}", "headRefOid": sha, "isDraft": draft,
            "body": f"Closes #5\n\n> チーム: {team} / 担当: {author}\n"}


def v(i, member, kind, verdict, sha=SHA2, role=None):
    role = role or {"leader": "leader", "reviewer": "reviewer"}[kind]
    return c(i, T.verdict_body("alpha", member, role, kind, verdict, sha, "メモ"))


def test_reviewer_then_leader_on_the_current_head_approves():
    st = T.approval_status(std(), pr(), [v(1, "reviewer", "reviewer", "approve"), v(2, "leader", "leader", "approve")])
    assert st["approved"] and st["missing"] == []


def test_leader_before_reviewer_does_not_count():
    st = T.approval_status(std(), pr(), [v(1, "leader", "leader", "approve"), v(2, "reviewer", "reviewer", "approve")])
    assert not st["approved"] and st["reviewer_ok"] and not st["leader_ok"]


def test_approval_on_an_old_commit_does_not_count():
    st = T.approval_status(std(), pr(sha=SHA2), [v(1, "reviewer", "reviewer", "approve", SHA1),
                                                v(2, "leader", "leader", "approve", SHA1)])
    assert not st["approved"] and len(st["missing"]) == 2


def test_changes_requested_counts_rounds_and_blocks():
    cm = [v(1, "reviewer", "reviewer", "changes", SHA1), v(2, "reviewer", "reviewer", "changes", SHA2)]
    st = T.approval_status(std(), pr(), cm)
    assert st["changes_requested"] and st["rounds"] == 2 and not st["approved"]
    st = T.approval_status(std(), pr(), cm + [v(3, "reviewer", "reviewer", "approve"), v(4, "leader", "leader", "approve")])
    assert st["approved"] and st["rounds"] == 2


def test_pr_without_team_line_is_never_approved():
    p = pr()
    p["body"] = "Closes #5"
    st = T.approval_status(std(), p, [v(1, "reviewer", "reviewer", "approve"), v(2, "leader", "leader", "approve")])
    assert not st["approved"] and "チーム" in st["missing"][0]


def test_wrong_reviewer_role_does_not_count():
    t = std()
    t["roles"]["security"] = {"kind": "reviewer"}
    t["roles"]["implementer"]["review_by"] = "security"
    st = T.approval_status(t, pr(), [v(1, "reviewer", "reviewer", "approve"), v(2, "leader", "leader", "approve")])
    assert not st["approved"]
    st = T.approval_status(t, pr(), [v(1, "security", "reviewer", "approve", role="security"),
                                     v(2, "leader", "leader", "approve")])
    assert st["approved"]


# ---------- 受け持ち ----------

def test_queue_gives_each_role_its_inbox():
    t = std()
    prs = [pr(10, "implementer-1"), pr(11, "designer"), pr(12, "implementer-2"), pr(13, "implementer-1", team="beta")]
    cm = {10: [v(1, "reviewer", "reviewer", "changes")],
          11: [v(2, "reviewer", "reviewer", "approve")],
          12: []}
    q = T.queue_for(t, "implementer-1", prs, cm)
    assert [r["pr"] for r in q["fix"]] == [10]
    q = T.queue_for(t, "reviewer", prs, cm)
    assert [r["pr"] for r in q["review"]] == [12]
    q = T.queue_for(t, "leader", prs, cm)
    assert [r["pr"] for r in q["approve"]] == [11]


def test_reviewer_skips_pr_claimed_by_another_reviewer_and_leader_sees_escalation():
    t = T.from_preset("alpha", "impl")
    prs = [pr(12, "implementer-2"), pr(14, "implementer-3")]
    cm = {12: [c(1, T.claim_body("alpha", "reviewer-1"))],
          14: [v(1, "reviewer-1", "reviewer", "changes", SHA1), v(2, "reviewer-1", "reviewer", "changes")]}
    assert [r["pr"] for r in T.queue_for(t, "reviewer-2", prs, cm)["review"]] == []
    assert [r["pr"] for r in T.queue_for(t, "reviewer-1", prs, cm)["review"]] == [12]
    assert [r["pr"] for r in T.queue_for(t, "leader", prs, cm)["escalate"]] == [14]


def test_queue_rejects_unknown_member():
    with pytest.raises(KeyError):
        T.queue_for(std(), "nobody", [], {})


# ---------- 指示書 ----------

def test_brief_for_worker_reviewer_and_leader():
    t = std()
    t["roles"]["implementer"]["instructions"] = "型ヒントを必ず書く"
    w = T.brief(t, "implementer-2", issue=42, repo_root="/r/app")
    assert "--as implementer-2" in w and "#42" in w and "マージはしない" in w
    assert "> チーム: alpha / 担当: implementer-2" in w and "/r/app-implementer-2" in w
    assert "型ヒントを必ず書く" in w
    r = T.brief(t, "reviewer", pr=7)
    assert "verdict 7 --team alpha --member reviewer --approve" in r and "コードや設計書を直さない" in r
    assert "claim 7 --team alpha --member reviewer" in r
    lead = T.brief(t, "leader", milestone="#3")
    assert "achieve #3 --assign alpha" in lead
    with pytest.raises(KeyError):
        T.brief(t, "nobody")


# ---------- コマンド（ファイルだけで動くもの） ----------

def run(tmp_path, *args):
    return subprocess.run([sys.executable, str(SCRIPTS / "team.py"), *args], cwd=tmp_path,
                          capture_output=True, text=True)


@pytest.fixture
def gitrepo(tmp_path):
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    return tmp_path


def test_init_list_validate_and_show(gitrepo):
    r = run(gitrepo, "init", "alpha", "--preset", "small")
    assert r.returncode == 0, r.stderr
    f = gitrepo / ".testfirst-waterfall" / "teams" / "alpha.json"
    assert json.loads(f.read_text(encoding="utf-8"))["name"] == "alpha"
    assert run(gitrepo, "init", "alpha").returncode == 2           # 上書きしない
    assert "`alpha`" in run(gitrepo, "list").stdout
    assert run(gitrepo, "validate").returncode == 0
    assert "flowchart" in run(gitrepo, "show", "alpha").stdout
    assert "developer" in run(gitrepo, "brief", "alpha", "developer", "--issue", "3").stdout
    broken = json.loads(f.read_text(encoding="utf-8"))
    broken["roles"].pop("leader")
    f.write_text(json.dumps(broken), encoding="utf-8")
    r = run(gitrepo, "validate", "alpha")
    assert r.returncode == 1 and "leader" in r.stdout
    assert run(gitrepo, "brief", "alpha", "developer").returncode == 2


# ---------- milestone_scan next のチーム対応 ----------

GOAL = {"number": 7, "title": "ログイン", "state": "open", "due_on": None,
        "description": "## 対象の工程\n- 要件定義〜実装\n\n## チーム\n- alpha\n"}


def iss(n, phase, assignees=(), labels=(), parent=None, state="open"):
    return {"number": n, "title": f"t{n}", "state": state, "state_reason": None,
            "labels": [{"name": f"phase:{phase.lower()}"}] + [{"name": x} for x in labels],
            "milestone": {"title": "ログイン"}, "assignees": [{"login": a} for a in assignees],
            "parent_number": parent, "blocked_by": [], "body": ""}


def data(**extra):
    issues = [iss(1, "REQ", state="closed"), iss(2, "BD", parent=1), iss(3, "BD", parent=1, assignees=["me"]),
              iss(4, "BD", parent=1, assignees=["me"]), iss(5, "BD", parent=1, labels=["team:beta"]),
              iss(6, "REQ")]
    return {"milestones": [GOAL], "issues": issues, "style": "number", "me": "me", "order": "phase",
            "team": std(), "claims": {3: "designer", 4: "implementer-1"}, **extra}


def test_next_for_leader_shows_claims_as_doing_and_roles_on_ready():
    r = next_status(data(member=None), "7", dt.date(2026, 12, 15))
    assert [(x["number"], x["role"]) for x in r["ready"]] == [(6, "designer"), (2, "designer")]
    assert {x["number"]: x["why"] for x in r["doing"]} == {3: "designer が作業中", 4: "implementer-1 が作業中"}
    assert [x["number"] for x in r["others"]] == [5]
    text = format_next(r)
    assert "チーム：alpha" in text and "→ designer" in text


def test_next_for_worker_shows_only_own_role_and_own_claims():
    r = next_status(data(member="designer"), "7", dt.date(2026, 12, 15))
    assert [x["number"] for x in r["doing"]] == [3]
    assert {x["number"] for x in r["others"]} == {4, 5}
    r = next_status(data(member="implementer-2"), "7", dt.date(2026, 12, 15))
    assert r["ready"] == [] and r["doing"] == []


def test_next_without_team_leaves_other_teams_issue_alone():
    d = data()
    d.pop("team")
    d.pop("claims")
    r = next_status(d, "7", dt.date(2026, 12, 15))
    assert 5 in [x["number"] for x in r["others"]]
    assert "role" not in r["ready"][0] and r["team"] is None


# ---------- gh を使うコマンド（偽の gh で、予約と判定の記録の流れを確かめる） ----------

FAKE_GH = r'''#!/usr/bin/env python3
import json, os, re, sys
db_path = os.environ["FAKE_GH_DB"]
db = json.load(open(db_path))
a = sys.argv[1:]
def save(): json.dump(db, open(db_path, "w"))
if a[:2] == ["repo", "view"]:
    print("o/r"); sys.exit(0)
if a[:2] == ["issue", "edit"]:
    db["edits"].append(a[2:]); save(); sys.exit(0)
if a[:2] == ["pr", "view"]:
    print(json.dumps(db["prs"][a[2]])); sys.exit(0)
if a[0] == "api":
    a = [x for x in a[1:] if x != "--paginate"]
    method = "GET"
    if a[0] == "-X":
        method, a = a[1], a[2:]
    path = a[0]
    m = re.match(r"repos/o/r/issues/(\d+)/comments", path)
    if m and method == "GET":
        print(json.dumps(db["comments"].get(m.group(1), []))); sys.exit(0)
    if m and method == "POST":
        db["next_id"] += 1
        c = {"id": db["next_id"], "body": sys.stdin.read()}
        db["comments"].setdefault(m.group(1), []).append(c); save(); print(json.dumps(c)); sys.exit(0)
    m = re.match(r"repos/o/r/issues/comments/(\d+)", path)
    if m and method == "DELETE":
        for k in db["comments"]:
            db["comments"][k] = [c for c in db["comments"][k] if c["id"] != int(m.group(1))]
        save(); sys.exit(0)
    m = re.match(r"repos/o/r/issues/(\d+)$", path)
    if m:
        print(json.dumps(db["issues"][m.group(1)])); sys.exit(0)
sys.stderr.write("unexpected: %r\n" % (sys.argv,)); sys.exit(1)
'''


@pytest.fixture
def fakegh(gitrepo, tmp_path_factory):
    bindir = tmp_path_factory.mktemp("bin")
    gh = bindir / "gh"
    gh.write_text(FAKE_GH, encoding="utf-8")
    gh.chmod(0o755)
    db = bindir / "db.json"
    db.write_text(json.dumps({
        "next_id": 100, "edits": [],
        "comments": {"5": [{"id": 50, "body": T.claim_body("alpha", "implementer-2")}]},
        "issues": {"5": {"number": 5, "state": "open"}, "6": {"number": 6, "state": "open"},
                   "10": {"number": 10, "state": "open", "pull_request": {}}},
        "prs": {"10": pr(10, "implementer-1")},
    }), encoding="utf-8")
    run(gitrepo, "init", "alpha", "--preset", "standard")
    env = {**__import__("os").environ, "PATH": f"{bindir}:" + __import__("os").environ["PATH"], "FAKE_GH_DB": str(db)}

    def call(*args):
        return subprocess.run([sys.executable, str(SCRIPTS / "team.py"), *args], cwd=gitrepo,
                              capture_output=True, text=True, env=env)
    call.db = lambda: json.loads(db.read_text(encoding="utf-8"))
    return call


def test_claim_respects_existing_owner_and_assigns_the_winner(fakegh):
    r = fakegh("claim", "5", "--team", "alpha", "--member", "implementer-1")
    assert r.returncode == 1 and "implementer-2" in r.stdout
    r = fakegh("claim", "6", "--team", "alpha", "--member", "implementer-1")
    assert r.returncode == 0, r.stderr
    db = fakegh.db()
    assert T.owner_from_comments(db["comments"]["6"])["member"] == "implementer-1"
    assert ["6", "--add-assignee", "@me"] in db["edits"]
    assert fakegh("claim", "6", "--team", "alpha", "--member", "implementer-1").returncode == 0   # 自分の予約
    r = fakegh("release", "6", "--team", "alpha", "--member", "implementer-1")
    assert r.returncode == 0 and T.owner_from_comments(fakegh.db()["comments"]["6"]) is None
    r = fakegh("release", "5", "--team", "alpha", "--member", "implementer-2", "--by", "leader")
    assert r.returncode == 2                                              # --force がない
    assert fakegh("release", "5", "--team", "alpha", "--member", "implementer-2", "--by", "leader",
                  "--force").returncode == 0


def test_verdict_flow_reviewer_then_leader_then_approvals(fakegh, tmp_path):
    note = tmp_path / "note.md"
    note.write_text("ゲートを確認した", encoding="utf-8")
    r = fakegh("verdict", "10", "--team", "alpha", "--member", "leader", "--approve")
    assert r.returncode == 2 and "レビュアーの承認" in r.stderr           # リーダーは先に承認できない
    assert fakegh("verdict", "10", "--team", "alpha", "--member", "implementer-2", "--approve").returncode == 2
    assert fakegh("approvals", "10").returncode == 1
    r = fakegh("verdict", "10", "--team", "alpha", "--member", "reviewer", "--approve", "--body-file", str(note))
    assert r.returncode == 0, r.stderr
    assert "ゲートを確認した" in fakegh.db()["comments"]["10"][-1]["body"]
    assert fakegh("verdict", "10", "--team", "alpha", "--member", "leader", "--approve").returncode == 0
    r = fakegh("approvals", "10", "--json")
    assert r.returncode == 0 and json.loads(r.stdout)["approved"] is True


# ---------- CI の runner の台数（v0.12.0） ----------

def test_validate_warns_when_max_parallel_exceeds_ci_runners(tmp_path):
    t = std(max_parallel=3)
    assert not any("runner" in w for w in T.validate(t, "alpha")[1])
    assert any("CI の runner の台数（1" in w for w in T.validate(t, "alpha", ci_runners=1)[1])
    assert not any("runner" in w for w in T.validate(t, "alpha", ci_runners=3)[1])
    (tmp_path / ".testfirst-waterfall.json").write_text(json.dumps({"ci_runners": 2}))
    assert T.ci_runners(tmp_path) == 2
    (tmp_path / ".testfirst-waterfall.json").write_text(json.dumps({"ci_runners": None}))
    assert T.ci_runners(tmp_path) is None


def test_next_warns_when_the_team_runs_more_prs_than_runners():
    from milestone_scan import ci_estimate
    est = ci_estimate({"ci_runners": 1}, [{}, {}], 3)
    assert est["hours"] is None and "runner 1 台で順に流れる" in est["warning"]
