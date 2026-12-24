"""skills/workflow/scripts/decisions.py のテスト（GitHub には接続しない）。"""
import json
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[1] / "skills" / "workflow" / "scripts"
sys.path.insert(0, str(SCRIPTS))
import decisions as D  # noqa: E402

TEMPLATE = (Path(__file__).resolve().parents[1] / "skills" / "setup" / "assets" / ".github" / "ISSUE_TEMPLATE"
            / "decision.md").read_text(encoding="utf-8").split("---", 2)[2]


def com(body, at, url=None):
    return {"body": body, "createdAt": at, "url": url or f"https://x/c/{at}"}


def issue(n, labels=(), body="", comments=(), state="OPEN", milestone="M1", title=None):
    return {"number": n, "title": title or f"Issue {n}", "labels": [{"name": x} for x in labels], "body": body,
            "comments": list(comments), "state": state, "milestone": {"title": milestone} if milestone else None,
            "url": f"https://x/issues/{n}"}


def decision_body(question="", options=("", ""), blocks="#", conclusion=""):
    return (f"> 規模: 小\n\n## 問い\n- {question}\n\n## 選択肢と、それぞれの影響\n- A: {options[0]}\n- B: {options[1]}\n\n"
            f"## 決まらないと止まる Issue\n<!-- 登録する -->\n- {blocks}\n\n## 結論\n<!-- 書いて閉じる -->\n{conclusion}\n")


def ask(key, kind="decision", items=1, at="2026-12-15T01:00:00Z", **kw):
    return com(D.ask_body(key, kind, items, "## 判断のお願い\n### 1. どちらにするか", **kw), at)


# ---------- 本文を読む ----------

def test_empty_template_has_nothing_filled():
    f = D.decision_fields({"body": TEMPLATE})
    assert f == {"question": "", "options": "", "blocks": [], "conclusion": ""}


def test_decision_fields_read_question_options_blocks_and_conclusion():
    f = D.decision_fields({"body": decision_body("API を同期にするか", ("同期", "非同期"), "#15、#16", "A にする")})
    assert "API を同期" in f["question"] and "非同期" in f["options"]
    assert f["blocks"] == [15, 16] and f["conclusion"] == "A にする"


def test_answers_accept_numbered_unnumbered_fullwidth_and_bold():
    text = "決定: A\n**決定 2**：B（ただし期限は延ばす）\n決定 3 : \n決定2: C"
    assert D.answers_in(text) == {"1": "A", "2": "C"}


def test_batch_assumptions_skip_checked_and_none():
    body = ("## 確認する PR\n"
            "- [ ] PR #12 T-0010 [DD] 設計\n  - 仮定：上限は 100 件とした\n"
            "- [x] PR #13 T-0011 [IMP] 実装\n  - 仮定：再試行は3回\n"
            "- [ ] PR #14 T-0012 [IMP] 実装\n  - 仮定：なし\n"
            "- [ ] PR #15 T-0013 [BD] 基本\n  - DD のレビューの観点\n  - 仮定：外部 API は v2\n")
    got = D.batch_assumptions({"body": body})
    assert [(x["pr"], x["assumption"]) for x in got] == [(12, "上限は 100 件とした"), (15, "外部 API は v2")]


# ---------- 問いと答えの状態 ----------

def test_ask_without_reply_is_waiting_and_key_increments():
    i = issue(5, ["decision"], decision_body("q", ("a", "b")), [ask("5-1")])
    a = D.asks_of(i)
    assert [(x["key"], x["state"]) for x in a] == [("5-1", "waiting")]
    assert D.next_key(5, i["comments"]) == "5-2"


def test_human_reply_with_decision_line_is_answered_and_marked_comments_are_not_replies():
    team_claim = com("<!-- testfirst-team:claim team=a member=b -->\n予約", "2026-12-15T02:00:00Z")
    i = issue(5, ["decision"], "", [ask("5-1", items=2), team_claim,
                                     com("決定 1: A\n決定 2: B（来月から）", "2026-12-15T03:00:00Z")])
    a = D.asks_of(i)[0]
    assert a["state"] == "answered" and a["answers"] == {"1": "A", "2": "B（来月から）"}
    assert len(a["replies"]) == 1


def test_partial_replied_and_applied_states():
    base = [ask("5-1", items=2)]
    assert D.asks_of(issue(5, comments=base + [com("決定 1: A", "2026-12-15T03:00:00Z")]))[0]["state"] == "partial"
    assert D.asks_of(issue(5, comments=base + [com("A でいいと思う", "2026-12-15T03:00:00Z")]))[0]["state"] == "replied"
    done = base + [com("決定 1: A\n決定 2: B", "2026-12-15T03:00:00Z"),
                   com(D.applied_body("5-1", "反映しました"), "2026-12-15T04:00:00Z")]
    assert D.asks_of(issue(5, comments=done))[0]["state"] == "applied"


