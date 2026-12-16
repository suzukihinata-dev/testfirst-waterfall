"""skills/workflow/scripts/milestone_scan.py のテスト（GitHub には接続しない）。"""
import datetime as dt
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills" / "workflow" / "scripts"))
from milestone_scan import (_json_stream, format_next, format_scan, next_status,  # noqa: E402
                            resolve_milestone, scan, scope_of)

TODAY = dt.date(2026, 12, 8)
TEMPLATE = "## 目的\nx\n\n## 対象の工程\n<!-- 例: 要件定義・実装 -->\n- {}\n\n## 完了条件\n- y\n"


def ms(number, title, scope=None, state="open", due=None):
    return {"number": number, "title": title, "state": state, "due_on": due,
            "description": TEMPLATE.format(scope) if scope else ""}


def iss(n, phase=None, milestone=None, state="open", parent=None, blocked=(), assignees=(), labels=(),
        body="", reason=None):
    lab = ([f"phase:{phase.lower()}"] if phase else []) + list(labels)
    return {"number": n, "title": f"t{n}", "state": state, "state_reason": reason,
            "labels": [{"name": x} for x in lab],
            "milestone": {"title": milestone} if milestone else None,
            "assignees": [{"login": a} for a in assignees], "parent_number": parent,
            "blocked_by": list(blocked), "body": body}


@pytest.mark.parametrize("text,expected", [
    ("要件定義・基本設計・詳細設計", ["REQ", "BD", "DD"]),
    ("要件定義〜詳細設計", ["REQ", "BD", "DD"]),
    ("基本設計から実装まで", ["BD", "DD", "IMP"]),
    ("- 要件定義\n- 詳細設計", ["REQ", "DD"]),
    ("実装・リリース", ["IMP", "ST"]),
    ("REQ, BD", ["REQ", "BD"]),
])
def test_scope_from_description(text, expected):
    assert scope_of(ms(1, "x", text))[0] == expected


def test_scope_ignores_template_comment_and_falls_back_to_title():
    m = {"title": "設計を完了させる", "description": TEMPLATE.format("")}
    sc, why = scope_of(m)
    assert sc == ["REQ", "BD", "DD"] and "推定" in why
    assert scope_of({"title": "R1", "description": ""}) == (None, "「対象の工程」が未記入")


def auto_annotator_like():
    """R1（対象の工程なし）に全部が入り、「設計を完了させる」が空の状態。"""
    goal = ms(7, "設計を完了させる", "要件定義・基本設計・詳細設計", due="2026-12-20T00:00:00Z")
    impl = ms(8, "実装を完了させる", "実装", due="2027-01-31T00:00:00Z")
    r1 = ms(1, "R1")
    issues = [iss(3, "REQ", "R1", state="closed"), iss(4, "REQ", "R1"), iss(5, "REQ", "R1"),
              iss(13, "BD", "R1", state="closed", parent=3), iss(20, "IMP", "R1", state="closed", parent=13),
              iss(60, "BD", None, parent=4), iss(61, "IMP", None)]
    return {"milestones": [r1, goal, impl], "issues": issues, "style": "number"}


def test_scan_moves_open_issues_out_of_an_unscoped_milestone_and_links_unlinked_ones():
    r = scan(auto_annotator_like(), TODAY)
    by = {p["number"]: p for p in r["proposals"]}
    assert set(by) == {4, 5, 60, 61}            # 完了済み（#3, #13, #20）は動かさない
    assert by[4]["target"] == "設計を完了させる" and "R1" in by[4]["problem"]
    assert by[60]["target"] == "設計を完了させる" and by[60]["problem"] == "Milestone なし"
    assert by[61]["target"] == "実装を完了させる"


def test_scan_prefers_the_parents_goal():
    d = auto_annotator_like()
    d["milestones"].append(ms(9, "別の設計", "基本設計", due="2026-12-10T00:00:00Z"))
    d["issues"].append(iss(70, "REQ", "設計を完了させる"))
    d["issues"].append(iss(71, "BD", None, parent=70))
    by = {p["number"]: p for p in scan(d, TODAY)["proposals"]}
    assert by[71]["target"] == "設計を完了させる" and "親 #70" in by[71]["reason"]


