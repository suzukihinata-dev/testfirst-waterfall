"""scripts/sync_project.py のテスト（GitHub には接続しない）。"""
import json
import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import sync_project as S  # noqa: E402

REPO = "o/r"


def issue(n, labels=(), body="", state="open", assignees=(), title=None, **kw):
    return {"number": n, "title": title or f"Issue {n}", "state": state, "body": body, "node_id": f"I{n}",
            "labels": [{"name": x} for x in labels], "assignees": [{"login": a} for a in assignees],
            "milestone": None, **kw}


def status(i, others=(), in_pr=()):
    return S.status_of(i, {x["number"]: x for x in [i, *others]}, set(in_pr))


# ---------- 状態の決め方 ----------

@pytest.mark.parametrize("i, in_pr, want", [
    (issue(1, ["phase:imp"]), (), "着手できる"),
    (issue(1, ["phase:imp"], assignees=["a"]), (), "作業中"),
    (issue(1, ["phase:imp"], assignees=["a"]), (1,), "確認中"),
    (issue(1, ["phase:bd", "blocked-by-upstream"], assignees=["a"]), (), "待ち"),
    (issue(1, ["decision"]), (), "人の対応待ち"),
    (issue(1, ["review-batch"], assignees=["a"]), (), "人の対応待ち"),
    (issue(1, ["ops"]), (), "人の対応待ち"),
    (issue(1, ["decision"], state="closed"), (), "完了"),
])
def test_status(i, in_pr, want):
    assert status(i, in_pr=in_pr) == want


def test_blocked_issue_waits_until_the_other_is_closed():
    i = issue(1, ["ops"], blocked_by=[2])
    assert status(i, [issue(2)]) == "待ち"
    assert status(i, [issue(2, state="closed")]) == "人の対応待ち"


def test_note_names_what_it_waits_for():
    i, j = issue(1, body="> 依存: #2"), issue(2, title="[IMP] ログイン画面")
    assert S.note_of(i, {1: i, 2: j}) == "#2 ログイン画面 を待っている"
    child = issue(4, ["blocked-by-upstream"], parent_number=2)
    assert S.note_of(child, {2: j, 4: child}) == "#2 ログイン画面 を待っている"
    long = issue(2, title="あ" * 40)
    assert S.note_of(i, {1: i, 2: long}) == "#2 " + "あ" * 23 + "… を待っている"
    assert S.note_of(issue(3, state="closed", state_reason="not_planned"), {}) == "やらないことにした"


def test_plan_adds_open_only_and_changes_only_differences():
    a = issue(1, ["phase:imp"], "> 規模: 小")
    old = issue(2, ["phase:dd"], state="closed")
    on_board = issue(3, ["phase:dd"], state="closed")
    same = issue(4, ["phase:req"])
    pr = {**issue(5), "pull_request": {}}
    items = {3: {"id": "x3", "values": {"status": "作業中", "工程": "詳細設計", "規模": "", "補足": ""}},
             4: {"id": "x4", "values": {"status": "着手できる", "工程": "要件定義", "規模": "", "補足": ""}}}
    add, changes = S.plan([a, old, on_board, same, pr], [], items)
    assert [i["number"] for i in add] == [1]
    assert changes == {1: {"status": "着手できる", "工程": "実装", "規模": "小"}, 3: {"status": "完了"}}


# ---------- 偽の GitHub ----------

class Fake:
    """GraphQL の代わり。mutation を記録し、ボードの状態を持つ。"""

    def __init__(self, status_options=("Todo", "In Progress", "Done"), total=0, items=()):
        self.fields = {"Status": list(status_options), "Title": None}
        self.views, self.total, self.items, self.calls = ["View 1"], total, list(items), []
        self.fail = set()

    def project(self):
        nodes = [{"id": f"F-{n}", "name": n, **({"options": [{"id": f"{n}/{o}", "name": o} for o in opts]} if opts else {})}
                 for n, opts in self.fields.items()]
        return {"id": "P", "number": 7, "title": "r", "url": "https://x/7", "fields": {"nodes": nodes},
                "views": {"nodes": [{"name": v} for v in self.views]}, "items": {"totalCount": self.total}}

    def __call__(self, query, variables, token):
        if query.startswith("mutation"):
            out = {}
            for k, name in re.findall(r"m(\d+): (\w+)\(", query):
                inp = variables[f"i{k}"]
                if name in self.fail:
                    raise RuntimeError("だめ")
                self.calls.append((name, inp))
                names = [o["name"] for o in inp.get("singleSelectOptions") or []] or None
                if name == "createProjectV2Field":
                    self.fields[inp["name"]] = names
                elif name == "updateProjectV2Field":
                    self.fields["Status"] = names
                elif name == "createProjectV2View":
                    self.views.append(inp["name"])
                out[f"m{k}"] = {"projectV2": {"number": 7}, "projectV2View": {"id": "V"},
                                "item": {"id": f"new-{inp.get('contentId')}"}}
            return out
        if "projectV2(number" in query:
            return {"repositoryOwner": {"projectV2": self.project()}}
        if "items(first: 100" in query:
            return {"node": {"items": {"pageInfo": {"hasNextPage": False}, "nodes": self.items}}}
        return {"repository": {"id": "R"}, "repositoryOwner": {"id": "O"}}

    def names(self):
        return [c[0] for c in self.calls]