def test_replies_belong_to_the_latest_ask_before_them():
    cs = [ask("5-1", at="2026-12-15T01:00:00Z"), com("決定: A", "2026-12-15T02:00:00Z"),
          ask("5-2", at="2026-12-15T03:00:00Z")]
    a = D.asks_of(issue(5, comments=cs))
    assert [(x["key"], x["state"]) for x in a] == [("5-1", "answered"), ("5-2", "waiting")]


def test_ask_body_carries_marker_and_how_to_answer():
    b = D.ask_body("7-1", "assumption", 2, "本文", prs=[12, 15], issues=[3])
    assert b.startswith("<!-- testfirst-decision:ask key=7-1 kind=assumption items=2 prs=12,15 issues=3 -->")
    assert "`決定 1: A`" in b and "/testfirst-waterfall:makedecision" in b
    assert D.marks([{"body": b}])[0]["prs"] == "12,15"


def test_all_recommended_fills_every_item_and_single_answers_win():
    def state(text, items=3):
        a = D.asks_of(issue(5, comments=[ask("5-1", items=items), com(text, "2026-12-15T03:00:00Z")]))[0]
        return a["state"], a["answers"]
    ok = "推奨どおり"
    assert state("決定: すべて推奨どおり") == ("answered", {"1": ok, "2": ok, "3": ok})
    assert state("決定 2: B\n決定：推奨どおりでお願いします。") == ("answered", {"1": ok, "2": "B", "3": ok})
    assert state("決定 1: B\n決定: すべて推奨どおり")[1] == {"1": "B", "2": ok, "3": ok}
    assert state("決定: 推奨どおり", items=1) == ("answered", {"1": ok})
    assert state("決定: 推奨どおり、ただし2は保留")[0] == "partial"
    assert state("決定 1: 推奨どおり")[0] == "partial"


GOOD = ("## 決めてほしいこと（2件）\n\n### 1. API を同期にしますか？\n今は決まっていません。\n\n"
        "- **A（推奨）：同期** — 速い\n- **B：非同期** — 遅い\n\n**推奨の理由**：簡単\n\n"
        "### 2. 上限を付けますか？\n負荷の心配があります。\n- A（推奨）：付ける\n- B：付けない\n")


def test_ask_problems():
    assert D.ask_problems(GOOD, 2) == []
    assert "--items の数（3）" in D.ask_problems(GOOD, 3)[0]
    assert any("1つだけ" in x for x in D.ask_problems(GOOD.replace("- **B：非", "- **B（推奨）：非"), 2))
    assert any("2つ以上" in x for x in D.ask_problems(GOOD.replace("- B：付けない\n", ""), 2))
    assert any(x.startswith("1: 選択肢の前に") for x in D.ask_problems(GOOD.replace("今は決まっていません。", ""), 2))


def test_example_in_asking_md_passes_the_check():
    text = (SCRIPTS.parent / "references" / "asking.md").read_text(encoding="utf-8")
    assert D.ask_problems(text.split("```markdown\n")[1].split("\n```")[0], 1) == []


def test_footer_lines_are_not_the_conclusion():
    f = D.decision_fields({"body": TEMPLATE.replace("\n---\n> 規模", "B にする\n\n---\n> 規模")})
    assert f["conclusion"] == "B にする"


# ---------- 一覧 ----------

def test_collect_sorts_candidates_pending_and_waiting():
    issues = [
        issue(1, ["decision"], decision_body("q1", ("a", "b"), "#9")),                      # 候補
        issue(2, ["decision"], TEMPLATE),                                                     # 候補（本文が足りない）
        issue(3, ["decision"], decision_body("q3", ("a", "b"), conclusion="B にした")),      # 結論が本文に
        issue(4, ["decision"], decision_body("q4", ("a", "b")), state="CLOSED"),             # 結論なしで閉じた
        issue(5, ["decision"], decision_body("q5", ("a", "b")), [ask("5-1")]),               # 答え待ち
        issue(6, ["decision"], decision_body("q6", ("a", "b")), [ask("6-1"), com("決定: B", "2026-12-15T05:00:00Z")]),
        issue(7, ["decision"], decision_body("q7", ("a", "b"), conclusion="A"), state="CLOSED",
              comments=[com(D.applied_body("7-0", "済"), "2026-12-15T05:00:00Z")]),        # 反映済み
        issue(8, ["phase:dd"], "設計"),
    ]
    r = D.collect(issues)
    assert [(c["issue"], c["thin"]) for c in r["candidates"]] == [(1, False), (2, True)]
    assert r["candidates"][0]["blocks"] == [9]
    assert [(p["issue"], p["key"], p["state"]) for p in r["pending"]] == \
        [(3, "3-0", "answered"), (4, "4-0", "closed"), (6, "6-1", "answered")]
    assert [w["issue"] for w in r["waiting"]] == [5]
    text = D.format_collect(r)
    assert "反映を待つ判断（3）" in text and "本文が足りない" in text and "止まる: #9" in text