def test_scan_flags_out_of_scope_phase_and_ambiguous_targets():
    d = {"style": "number", "milestones": [ms(7, "設計", "要件定義〜詳細設計"), ms(8, "実装A", "実装", due="2027-01-01T00:00:00Z"),
                                           ms(9, "実装B", "実装", due="2027-02-01T00:00:00Z")],
         "issues": [iss(30, "IMP", "設計")]}
    p = scan(d, TODAY)["proposals"][0]
    assert "含まれない" in p["problem"]
    assert p["target"] == "実装A" and p["alternatives"] == ["実装B"] and "要確認" in p["reason"]


def test_scan_reports_no_target_and_missing_phase_label():
    d = {"style": "number", "milestones": [ms(7, "設計", "基本設計")], "issues": [iss(1, "IMP"), iss(2)]}
    by = {p["number"]: p for p in scan(d, TODAY)["proposals"]}
    assert by[1]["target"] is None and "目標がない" in by[1]["reason"]
    assert by[2]["target"] is None and "phase" in by[2]["reason"]


def test_scan_open_issue_left_in_closed_milestone():
    d = {"style": "number", "milestones": [ms(1, "R0", state="closed"), ms(7, "設計", "基本設計")],
         "issues": [iss(5, "BD", "R0")]}
    p = scan(d, TODAY)["proposals"][0]
    assert p["problem"] == "閉じた Milestone に残っている" and p["target"] == "設計"


def test_scan_milestone_findings():
    r = scan(auto_annotator_like(), TODAY)
    notes = {m["title"]: " ".join(m["notes"]) for m in r["milestones"]}
    assert "対象の工程が未記入" in notes["R1"]
    assert "Issue がない" in notes["設計を完了させる"]
    late = {"style": "number", "milestones": [ms(7, "設計", "基本設計", due="2026-12-06T00:00:00Z")],
            "issues": [iss(1, "BD", "設計")]}
    assert "期限 2026-12-06 を過ぎている" in scan(late, TODAY)["milestones"][0]["notes"][0]
    text = format_scan(r)
    assert "| #4 | T-0004 | REQ | R1 |" in text


def test_legacy_ids_warn_when_moving_started_issue():
    d = {"style": "milestone", "milestones": [ms(1, "R1"), ms(7, "設計", "要件定義")],
         "issues": [iss(4, "REQ", "R1", assignees=["me"])]}
    assert "ID が変わる" in scan(d, TODAY)["proposals"][0]["warning"]


def project():
    goal = ms(7, "設計を完了させる", "要件定義〜詳細設計", due="2026-12-20T00:00:00Z")
    issues = [
        iss(3, "REQ", "設計を完了させる", state="closed"),
        iss(4, "REQ", "設計を完了させる"),                                   # 着手できる
        iss(12, "BD", "設計を完了させる", parent=3, labels=["blocked-by-upstream"]),  # 親が完了 → 着手できる
        iss(13, "BD", "設計を完了させる", parent=4, labels=["blocked-by-upstream"]),  # 親が未完了 → 待ち
        iss(14, "BD", "設計を完了させる", parent=3, blocked=[4]),              # 依存が未完了 → 待ち
        iss(15, "BD", "設計を完了させる", parent=3, assignees=["me"]),          # 作業中
        iss(16, "DD", "設計を完了させる", parent=3, assignees=["me"]),          # PR あり → 人の判断待ち
        iss(17, "BD", "設計を完了させる", parent=3, assignees=["alice"]),       # ほかの人
        iss(18, "BD", "設計を完了させる", state="closed", reason="not_planned"),
        iss(19, "BD", "設計を完了させる", parent=3, body="> 規模: 大"),
    ]
    prs = [{"number": 40, "headRefName": "feature/T-0016-dd", "body": "", "isDraft": False, "url": "u"}]
    return {"milestones": [goal], "issues": issues, "prs": prs, "me": "me", "style": "number", "order": "phase"}