@pytest.fixture
def use(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    (tmp_path / S.CONFIG).write_text(json.dumps({"review": "self", "project": None}), encoding="utf-8")
    for k in ("GITHUB_ACTIONS", "PROJECT_TOKEN"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("GITHUB_REPOSITORY", REPO)

    def install(fake, issues=(), pulls=()):
        monkeypatch.setattr(S.gt, "_graphql", fake)
        monkeypatch.setattr(S.gt, "fetch_issues", lambda *a: list(issues))
        monkeypatch.setattr(S.gt, "fetch_pulls", lambda *a: list(pulls))
        monkeypatch.setattr(S.gt, "fetch_relations", lambda *a: {})
        monkeypatch.setenv("PROJECT_TOKEN", "t")
        return fake
    return install


def ready_fake(**kw):
    f = Fake([o[0] for o in S.STATUS_OPTIONS], **kw)
    f.fields.update({"工程": [o[0] for o in S.PHASE_OPTIONS], "規模": ["小", "中", "大"], "補足": None})
    return f


def test_init_creates_board_and_is_repeatable(use, capsys):
    f = use(Fake())
    assert S.main(["init", "--title", "開発"]) == 0
    assert f.fields["Status"] == [o[0] for o in S.STATUS_OPTIONS]
    assert {"工程", "規模", "補足"} <= set(f.fields) and S.OWN_STATUS not in f.fields
    assert f.views == ["View 1", "ボード", "人の対応待ち"]
    assert ("updateProjectV2View", {"viewId": "V", "filter": 'status:"人の対応待ち"'}) in f.calls
    cfg = json.loads(Path(S.CONFIG).read_text(encoding="utf-8"))
    assert cfg == {"review": "self", "project": {"owner": "o", "number": 7}}
    f.calls.clear()
    assert S.main(["init"]) == 0
    assert f.names() == ["linkProjectV2ToRepository"]


def test_init_does_not_touch_status_of_a_board_in_use(use):
    f = use(Fake(total=3))
    assert S.main(["init", "--number", "7"]) == 0
    assert f.fields["Status"] == ["Todo", "In Progress", "Done"]
    assert f.fields[S.OWN_STATUS] == [o[0] for o in S.STATUS_OPTIONS]
    assert "createProjectV2" not in f.names()


def test_init_continues_when_views_cannot_be_made(use, capsys):
    f = use(Fake())
    f.fail = {"createProjectV2View"}
    assert S.main(["init"]) == 0
    assert "同期には影響しません" in capsys.readouterr().err


def set_project():
    S.write_config("o", 7)


def test_sync_adds_updates_and_clears(use):
    node = {"id": "x2", "content": {"number": 2, "repository": {"nameWithOwner": REPO}},
            "status": {"name": "待ち"}, "phase": {"name": "実装"}, "size": None, "note": {"text": "古い"}}
    other = {"id": "z", "content": {"number": 1, "repository": {"nameWithOwner": "o/other"}}}
    f = use(ready_fake(items=[node, other, {"id": "draft", "content": {}}]),
            [issue(1, ["phase:req"]), issue(2, ["phase:imp"])],
            [{"body": "Closes #2", "head": {"ref": "x"}}])
    set_project()
    assert S.main(["sync"]) == 0
    assert f.calls[0] == ("addProjectV2ItemById", {"projectId": "P", "contentId": "I1"})
    got = {(c["itemId"], c["fieldId"]): (n, c.get("value")) for n, c in f.calls[1:]}
    assert got == {
        ("new-I1", "F-Status"): ("updateProjectV2ItemFieldValue", {"singleSelectOptionId": "Status/着手できる"}),
        ("new-I1", "F-工程"): ("updateProjectV2ItemFieldValue", {"singleSelectOptionId": "工程/要件定義"}),
        ("x2", "F-Status"): ("updateProjectV2ItemFieldValue", {"singleSelectOptionId": "Status/確認中"}),
        ("x2", "F-補足"): ("clearProjectV2ItemFieldValue", None),
    }


def test_sync_dry_run_writes_nothing_and_large_sync_is_batched(use, capsys):
    f = use(ready_fake(), [issue(n, ["phase:imp"]) for n in range(1, 46)])
    set_project()
    assert S.main(["sync", "--dry-run"]) == 0
    assert f.calls == [] and "追加 45 件" in capsys.readouterr().out
    assert S.main(["sync"]) == 0
    assert f.names().count("addProjectV2ItemById") == 45


def test_sync_without_board_or_token(use, monkeypatch, capsys):
    use(ready_fake())
    assert S.main(["sync", "--if-configured"]) == 0
    assert S.main(["sync"]) == 2
    set_project()
    monkeypatch.delenv("PROJECT_TOKEN")
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    assert S.main(["sync", "--if-configured"]) == 0
    assert "PROJECT_TOKEN がない" in capsys.readouterr().out


def test_missing_scope_tells_how_to_fix(use, monkeypatch, capsys):
    use(ready_fake())
    set_project()

    def deny(*a):
        raise RuntimeError("Your token has not been granted the required scopes to execute this query.")
    monkeypatch.setattr(S.gt, "_graphql", deny)
    assert S.main(["sync"]) == 2
    assert "gh auth refresh -h github.com -s project" in capsys.readouterr().err
