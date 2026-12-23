"""skills/workflow/scripts/checkpoints.py のテスト（GitHub には接続しない）。"""
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "skills" / "workflow" / "scripts"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import checkpoints as C  # noqa: E402
import decisions as D  # noqa: E402
from milestone_scan import format_next, next_status  # noqa: E402
from test_milestone_scan import TODAY, iss, ms  # noqa: E402

ALL = {"sample": True, "skeleton": True, "demo": True}


def cp(n, kind, *reqs, state="open", milestone="G"):
    return iss(n, None, milestone, state=state, labels=["decision"], body=C.marker(kind, reqs) + "\n## 問い\n- x")


def data(issues, checkpoints=ALL, prs=()):
    return {"milestones": [ms(7, "G", "要件定義〜実装")], "prs": list(prs), "me": "me", "style": "number",
            "issues": issues, "checkpoints": checkpoints}


def nums(r, key):
    return [x["number"] for x in r[key]]


def why(r, key, n):
    return next(x["why"] for x in r[key] if x["number"] == n)


def tree(req, state="closed", imp="open", **kw):
    """要件 req の木（BD=req+1, DD=req+2, IMP=req+3）。"""
    return [iss(req, "REQ", "G", state="closed", **kw), iss(req + 1, "BD", "G", state=state, parent=req),
            iss(req + 2, "DD", "G", state=state, parent=req + 1), iss(req + 3, "IMP", "G", state=imp, parent=req + 2)]


# ---------- 設定 ----------

def test_checkpoints_are_off_without_the_setting():
    issues = [iss(10, "REQ", "G", state="closed"), iss(11, "BD", "G", parent=10)]
    for off in (None, {}, {"sample": False}):
        r = next_status(data(issues, off), "7", TODAY)
        assert nums(r, "ready") == [11] and r["checkpoints"] == []


def test_installed_config_turns_all_checkpoints_on():
    cfg = json.loads((ROOT / "skills/setup/assets/testfirst-waterfall.json").read_text(encoding="utf-8"))
    assert cfg["checkpoints"] == ALL


# ---------- 見本 ----------

def test_design_waits_until_the_sample_is_confirmed():
    req, bd = iss(10, "REQ", "G", state="closed"), iss(11, "BD", "G", parent=10)
    missing = next_status(data([req, bd]), "7", TODAY)
    assert nums(missing, "ready") == [] and "見本" in why(missing, "waiting", 11)
    assert [(x["kind"], x["reqs"]) for x in missing["checkpoints"]] == [("sample", [10])]
    asked = next_status(data([req, bd, cp(50, "sample", 10)]), "7", TODAY)
    assert nums(asked, "ready") == [] and "#50" in why(asked, "waiting", 11)
    assert asked["checkpoints"] == []
    done = next_status(data([req, bd, cp(50, "sample", 10, state="closed")]), "7", TODAY)
    assert nums(done, "ready") == [11]


def test_sample_can_be_waived_with_a_reason_only():
    def ready(body):
        return nums(next_status(data([iss(10, "REQ", "G", state="closed", body=body),
                                      iss(11, "BD", "G", parent=10)]), "7", TODAY), "ready")
    assert ready("> 見本: 不要（文言だけの変更）") == [11]
    assert ready("> 見本: 不要") == [] and ready("> 見本: 要") == []
    assert ready("<!-- > 見本: 不要（理由） -->") == []


def test_open_requirement_pr_shows_the_sample_state():
    pr = {"number": 90, "headRefName": "feature/T-0010-x", "body": "Closes #10"}
    r = next_status(data([iss(10, "REQ", "G"), cp(50, "sample", 10)], prs=[pr]), "7", TODAY)
    assert "見本" in why(r, "human", 10) and "#50" in why(r, "human", 10)
    r = next_status(data([iss(10, "REQ", "G")], prs=[pr]), "7", TODAY)
    assert "見本" in why(r, "human", 10) and [x["kind"] for x in r["checkpoints"]] == ["sample"]
    r = next_status(data([iss(10, "REQ", "G"), cp(50, "sample", 10, state="closed")], prs=[pr]), "7", TODAY)
    assert "見本" not in why(r, "human", 10)