def test_next_status_orders_ready_by_phase_and_explains_waits():
    r = next_status(project(), "https://github.com/o/r/milestone/7", TODAY)
    assert [x["number"] for x in r["ready"]] == [4, 12, 19]
    assert "start で中身を確定" in r["ready"][1]["why"]
    assert {x["number"]: x["why"] for x in r["waiting"]} == {13: "親 #4（REQ）が未完了", 14: "依存先 #4 が未完了"}
    assert [x["number"] for x in r["doing"]] == [15]
    assert r["human"][0]["pr"] == 40 and "レビュー" in r["human"][0]["why"]
    assert [x["number"] for x in r["others"]] == [17]
    assert (r["done"], r["total"]) == (1, 9)
    assert r["remaining_days"] == 1 * 7 + 2
    assert r["milestone"]["days_left"] == 12 and not r["complete"]
    text = format_next(r)
    assert "# 設計を完了させる：1 / 9 件完了" in text and "## 着手できる（この順に進める）（3）" in text


def test_next_status_complete_and_milestone_resolution():
    d = {"milestones": [ms(7, "設計を完了させる", "基本設計")], "issues": [iss(1, "BD", "設計を完了させる", state="closed")],
         "prs": [], "me": "me", "style": "number"}
    assert next_status(d, "設計を完了させる", TODAY)["complete"]
    assert resolve_milestone("#7", d["milestones"])["title"] == "設計を完了させる"
    assert resolve_milestone("設計", d["milestones"])["number"] == 7
    with pytest.raises(SystemExit):
        resolve_milestone("99", d["milestones"])


def test_pr_linked_by_closes_keyword():
    d = project()
    d["prs"] = [{"number": 41, "headRefName": "feature/x", "body": "Closes #4", "isDraft": False, "url": "u"}]
    r = next_status(d, "7", TODAY)
    assert 4 in [x["number"] for x in r["human"]] and 4 not in [x["number"] for x in r["ready"]]


def test_json_stream_reads_paginated_gh_output():
    assert _json_stream('[{"a":1}]\n[{"a":2}]') == [{"a": 1}, {"a": 2}]
    assert _json_stream('{"data":1}{"data":2}\n') == [{"data": 1}, {"data": 2}]


def test_format_next_shows_overdue_and_empty_goal():
    d = {"milestones": [ms(7, "設計", "基本設計", due="2026-12-06T00:00:00Z")], "issues": [], "prs": [], "me": "me",
         "style": "number"}
    text = format_next(next_status(d, "7", TODAY))
    assert "⚠ 期限を 2 日過ぎています" in text and "あと -" not in text
    assert "Issue がありません" in text


@pytest.mark.parametrize("ms_", [
    {"title": "設計を完了させる", "description": ""},
    {"title": "R1", "description": ""},
    {"title": "x", "description": TEMPLATE.format("要件定義〜詳細設計")},
    {"title": "x", "description": TEMPLATE.format("- 実装\n- リリース")},
    {"title": "x", "description": TEMPLATE.format("基本設計から実装まで")},
    {"title": "実装を完了させる", "description": TEMPLATE.format("")},
    {"title": "x", "description": "## 対象の工程\nREQ, BD\n## 完了条件\n- 実装"},
])
def test_ci_link_check_reads_scope_the_same_way(ms_):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills" / "setup" / "assets" / "scripts"))
    import check_pr_link
    assert check_pr_link.scope_of(ms_) == scope_of(ms_)


def test_review_batch_issue_is_not_work_and_completion_waits_for_it():
    d = {"milestones": [ms(7, "設計", "基本設計")], "prs": [], "me": "me", "style": "number",
         "issues": [iss(1, "BD", "設計", state="closed"),
                    iss(9, None, "設計", labels=["review-batch"], assignees=["me"])]}
    r = next_status(d, "7", TODAY)
    assert r["ready"] == [] and r["doing"] == []
    assert r["work_complete"] and not r["complete"]
    assert r["review"][0]["number"] == 9
    assert "まとめレビュー" in format_next(r)
    d["issues"][1]["state"] = "closed"
    assert next_status(d, "7", TODAY)["complete"]