def test_collect_asks_assumptions_once_per_pr_and_filters_milestone():
    body = "- [ ] PR #12 T [DD] x\n  - 仮定：上限 100\n- [ ] PR #13 T [DD] y\n  - 仮定：v2\n"
    batch = issue(20, ["review-batch"], body, [ask("20-1", kind="assumption", prs=[12])])
    other = issue(21, ["decision"], decision_body("q", ("a", "b")), milestone="M2")
    r = D.collect([batch, other], milestone="M1")
    assert len(r["candidates"]) == 1
    assert [x["pr"] for x in r["candidates"][0]["assumptions"]] == [13]


def test_collect_adds_overlaps_not_yet_asked():
    i = issue(30, ["phase:bd"], "")
    j = issue(31, ["phase:bd"], "", [ask("31-1", kind="overlap")])
    ov = [{"number": 30, "title": "x", "current": "M1", "other": ["M2"], "milestone": "M1", "reason": "r"},
          {"number": 31, "title": "y", "current": "M1", "other": ["M2"], "milestone": "M1", "reason": "r"}]
    r = D.collect([i, j], ov)
    assert [(c["issue"], c["kind"]) for c in r["candidates"]] == [(30, "overlap")]
    assert "「M1」か「M2」か" in D.format_collect(r)


def test_decision_with_open_ask_is_not_also_pending_from_body():
    i = issue(5, ["decision"], decision_body("q", ("a", "b"), conclusion="A"), [ask("5-1")])
    r = D.collect([i])
    assert r["pending"] == [] and [w["key"] for w in r["waiting"]] == ["5-1"]


# ---------- gh を使うコマンド（偽の gh） ----------

FAKE_GH = r'''#!/usr/bin/env python3
import json, os, re, sys
db_path = os.environ["FAKE_GH_DB"]
db = json.load(open(db_path))
a = sys.argv[1:]
def save(): json.dump(db, open(db_path, "w"))
if a[:2] == ["repo", "view"]:
    print("o/r"); sys.exit(0)
if a[:2] == ["issue", "view"]:
    print(json.dumps({"comments": db["comments"].get(a[2], [])})); sys.exit(0)
if a[:2] == ["issue", "list"]:
    state = a[a.index("--state") + 1]
    out = [dict(i, comments=db["comments"].get(str(i["number"]), [])) for i in db["issues"]
           if i["state"].lower() == state]
    print(json.dumps(out)); sys.exit(0)
if a[0] == "api" and a[1:3] == ["-X", "POST"]:
    m = re.match(r"repos/o/r/issues/(\d+)/comments", a[3])
    db["n"] += 1
    c = {"body": sys.stdin.read(), "createdAt": "2026-12-15T%02d:00:00Z" % db["n"], "html_url": "https://x/%d" % db["n"]}
    db["comments"].setdefault(m.group(1), []).append(c); save(); print(json.dumps(c)); sys.exit(0)
sys.stderr.write("unexpected: %r\n" % (sys.argv,)); sys.exit(1)
'''


@pytest.fixture
def fakegh(tmp_path):
    bindir = tmp_path / "bin"
    bindir.mkdir()
    gh = bindir / "gh"
    gh.write_text(FAKE_GH, encoding="utf-8")
    gh.chmod(0o755)
    db = tmp_path / "db.json"
    db.write_text(json.dumps({"n": 0, "comments": {},
                              "issues": [issue(5, ["decision"], decision_body("q", ("a", "b")))]}), encoding="utf-8")
    env = {**__import__("os").environ, "PATH": f"{bindir}:" + __import__("os").environ["PATH"], "FAKE_GH_DB": str(db)}

    def call(*args):
        return subprocess.run([sys.executable, str(SCRIPTS / "decisions.py"), *args], cwd=tmp_path,
                              capture_output=True, text=True, env=env)
    call.db = lambda: json.loads(db.read_text(encoding="utf-8"))
    call.tmp = tmp_path
    return call