def test_trees_already_past_requirements_are_not_stopped_for_a_missing_sample():
    r = next_status(data(tree(10), {"sample": True}), "7", TODAY)
    assert nums(r, "ready") == [13] and r["checkpoints"] == []


def test_gate_for_one_issue():
    d = data([iss(10, "REQ", "G"), iss(11, "BD", "G", parent=10)])
    assert "見本" in C.gate(d, 10) and "見本" in C.gate(d, 11)
    d["issues"].append(cp(50, "sample", 10, state="closed"))
    assert C.gate(d, 10) is None and C.gate(d, 11) is None
    with pytest.raises(SystemExit):
        C.gate(d, 999)


def test_maintenance_and_issues_outside_a_requirement_tree_are_free():
    d = data([iss(20, "BD", "G", labels=["maintenance"]), iss(21, "BD", "G"),
              iss(22, "REQ", "G", labels=["maintenance"]), cp(50, "skeleton", 10)])
    assert [C.gate(d, n) for n in (20, 21, 22)] == [None, None, None]


# ---------- 骨組み ----------

def test_other_requirements_stop_before_design_until_the_skeleton_is_confirmed():
    on = {"skeleton": True}
    issues = tree(10) + [iss(5, "REQ", "G"), iss(20, "REQ", "G", state="closed"), iss(21, "BD", "G", parent=20)]
    r = next_status(data(issues + [cp(50, "skeleton", 10)], on), "7", TODAY)
    assert nums(r, "ready") == [13, 5]                 # 骨組みの木が先、ほかは要件定義まで
    assert "骨組み" in why(r, "waiting", 21) and "#50" in why(r, "waiting", 21)
    r = next_status(data(issues + [cp(50, "skeleton", 10, state="closed")], on), "7", TODAY)
    assert set(nums(r, "ready")) == {13, 5, 21}


def test_the_skeleton_requirement_comes_first_even_before_it_starts():
    issues = [iss(5, "REQ", "G"), iss(10, "REQ", "G"), cp(50, "skeleton", 10)]
    assert nums(next_status(data(issues), "7", TODAY), "ready") == [10, 5]


def test_skeleton_of_another_goal_does_not_stop_this_one():
    d = data([iss(20, "REQ", "G", state="closed"), iss(21, "BD", "G", parent=20),
              cp(50, "skeleton", 10, milestone="H")], {"skeleton": True})
    assert C.gate(d, 21) is None


def test_skeleton_is_shown_when_its_tree_is_built():
    on = {"skeleton": True, "demo": True}
    built = next_status(data(tree(10, imp="closed") + [cp(50, "skeleton", 10)], on), "7", TODAY)
    assert [(x["kind"], x["issue"]) for x in built["checkpoints"]] == [("skeleton", 50)]   # 実物の確認は重ねない
    building = next_status(data(tree(10) + [cp(50, "skeleton", 10)], on), "7", TODAY)
    assert building["checkpoints"] == []


# ---------- 実物 ----------

def test_demo_is_due_when_a_requirement_is_built_and_can_cover_several():
    on = {"demo": True}
    issues = tree(10, imp="closed") + tree(20, imp="closed")
    r = next_status(data(issues, on), "7", TODAY)
    assert [(x["kind"], x["reqs"], x["issue"]) for x in r["checkpoints"]] == [("demo", [10], None), ("demo", [20], None)]
    r = next_status(data(issues + [cp(50, "demo", 10, 20)], on), "7", TODAY)
    assert [(x["reqs"], x["issue"]) for x in r["checkpoints"]] == [([10, 20], 50)]
    r = next_status(data(issues + [cp(50, "demo", 10, 20, state="closed")], on), "7", TODAY)
    assert r["checkpoints"] == []