def test_scan_ignores_review_batch_issue():
    d = {"style": "number", "milestones": [ms(7, "設計", "基本設計")],
         "issues": [iss(9, None, None, labels=["review-batch"])]}
    assert scan(d, TODAY)["proposals"] == []


# ---------- 範囲の重複（v0.6.1） ----------

from milestone_scan import format_scope, scope_check  # noqa: E402

DESIGN_SCOPE = "要件定義〜詳細設計"


def overlap_data():
    return {"style": "number", "milestones": [ms(1, "R1", DESIGN_SCOPE), ms(7, "設計を完了させる", DESIGN_SCOPE),
                                              ms(8, "実装を完了させる", "実装")],
            "issues": [iss(4, "REQ", "R1"), iss(5, "REQ", "R1"), iss(3, "REQ", "R1", state="closed"),
                       iss(20, "IMP", "R1"), iss(30, "IMP", "実装を完了させる"), iss(64, "IMP", None),
                       iss(60, "BD", None, parent=4), iss(61, "DD", "設計を完了させる"),
                       iss(62, "REQ", "R1", state="closed", reason="not_planned")]}


def test_scope_check_lists_overlaps_that_need_a_decision():
    r = scope_check(overlap_data(), "設計を完了させる", TODAY)
    # 両方の範囲に入る Open な Issue（#60 は Milestone なしで、親 #4 の目標 R1 も候補）
    assert [o["number"] for o in r["overlaps"]] == [4, 5, 60]
    assert r["overlaps"][0]["current"] == "R1"
    assert r["overlaps"][2]["current"] is None and "R1" in r["overlaps"][2]["other"]
    assert r["moves"] == []
    assert [d["number"] for d in r["done_elsewhere"]] == [3]       # 起票し直さない根拠（完了済み）
    assert [i["number"] for i in r["members"]] == [61]
    text = format_scope(r)
    assert "範囲の重複（要判断）" in text and "| #4 |" in text


def test_scope_check_moves_when_only_the_target_covers_the_phase():
    r = scope_check(overlap_data(), "実装を完了させる", TODAY)
    assert [m["number"] for m in r["moves"]] == [20, 64]           # R1 の範囲に IMP がない
    assert r["overlaps"] == []
    d = overlap_data()
    d["milestones"][0]["description"] = TEMPLATE.format("要件定義〜実装")
    r = scope_check(d, "実装を完了させる", TODAY)
    assert [o["number"] for o in r["overlaps"]] == [20, 64] and r["moves"] == []


def test_scope_check_without_target_scope_cannot_judge_overlaps():
    d = overlap_data()
    d["milestones"].append(ms(9, "Sonovade", None))
    r = scope_check(d, "Sonovade", TODAY)
    assert r["overlaps"] == [] and r["milestone"]["scope"] is None
    assert "対象の工程" in format_scope(r)


def test_scan_notes_milestones_whose_scopes_overlap():
    notes = {m["title"]: " ".join(m["notes"]) for m in scan(overlap_data(), TODAY)["milestones"]}
    assert "「R1」と対象の工程（REQ・BD・DD）が重なる" in notes["設計を完了させる"]
    assert "「設計を完了させる」と対象の工程（REQ・BD・DD）が重なる" in notes["R1"]
    assert "重なる" not in notes["実装を完了させる"]


# ---------- 実装の仮 Issue と分け直し（v0.7.0） ----------

from milestone_scan import format_split, split_check  # noqa: E402

PLACEHOLDER = "上流（#{p}）の完了後に内容を確定する（上流待ち）。\n\n## テストリスト\n- [ ] （上流完了後に確定）\n"


def body_with_tests(n):
    return "## テストリスト\n" + "".join(f"- [ ] case {k}\n" for k in range(n))


def test_scan_reports_implementation_placeholders_as_rule_violations():
    d = {"style": "number", "milestones": [ms(7, "収集", "要件定義〜実装")],
         "issues": [iss(97, "DD", "収集", labels=["blocked-by-upstream"], body=PLACEHOLDER.format(p=96)),
                    iss(98, "IMP", "収集", parent=97, labels=["blocked-by-upstream"], body=PLACEHOLDER.format(p=97)),
                    iss(99, "IMP", "収集", parent=97, body=body_with_tests(3))]}
    r = scan(d, TODAY)
    assert [v["number"] for v in r["imp_placeholders"]] == [98]
    assert "not planned" in format_scan(r)