def test_ask_answer_apply_flow(fakegh):
    body = fakegh.tmp / "ask.md"
    body.write_text("### 1. q", encoding="utf-8")
    r = fakegh("ask", "5", "--kind", "decision", "--body-file", str(body))
    assert r.returncode == 2 and "書き込んでいません" in r.stderr and not fakegh.db()["comments"].get("5")
    body.write_text(GOOD.split("### 2.")[0], encoding="utf-8")
    r = fakegh("collect", "--no-overlaps", "--json")
    assert r.returncode == 0, r.stderr
    assert [c["issue"] for c in json.loads(r.stdout)["candidates"]] == [5]
    r = fakegh("ask", "5", "--kind", "decision", "--body-file", str(body), "--json")
    assert r.returncode == 0, r.stderr
    assert json.loads(r.stdout)["key"] == "5-1"
    r = fakegh("collect", "--no-overlaps", "--json")
    assert json.loads(r.stdout)["candidates"] == [] and len(json.loads(r.stdout)["waiting"]) == 1
    db = fakegh.db()                                     # 人が答える
    db["comments"]["5"].append({"body": "決定: B", "createdAt": "2026-12-15T09:00:00Z"})
    Path(fakegh.tmp / "db.json").write_text(json.dumps(db), encoding="utf-8")
    pending = json.loads(fakegh("collect", "--no-overlaps", "--json").stdout)["pending"]
    assert [(p["key"], p["answers"]) for p in pending] == [("5-1", {"1": "B"})]
    assert fakegh("applied", "5", "--key", "5-9", "--body-file", str(body)).returncode == 2
    assert fakegh("applied", "5", "--key", "5-1", "--body-file", str(body)).returncode == 0
    assert fakegh("applied", "5", "--key", "5-1", "--body-file", str(body)).returncode == 2   # 二度目
    r = json.loads(fakegh("collect", "--no-overlaps", "--json").stdout)
    assert r["pending"] == [] and r["waiting"] == []


def test_overlap_choices_name_the_current_and_the_checked_goal_once():
    # scope_check は、ほかの目標に付いた Issue の other に今の目標を入れる（#6 の「X か X か」）
    o = {"number": 85, "title": "x", "current": "SOTA", "other": ["SOTA"], "milestone": "探索", "reason": "r"}
    r = D.collect([issue(85, ["phase:req"], "", milestone="SOTA")], [o])
    assert r["candidates"][0]["choices"] == ["SOTA", "探索"]
    assert "「SOTA」か「探索」か" in D.format_collect(r)
    none = {"number": 91, "current": None, "other": ["A", "B"], "milestone": "B"}
    assert D.overlap_choices(none) == ["Milestone なし", "B", "A"]


# ---------- チャットで受けた答え ----------

def test_chat_answer_note_counts_as_the_answer_to_its_own_ask():
    note = com(D.answer_body("5-1", "決定: A（案のとおりに書き換える）"), "2026-12-15T03:00:00Z")
    first, second = D.asks_of(issue(5, comments=[ask("5-1"), ask("5-2", at="2026-12-15T02:00:00Z"), note]))
    assert first["state"] == "answered" and first["answers"] == {"1": "A（案のとおりに書き換える）"}
    assert second["state"] == "waiting"


def test_later_human_reply_wins_over_chat_note():
    note = com(D.answer_body("5-1", "決定: A"), "2026-12-15T02:00:00Z")
    a, = D.asks_of(issue(5, comments=[ask("5-1"), note, com("決定: B", "2026-12-15T03:00:00Z")]))
    assert a["answers"] == {"1": "B"}


def test_answer_problems():
    assert D.answer_problems("決定: すべて推奨どおり", 3) == []
    assert D.answer_problems("決定 1: A\n決定 2: B", 2) == []
    assert "行がありません" in D.answer_problems("それでいいです", 1)[0]
    assert "項目 3" in D.answer_problems("決定 3: A", 2)[0]
    assert "印" in D.answer_problems("<!-- testfirst-decision:ask key=1-1 -->\n決定: A", 1)[0]


def test_answer_command_writes_only_for_an_open_ask(fakegh):
    body, ans = fakegh.tmp / "ask.md", fakegh.tmp / "answer.md"
    body.write_text(GOOD.split("### 2.")[0], encoding="utf-8")
    ans.write_text("決定: A（今回は作らない）", encoding="utf-8")
    assert fakegh("answer", "5", "--key", "5-1", "--body-file", str(ans)).returncode == 2      # まだ聞いていない
    assert fakegh("ask", "5", "--kind", "decision", "--body-file", str(body)).returncode == 0
    r = fakegh("answer", "5", "--key", "5-1", "--body-file", str(ans))
    assert r.returncode == 0, r.stderr
    pending = json.loads(fakegh("collect", "--no-overlaps", "--json").stdout)["pending"]
    assert [(p["key"], p["answers"]) for p in pending] == [("5-1", {"1": "A（今回は作らない）"})]
    assert fakegh("applied", "5", "--key", "5-1", "--body-file", str(ans)).returncode == 0
    assert fakegh("answer", "5", "--key", "5-1", "--body-file", str(ans)).returncode == 2      # 反映済み