def test_requirements_that_depend_on_an_unconfirmed_one_wait():
    on = {"demo": True}
    issues = tree(10, imp="closed") + [iss(20, "REQ", "G", state="closed", blocked=[10]), iss(21, "BD", "G", parent=20),
                                       iss(30, "REQ", "G", state="closed"), iss(31, "BD", "G", parent=30)]
    r = next_status(data(issues + [cp(50, "demo", 10)], on), "7", TODAY)
    assert nums(r, "ready") == [31] and "実物" in why(r, "waiting", 21)
    r = next_status(data(issues, on), "7", TODAY)
    assert nums(r, "ready") == [31]                    # まだ聞いていないときも積み上げない
    r = next_status(data(issues + [cp(50, "demo", 10, state="closed")], on), "7", TODAY)
    assert set(nums(r, "ready")) == {21, 31}


def test_a_fix_in_the_tree_is_not_stopped_and_postpones_the_demo():
    fix = iss(14, "IMP", "G", parent=12, labels=["change-request"])
    r = next_status(data(tree(10, imp="closed") + [fix, cp(50, "demo", 10)], {"demo": True}), "7", TODAY)
    assert nums(r, "ready") == [14] and r["checkpoints"] == []


def test_demo_can_be_waived():
    issues = tree(10, imp="closed", body="> 実物: 不要（内部の整理）")
    assert next_status(data(issues, {"demo": True}), "7", TODAY)["checkpoints"] == []


# ---------- 表示と判断の収集 ----------

def test_format_next_lists_checkpoints():
    text = format_next(next_status(data([iss(10, "REQ", "G", state="closed"), iss(11, "BD", "G", parent=10)]), "7", TODAY))
    assert "## 人に見てもらう確認点（1）" in text and "見本の確認" in text


def dec(n, body, comments=(), state="OPEN"):
    return {"number": n, "title": "t", "state": state, "labels": [{"name": "decision"}], "milestone": {"title": "G"},
            "body": body, "url": "u", "comments": list(comments)}


def test_collect_does_not_ask_a_checkpoint_before_there_is_something_to_see():
    body = C.marker("skeleton", [10]) + "\n## 問い\n- 進めてよいですか？\n\n## 選択肢\n- A: OK\n- B: 直す"
    assert D.collect([dec(50, body)])["candidates"] == []


def test_checkpoint_answer_is_reported_once_even_if_the_issue_is_closed():
    q = {"body": D.ask_body("50-1", "checkpoint", 1, "x"), "createdAt": "2026-12-15T01:00:00Z"}
    a = {"body": "決定: 直す。ボタンは右上", "createdAt": "2026-12-15T02:00:00Z"}
    for state in ("OPEN", "CLOSED"):
        r = D.collect([dec(50, C.marker("sample", [10]), [q, a], state)])
        assert [(p["key"], p["kind"], p["answers"]) for p in r["pending"]] == [("50-1", "checkpoint", {"1": "直す。ボタンは右上"})]


def test_examples_in_checkpoints_md_are_valid():
    text = (ROOT / "skills/workflow/references/checkpoints.md").read_text(encoding="utf-8")
    assert {k for k, _ in C.MARK_RE.findall(text)} == set(C.KINDS)
    ex = text.split("<!-- 例: 問い -->\n```markdown\n", 1)[1].split("\n```", 1)[0]
    assert D.ask_problems(ex, 1) == []


def test_gate_command_exit_code(monkeypatch, capsys):
    d = data([iss(10, "REQ", "G"), iss(30, "ST", "G")])
    monkeypatch.setattr(C.ms, "load", lambda: d)
    assert C.main(["gate", "#10"]) == 1 and "見本" in capsys.readouterr().out
    assert C.main(["gate", "30"]) == 0


def test_team_mode_also_waits():
    team = {"name": "t", "max_parallel": 2, "approval": "human", "roles": {
        "lead": {"kind": "leader", "members": ["lead"]},
        "dev": {"kind": "worker", "phases": ["REQ", "BD", "DD", "IMP"], "members": ["dev-1"]}}}
    d = data([iss(10, "REQ", "G", state="closed"), iss(11, "BD", "G", parent=10), cp(50, "sample", 10)])
    assert nums(next_status({**d, "team": team}, "7", TODAY), "ready") == []