def split_data(children, phase="DD", parent_state="open"):
    issues = [iss(14, phase, "設計", state=parent_state)] + children
    return {"style": "number", "milestones": [ms(7, "設計", "要件定義〜実装")], "issues": issues}


def test_split_check_rejects_children_that_are_still_placeholders():
    d = split_data([iss(20, "IMP", "設計", parent=14, body=PLACEHOLDER.format(p=14))])
    r = split_check(d, 14)
    assert r["errors"] and "仮のまま" in r["errors"][0]


def test_split_check_requires_children_and_small_test_lists():
    assert "子の IMP" in split_check(split_data([]), 14)["errors"][0]
    d = split_data([iss(20, "IMP", "設計", parent=14, body=body_with_tests(12))])
    r = split_check(d, 14)
    assert r["errors"] == [] and "12 項目" in r["warnings"][0]          # 10項目は目安（警告）
    d = split_data([iss(20, "IMP", "設計", parent=14, body="## 対応する設計\n- x\n")])
    assert "テストリストも外側のテストもありません" in split_check(d, 14)["errors"][0]
    joint = "## テストリスト\n（なし）\n\n## 外側のテスト（pending を外す対象）\n- [ ] tests/integration/test_x.py\n"
    d = split_data([iss(20, "IMP", "設計", parent=14, body=joint)])                # 接続用の実装 Issue
    assert split_check(d, 14)["errors"] == []
    plain = "## 外側のテスト\n- `tests/acceptance/test_x.py` の REQ-301〜307\n"   # 箇条書き（チェックなし）
    d = split_data([iss(20, "IMP", "設計", parent=14, body=plain)])
    assert split_check(d, 14)["errors"] == []


def test_split_check_passes_and_warns_about_missing_order():
    kids = [iss(20, "IMP", "設計", parent=14, body=body_with_tests(8)),
            iss(21, "IMP", "設計", parent=14, body=body_with_tests(5))]
    r = split_check(split_data(kids), 14)
    assert r["errors"] == [] and "順序" in r["warnings"][0]
    kids[1]["blocked_by"] = [20]
    r = split_check(split_data(kids), 14)
    assert r["errors"] == [] and r["warnings"] == []
    assert "問題ありません" in format_split(r)


def test_split_check_for_bd_and_req_checks_next_phase_only():
    d = split_data([iss(30, "DD", "設計", parent=14, body="## 対象\n- 認証モジュール\n"),
                    iss(31, "DD", "設計", parent=14, body=PLACEHOLDER.format(p=14)),
                    iss(32, "DD", "設計", parent=14, body="x", state="closed", reason="not_planned")], phase="BD")
    r = split_check(d, 14)
    assert len(r["errors"]) == 1 and "#31" in r["errors"][0]
    d = split_data([iss(40, "BD", "設計", parent=14, body="## 対象\n- 収集\n")], phase="REQ")
    assert split_check(d, 14)["errors"] == []
    d = split_data([], phase="IMP")
    assert "子を持たない" in split_check(d, 14)["errors"][0]


def test_test_list_with_subheadings_is_counted():
    body = ("## 対応する設計\n- x\n\n## テストリスト\n### add_source\n- [x] a\n- [x] b\n### list_sources\n- [ ] c\n"
            "\n## 外側のテスト\n- [ ] tests/acceptance/x.py\n")
    d = split_data([iss(21, "IMP", "設計", parent=14, body=body)])
    r = split_check(d, 14)
    assert r["children"][0]["tests"] == 3 and r["errors"] == []


# ---------- 人の作業・人の判断、縦の順序、完了条件（v0.8.0） ----------

from milestone_scan import criteria_of  # noqa: E402

CRIT = ("## 目的\nx\n\n## 対象の工程\n- 要件定義〜実装\n\n## 完了条件\n"
        "- 条件A：登録できる → #1, #2\n- 条件B：◎の自治体で確認済み\n- [ ] 条件C → #3\n\n## 期限・制約\n- y\n")


def test_criteria_are_read_with_their_issues():
    issues = [iss(1, "REQ", "G", state="closed"), iss(2, "BD", "G", state="closed"), iss(3, "IMP", "G")]
    cs = criteria_of({"title": "G", "description": CRIT}, {i["number"]: i for i in issues})
    assert [(c["text"], c["issues"], c["status"]) for c in cs] == [
        ("条件A：登録できる", [1, 2], "満たした見込み"), ("条件B：◎の自治体で確認済み", [], "対応なし"),
        ("条件C", [3], "未完了")]


def test_next_status_keeps_human_work_and_decisions_out_of_ready():
    goal = {**ms(7, "G", "要件定義〜実装"), "description": CRIT}
    d = {"milestones": [goal], "prs": [], "me": "me", "style": "number",
         "issues": [iss(1, "REQ", "G", state="closed"), iss(2, "BD", "G", state="closed"),
                    iss(3, "IMP", "G", parent=2),
                    iss(4, None, "G", labels=["ops"]),
                    iss(5, None, "G", labels=["decision"]),
                    iss(6, "IMP", "G", parent=2, blocked=[5])]}
    r = next_status(d, "7", TODAY)
    assert [x["number"] for x in r["ready"]] == [3]
    assert [x["number"] for x in r["ops"]] == [4] and [x["number"] for x in r["decisions"]] == [5]
    assert {x["number"]: x["why"] for x in r["waiting"]}[6] == "依存先 #5 が未完了"
    assert [c["status"] for c in r["criteria"]] == ["満たした見込み", "対応なし", "未完了"]
    text = format_next(r)
    assert "人の作業" in text and "人の判断" in text and "対応のない完了条件" in text


def tree_data(order):
    return {"milestones": [ms(7, "G", "要件定義〜実装")], "prs": [], "me": "me", "style": "number", "order": order,
            "issues": [iss(1, "REQ", "G", state="closed"), iss(2, "BD", "G", parent=1),
                       iss(5, "REQ", "G"), iss(6, "BD", "G", parent=5, labels=["blocked-by-upstream"])]}


def test_tree_order_finishes_a_started_tree_first():
    assert [x["number"] for x in next_status(tree_data("phase"), "7", TODAY)["ready"]] == [5, 2]
    assert [x["number"] for x in next_status(tree_data("tree"), "7", TODAY)["ready"]] == [2, 5]


def test_scan_handles_ops_and_decision_without_phase():
    d = {"style": "number", "milestones": [ms(7, "G", "要件定義〜実装")],
         "issues": [iss(4, None, None, labels=["ops"]), iss(5, None, "G", labels=["decision"])]}
    props = scan(d, TODAY)["proposals"]
    assert [p["number"] for p in props] == [4]
    assert "人の作業" in props[0]["reason"] and "phase" not in props[0]["reason"]


def test_scope_check_reports_unmapped_criteria():
    goal = {**ms(7, "G", "要件定義〜実装"), "description": CRIT}
    d = {"style": "number", "milestones": [goal],
         "issues": [iss(1, "REQ", "G", state="closed"), iss(2, "BD", "G"), iss(3, "IMP", "G")]}
    r = scope_check(d, "7", TODAY)
    assert [c["text"] for c in r["criteria"] if c["status"] == "対応なし"] == ["条件B：◎の自治体で確認済み"]
    assert "対応のない完了条件" in format_scope(r)


def test_criteria_written_as_plain_lines_are_read():
    desc = "## 完了条件\n対応必須（◎）の自治体すべてで、クロール先が確認済みになっている。 → #134, #135\n\n## 期限・制約\nx\n"
    issues = {134: iss(134, None, "G", labels=["ops"]), 135: iss(135, None, "G", labels=["ops"])}
    cs = criteria_of({"title": "G", "description": desc}, issues)
    assert [(c["text"], c["issues"], c["status"]) for c in cs] == [
        ("対応必須（◎）の自治体すべてで、クロール先が確認済みになっている。", [134, 135], "未完了")]


def test_scan_reports_open_issues_without_a_kind():
    d = {"style": "number", "milestones": [ms(7, "G", "要件定義〜実装")],
         "issues": [iss(134, None, "G", labels=["planned"]), iss(5, "REQ", "G"),
                    iss(9, None, "G", labels=["review-batch"]), iss(10, None, "G", labels=["ops"]),
                    iss(11, None, "G", labels=["maintenance"])]}
    r = scan(d, TODAY)
    assert [x["number"] for x in r["no_kind"]] == [134]
    assert "種類のない Issue" in format_scan(r)


# ---------- new-milestone が作る説明（v0.9.0） ----------

MILESTONE_TEMPLATE = (Path(__file__).resolve().parents[1] / "skills" / "plan" / "assets"
                      / "milestone-template.md").read_text(encoding="utf-8")


def test_new_milestone_template_needs_scope_and_reads_the_filled_range():
    blank = {"number": 9, "title": "ログイン機能のリリース", "state": "open", "due_on": None,
             "description": MILESTONE_TEMPLATE}
    # 未記入のテンプレートでは、タイトルの「リリース」から総合テストだけと推定されてしまう（だから対象の工程は必須）
    assert scope_of(blank) == (["ST"], "タイトルからの推定（説明に「対象の工程」を書くと確定する）")
    filled = dict(blank, description=MILESTONE_TEMPLATE.replace("## 対象の工程\n", "## 対象の工程\n- 要件定義〜実装\n", 1))
    assert scope_of(filled) == (["REQ", "BD", "DD", "IMP"], "説明の「対象の工程」")


# ---------- maintenance の Issue は分け直しを問わない（v0.9.1） ----------

def test_split_check_skips_maintenance_issues():
    from milestone_scan import split_check
    data = {"issues": [iss(5, "BD", labels=["maintenance"])], "style": "number"}
    r = split_check(data, 5)
    assert r["errors"] == [] and "maintenance" in r["warnings"][0]
    data = {"issues": [iss(5, "BD")], "style": "number"}
    assert split_check(data, 5)["errors"]


# ---------- 機能ごとの目標どうしは、スコープで区別する（#6） ----------

def feature_ms(number, title, includes=(), excludes=()):
    desc = ("## 目的\nx\n\n## 対象の工程\n- 要件定義〜総合テスト\n\n## スコープ\n### 含む\n"
            + "".join(f"- {t}\n" for t in includes or [""]) + "\n### 含まない\n"
            + "".join(f"- {t}\n" for t in excludes or [""]) + "\n## 完了条件\n- y\n")
    return {"number": number, "title": title, "state": "open", "due_on": None, "description": desc}


def feature_data(b_includes=("画像生成で三面図を作る", "VDM の組み込み"), b_excludes=()):
    return {"style": "number",
            "milestones": [feature_ms(1, "探索の完了", ["進化的探索の予算を上げた発見", "クローズドなモデルでの発見"]),
                           feature_ms(2, "VDM の実装", b_includes, b_excludes)],
            "issues": [iss(85, "REQ", "探索の完了"), iss(86, "BD", "探索の完了", parent=85),
                       iss(90, "REQ", "VDM の実装"), iss(91, "BD", None)]}


def test_feature_milestones_with_different_includes_do_not_overlap():
    r = scope_check(feature_data(), "VDM の実装", TODAY)
    assert [o["number"] for o in r["overlaps"]] == [91]       # Milestone なしの Issue だけが候補
    notes = {m["title"]: " ".join(m["notes"]) for m in scan(feature_data(), TODAY)["milestones"]}
    assert "重なる" not in notes["VDM の実装"] and "重なる" not in notes["探索の完了"]


def test_shared_or_unwritten_includes_still_overlap():
    shared = feature_data(b_includes=["クローズドなモデルでの発見と、その比較"])
    assert [o["number"] for o in scope_check(shared, "VDM の実装", TODAY)["overlaps"]] == [85, 86, 91]
    blank = feature_data(b_includes=())
    assert [o["number"] for o in scope_check(blank, "VDM の実装", TODAY)["overlaps"]] == [85, 86, 91]


def test_excludes_naming_the_other_goal_separates_them():
    d = feature_data(b_includes=(), b_excludes=["スキルの発見（「探索の完了」で扱う）"])
    assert [o["number"] for o in scope_check(d, "VDM の実装", TODAY)["overlaps"]] == [91]


# ---------- CI の時間の見込み（設定の ci_runners・ci_minutes、v0.12.0） ----------

def test_next_status_estimates_ci_time_from_runners_and_minutes():
    d = project()
    assert next_status(d, "7", TODAY)["ci"] is None          # 設定がなければ出さない
    d.update(ci_runners=1, ci_minutes=6)
    r = next_status(d, "7", TODAY)
    # 作業の Issue（Open、まとめレビュー・人の作業・人の判断を除く）1件につき PR 1本
    assert {k: r["ci"][k] for k in ("runners", "minutes", "prs", "hours", "warning", "source")} == \
        {"runners": 1, "minutes": 6, "prs": 8, "hours": 0.8, "warning": None, "source": "設定"}
    assert "- CI：runner 1 台、1 回 6 分（設定）、残りの PR 約 8 本 → CI だけで約 0.8 時間" in format_next(r)



# ---------- CI の時間を測る（v0.13.0） ----------

def job(sha, made, start, end, run_id=1):
    day = "2026-12-16T00:"
    return {"head_sha": sha, "run_id": run_id, "created_at": day + made + "Z",
            "started_at": day + start + "Z", "completed_at": day + end + "Z"}


def test_ci_times_add_up_the_jobs_of_one_push_and_take_medians():
    from milestone_scan import ci_times_from_jobs
    jobs = [job("a", "00:00", "01:00", "04:00"), job("a", "00:00", "05:00", "05:30", 2),   # test 3分 + link 0.5分
            job("b", "10:00", "10:30", "13:30"), job("c", "20:00", "24:00", "26:00")]
    assert ci_times_from_jobs(jobs) == {"run_minutes": 3.0, "wait_minutes": 2.5, "samples": 3}
    assert ci_times_from_jobs([]) is None


def test_measured_ci_time_is_used_when_ci_minutes_is_not_a_number():
    d = project()
    d.update(ci_runners=1, ci_minutes=None, ci_measured={"run_minutes": 3.0, "wait_minutes": 1.5, "samples": 9})
    r = next_status(d, "7", TODAY)
    assert r["ci"]["minutes"] == 3.0 and r["ci"]["hours"] == 0.4 and r["ci"]["wait_minutes"] == 1.5
    text = format_next(r)
    assert "1 回 3 分（直近の PR の CI を測った値）、runner の待ちの中央値 1.5 分" in text
    d.update(ci_minutes=6)   # 設定に数があれば、それを使う
    assert next_status(d, "7", TODAY)["ci"]["minutes"] == 6


def test_measure_ci_uses_a_fresh_cache(tmp_path, monkeypatch):
    import milestone_scan as M
    cache = tmp_path / "ci.json"
    cache.write_text('{"run_minutes": 2.0, "wait_minutes": null, "samples": 4}')
    monkeypatch.setattr(M, "_gh", lambda *a: (_ for _ in ()).throw(AssertionError("呼ばない")))
    assert M.measure_ci("o/r", cache=cache)["run_minutes"] == 2.0
    calls = []

    def fake(*args):
        calls.append(args)
        if "jobs" in args[1]:
            return '{"jobs": [{"conclusion": "success", "created_at": "2026-12-16T00:00:00Z", ' \
                   '"started_at": "2026-12-16T00:01:00Z", "completed_at": "2026-12-16T00:03:00Z"}]}'
        return '{"workflow_runs": [{"id": 1, "head_sha": "a"}]}'
    monkeypatch.setattr(M, "_gh", fake)
    assert M.measure_ci("o/r", cache=cache, max_age=0) == {"run_minutes": 2.0, "wait_minutes": 1.0, "samples": 1}
    assert len(calls) == 2
