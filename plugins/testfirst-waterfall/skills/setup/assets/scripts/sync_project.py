#!/usr/bin/env python3
"""GitHub Projects のボードを用意し（init）、Issue の状態を写す（sync）。

正は Issue。ボードは見るためのもので、写すのは Issue → ボードの一方向だけ（ボードでの手の変更は次の sync で戻る）。
ボードの項目:
- 状態（Status、または「進み具合」）
    人の対応待ち … ラベル decision（人が決める）・ops（人の作業。先に終わるものが済んでいるとき）・review-batch
    着手できる   … 待つものがなく、担当もいない
    作業中       … 担当がいる
    確認中       … その Issue を閉じる PR が Open（CI かレビューを待っている）
    待ち         … ほかの Issue か上流の工程が終わるのを待っている（相手は「補足」に出る）
    完了         … 閉じた
- 工程、規模、補足（何を待っているか。やらないと決めた Issue はその旨）
載せるのは Open な Issue。載せたあとで閉じた Issue は「完了」にして残す。手で足したほかのリポジトリの項目や下書きには触らない。

使い方:
  python3 scripts/sync_project.py init [--title 名前] [--owner 持ち主] [--number 既存の番号]
  python3 scripts/sync_project.py sync [--dry-run] [--if-configured]

トークンは環境変数 PROJECT_TOKEN、なければ gh の認証を使う。どちらも `project` の権限が要る
（gh auth refresh -s project）。Actions の GITHUB_TOKEN では Projects を読み書きできない。
標準ライブラリだけで動く。
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import urllib.error
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gen_tasks as gt  # noqa: E402

CONFIG = ".testfirst-waterfall.json"
HUMAN, READY, DOING, CHECKING, WAITING, DONE = (
    "人の対応待ち", "着手できる", "作業中", "確認中", "待ち", "完了")
STATUS_OPTIONS = [
    (HUMAN, "RED", "人が決める・行う・確認する。ここにあるものは AI が進められない"),
    (READY, "GREEN", "待つものがなく、すぐ始められる"),
    (DOING, "BLUE", "担当が進めている"),
    (CHECKING, "PURPLE", "PR ができていて、CI かレビューを待っている"),
    (WAITING, "GRAY", "ほかの Issue が終わるのを待っている（相手は「補足」）"),
    (DONE, "YELLOW", "閉じた"),
]
PHASE_NAMES = {"REQ": "要件定義", "BD": "基本設計", "DD": "詳細設計", "IMP": "実装", "ST": "総合テスト",
               "DECISION": "人の判断", "OPS": "人の作業", "REVIEW": "まとめレビュー", "TASK": "日々のタスク"}
MAINTENANCE = "保守"
PHASE_OPTIONS = [(n, "GRAY", "") for n in [*PHASE_NAMES.values(), MAINTENANCE]]
SIZE_OPTIONS = [("小", "GRAY", "半日"), ("中", "GRAY", "1日"), ("大", "GRAY", "2日")]
STATUS, OWN_STATUS, PHASE, SIZE, NOTE = "Status", "進み具合", "工程", "規模", "補足"
DEFAULT_STATUS = {"Todo", "In Progress", "Done"}
BATCH = 20   # 1回の mutation にまとめる変更の数


class ProjectError(RuntimeError):
    """利用者に直し方を示して終わるエラー。"""


# ---------- Issue からボードの値を決める ----------

def status_of(issue: dict, by_num: dict[int, dict], in_pr: set[int]) -> str:
    if issue["state"] != "open":
        return DONE
    phase = gt.phase_of(issue)
    if phase in ("DECISION", "REVIEW"):
        return HUMAN
    if issue["number"] in in_pr:
        return CHECKING
    if gt.wait_note(issue, by_num):
        return WAITING
    if phase == "OPS":
        return HUMAN
    return DOING if issue.get("assignees") else READY


def note_of(issue: dict, by_num: dict[int, dict]) -> str:
    if issue["state"] != "open":
        return "やらないことにした" if issue.get("state_reason") == "not_planned" else ""
    note = gt.wait_note(issue, by_num) or ""
    if note.startswith("待ち: "):
        nums = [int(n) for n in gt.ISSUE_REF_RE.findall(note)]
    elif note == "上流待ち" and issue.get("parent_number") in by_num:
        nums = [issue["parent_number"]]
    else:
        return note
    return "、".join(f"#{n} {_short_title(by_num[n])}" for n in nums) + " を待っている"


def _short_title(issue: dict, limit: int = 24) -> str:
    title = gt.TITLE_PREFIX_RE.sub("", issue["title"]).strip()
    return title if len(title) <= limit else title[:limit - 1] + "…"


def values_of(issue: dict, by_num: dict[int, dict], in_pr: set[int]) -> dict[str, str]:
    """ボードに写す値。空文字は「空にする」。"""
    size = gt.SIZE_RE.search(issue.get("body") or "")
    maintenance = "maintenance" in gt._labels(issue)
    return {"status": status_of(issue, by_num, in_pr),
            PHASE: MAINTENANCE if maintenance else PHASE_NAMES.get(gt.phase_of(issue), ""),
            SIZE: size.group(1) if size else "",
            NOTE: note_of(issue, by_num)}


def plan(issues: list[dict], pulls: list[dict], items: dict[int, dict]) -> tuple[list[dict], dict[int, dict]]:
    """(ボードに足す Issue, 番号 → 変える値)。items は番号 → 今のボードの値。"""
    issues = [i for i in issues if "pull_request" not in i]
    by_num = {i["number"]: i for i in issues}
    in_pr = {n for p in pulls for n in gt._linked_issue(p)}
    add = [i for i in issues if i["state"] == "open" and i["number"] not in items]
    changes = {}
    for i in issues:
        n = i["number"]
        if n not in items and i["state"] != "open":
            continue
        now = items.get(n, {}).get("values", {})
        diff = {k: v for k, v in values_of(i, by_num, in_pr).items() if v != (now.get(k) or "")}
        if diff:
            changes[n] = diff
    return add, changes


# ---------- GitHub ----------

def _gh(*args: str) -> str:
    try:
        r = subprocess.run(["gh", *args], capture_output=True, text=True)
    except FileNotFoundError as e:
        raise ProjectError("gh コマンドがありません。インストールするか、PROJECT_TOKEN と GITHUB_REPOSITORY を設定してください。") from e
    if r.returncode:
        raise ProjectError(r.stderr.strip() or f"gh {' '.join(args)} が失敗しました")
    return r.stdout.strip()


def api(query: str, variables: dict, token: str) -> dict:
    try:
        return gt._graphql(query, variables, token)
    except urllib.error.HTTPError as e:
        raise ProjectError(f"GitHub の API が {e.code} を返しました。トークンが有効かを確かめてください。") from e
    except urllib.error.URLError as e:
        raise ProjectError(f"GitHub に接続できません: {e.reason}") from e
    except RuntimeError as e:
        msg = str(e)
        if "scope" in msg.lower() or "not accessible" in msg.lower():
            raise ProjectError("トークンに Projects の権限（project）がありません。次を実行して、ブラウザで許可してください:\n"
                               "  gh auth refresh -h github.com -s project\n"
                               "（Actions では、project と repo の権限を付けたトークンを secret の PROJECT_TOKEN に入れます）") from e
        raise ProjectError(msg) from e


PROJECT_FIELDS = """
id number title url
fields(first: 50) { nodes {
  __typename
  ... on ProjectV2FieldCommon { id name }
  ... on ProjectV2SingleSelectField { options { id name } }
} }
views(first: 50) { nodes { name } }
items(first: 1) { totalCount }
"""
OWNER_QUERY = """
query($owner: String!, $name: String!, $login: String!) {
  repository(owner: $owner, name: $name) { id }
  repositoryOwner(login: $login) { id }
}"""
PROJECT_QUERY = """
query($login: String!, $number: Int!) {
  repositoryOwner(login: $login) { ... on ProjectV2Owner { projectV2(number: $number) { %s } } }
}""" % PROJECT_FIELDS


def _select(alias: str, name: str) -> str:
    return (f'{alias}: fieldValueByName(name: {json.dumps(name, ensure_ascii=False)}) '
            "{ ... on ProjectV2ItemFieldSingleSelectValue { name } ... on ProjectV2ItemFieldTextValue { text } }")


def items_query(status_field: str) -> str:
    return """
query($id: ID!, $after: String) {
  node(id: $id) { ... on ProjectV2 { items(first: 100, after: $after) {
    pageInfo { hasNextPage endCursor }
    nodes { id content { ... on Issue { number repository { nameWithOwner } } } %s %s %s %s }
  } } }
}""" % (_select("status", status_field), _select("phase", PHASE), _select("size", SIZE), _select("note", NOTE))


def get_project(owner: str, number: int, token: str) -> dict:
    data = api(PROJECT_QUERY, {"login": owner, "number": number}, token)
    p = (data.get("repositoryOwner") or {}).get("projectV2")
    if not p:
        raise ProjectError(f"{owner} の Projects に番号 {number} がありません。")
    return p


def fields_of(project: dict) -> dict[str, dict]:
    return {f["name"]: f for f in project["fields"]["nodes"] if f.get("name")}


def _has(field: dict | None, options: list[tuple]) -> bool:
    return {o[0] for o in options} <= {o["name"] for o in (field or {}).get("options") or []}


def status_field(fields: dict[str, dict]) -> dict | None:
    """状態を書く項目。選択肢がそろっているほう（Status か「進み具合」）。"""
    return next((fields[n] for n in (OWN_STATUS, STATUS) if n in fields and _has(fields[n], STATUS_OPTIONS)), None)


def get_items(project_id: str, field: str, repo: str, token: str) -> dict[int, dict]:
    out, after = {}, None
    while True:
        page = api(items_query(field), {"id": project_id, "after": after}, token)["node"]["items"]
        for node in page["nodes"]:
            c = node.get("content") or {}
            if (c.get("repository") or {}).get("nameWithOwner", "").lower() != repo.lower():
                continue
            val = lambda k: (node.get(k) or {}).get("name") or (node.get(k) or {}).get("text") or ""  # noqa: B023,E731
            out[c["number"]] = {"id": node["id"], "values": {
                "status": val("status"), PHASE: val("phase"), SIZE: val("size"), NOTE: val("note")}}
        if not page["pageInfo"]["hasNextPage"]:
            return out
        after = page["pageInfo"]["endCursor"]


def _batches(ops: list[tuple[str, str, dict]], token: str) -> list[dict]:
    """(mutation 名, 返す項目, input) をまとめて送り、結果を順に返す。"""
    out = []
    for s in range(0, len(ops), BATCH):
        part = ops[s:s + BATCH]
        head = ", ".join(f"$i{k}: {n[0].upper()}{n[1:]}Input!" for k, (n, _, _) in enumerate(part))
        body = "\n".join(f"m{k}: {n}(input: $i{k}) {{ {ret} }}" for k, (n, ret, _) in enumerate(part))
        data = api(f"mutation({head}) {{\n{body}\n}}", {f"i{k}": v for k, (_, _, v) in enumerate(part)}, token)
        out += [data[f"m{k}"] for k in range(len(part))]
    return out


def _options(options: list[tuple]) -> list[dict]:
    return [{"name": n, "color": c, "description": d} for n, c, d in options]


# ---------- init ----------

VIEWS = [("ボード", "BOARD_LAYOUT", None), ("人の対応待ち", "TABLE_LAYOUT", HUMAN)]


def ensure_fields(project: dict, token: str) -> list[str]:
    """足りない項目を作る。使われているボードの Status は書き換えない。行ったことを返す。"""
    fields, done = fields_of(project), []

    def create(name: str, kind: str, options: list[tuple] | None = None) -> None:
        inp = {"projectId": project["id"], "name": name, "dataType": kind}
        if options:
            inp["singleSelectOptions"] = _options(options)
        _batches([("createProjectV2Field", "clientMutationId", inp)], token)
        done.append(f"項目「{name}」を作った")

    if not status_field(fields):
        if OWN_STATUS in fields:
            raise ProjectError(f"項目「{OWN_STATUS}」の選択肢が足りません。{'・'.join(o[0] for o in STATUS_OPTIONS)} を"
                               "そろえるか、項目の名前を変えてから、もう一度実行してください。")
        now = {o["name"] for o in (fields.get(STATUS) or {}).get("options") or []}
        if STATUS in fields and now == DEFAULT_STATUS and not project["items"]["totalCount"]:
            _batches([("updateProjectV2Field", "clientMutationId",
                       {"fieldId": fields[STATUS]["id"], "singleSelectOptions": _options(STATUS_OPTIONS)})], token)
            done.append("Status の選択肢を日本語の6つにした")
        else:
            create(OWN_STATUS, "SINGLE_SELECT", STATUS_OPTIONS)
    for name, options in ((PHASE, PHASE_OPTIONS), (SIZE, SIZE_OPTIONS)):
        if name not in fields:
            create(name, "SINGLE_SELECT", options)
        elif not _has(fields[name], options):
            raise ProjectError(f"項目「{name}」の選択肢が足りません。{'・'.join(o[0] for o in options)} をそろえるか、"
                               "項目の名前を変えてから、もう一度実行してください。")
    if NOTE not in fields:
        create(NOTE, "TEXT")
    return done


def ensure_views(project: dict, token: str) -> list[str]:
    """見る画面を足す。作れなくても同期には影響しないので、警告だけ出す。"""
    have, done = {v["name"] for v in project["views"]["nodes"]}, []
    name = (status_field(fields_of(project)) or {}).get("name", STATUS)
    for title, layout, only in VIEWS:
        if title in have:
            continue
        try:
            view = _batches([("createProjectV2View", "projectV2View { id }",
                              {"projectId": project["id"], "name": title, "layout": layout})], token)[0]["projectV2View"]
            if only:
                _batches([("updateProjectV2View", "clientMutationId",
                           {"viewId": view["id"], "filter": f'{name.lower()}:"{only}"'})], token)
            done.append(f"画面「{title}」を作った")
        except ProjectError as e:
            print(f"注意: 画面「{title}」を用意できませんでした（同期には影響しません）: {e}", file=sys.stderr)
    return done


def write_config(owner: str, number: int, path: str = CONFIG) -> None:
    p = Path(path)
    cfg = json.loads(p.read_text(encoding="utf-8"))
    cfg["project"] = {"owner": owner, "number": number}
    p.write_text(json.dumps(cfg, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def init(repo: str, token: str, title: str | None, owner: str | None, number: int | None) -> dict:
    cfg = configured()
    if cfg and number is None and owner is None:
        owner, number = cfg
    owner = owner or repo.split("/")[0]
    ids = api(OWNER_QUERY, {"owner": repo.split("/")[0], "name": repo.split("/")[1], "login": owner}, token)
    if not ids.get("repository") or not ids.get("repositoryOwner"):
        raise ProjectError(f"リポジトリ {repo} か、持ち主 {owner} が見つかりません。")
    done = []
    if number is None:
        made = _batches([("createProjectV2", "projectV2 { number }",
                          {"ownerId": ids["repositoryOwner"]["id"], "title": title or repo.split("/")[1]})], token)
        number = made[0]["projectV2"]["number"]
        done.append("ボードを作った")
    project = get_project(owner, number, token)
    write_config(owner, number)   # 途中で失敗しても、やり直しで2つ目のボードを作らないように先に書く
    done += ensure_fields(project, token)
    _batches([("linkProjectV2ToRepository", "clientMutationId",
               {"projectId": project["id"], "repositoryId": ids["repository"]["id"]})], token)
    done += ensure_views(get_project(owner, number, token), token)
    return {"url": project["url"], "title": project["title"], "done": done}


# ---------- sync ----------

def configured(path: str = CONFIG) -> tuple[str, int] | None:
    try:
        p = json.loads(Path(path).read_text(encoding="utf-8")).get("project")
    except (OSError, ValueError):
        return None
    return (p["owner"], int(p["number"])) if isinstance(p, dict) and p.get("owner") and p.get("number") else None


def sync(repo: str, token: str, owner: str, number: int, dry_run: bool = False) -> dict:
    project = get_project(owner, number, token)
    fields = fields_of(project)
    status = status_field(fields)
    if not status or any(n not in fields for n in (PHASE, SIZE, NOTE)):
        raise ProjectError("ボードの項目が足りません。`python3 scripts/sync_project.py init` で用意してください。")
    items = get_items(project["id"], status["name"], repo, token)
    issues = gt.fetch_issues(repo, token)
    gt.merge_relations(issues, gt.fetch_relations(repo, token))
    add, changes = plan(issues, gt.fetch_pulls(repo, token), items)
    result = {"url": project["url"], "added": [i["number"] for i in add], "changes": changes}
    if dry_run:
        return result
    made = _batches([("addProjectV2ItemById", "item { id }", {"projectId": project["id"], "contentId": i["node_id"]})
                     for i in add], token)
    ids = {n: x["id"] for n, x in items.items()}
    ids.update({i["number"]: m["item"]["id"] for i, m in zip(add, made)})
    ops = []
    for n, diff in changes.items():
        for key, value in diff.items():
            f = status if key == "status" else fields[key]
            base = {"projectId": project["id"], "itemId": ids[n], "fieldId": f["id"]}
            if not value:
                ops.append(("clearProjectV2ItemFieldValue", "clientMutationId", base))
                continue
            if key == NOTE:
                v = {"text": value}
            else:
                option = next((o["id"] for o in f.get("options") or [] if o["name"] == value), None)
                if option is None:
                    raise ProjectError(f"項目「{f['name']}」に選択肢「{value}」がありません。"
                                       "`python3 scripts/sync_project.py init` で確かめてください。")
                v = {"singleSelectOptionId": option}
            ops.append(("updateProjectV2ItemFieldValue", "clientMutationId", {**base, "value": v}))
    _batches(ops, token)
    return result


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("init", help="ボードを作る（または既存のボードをつなぐ）")
    s.add_argument("--title")
    s.add_argument("--owner", help="ボードの持ち主（既定はリポジトリの持ち主）")
    s.add_argument("--number", type=int, help="既存のボードを使うときの番号")
    s = sub.add_parser("sync", help="Issue の状態をボードに写す")
    s.add_argument("--dry-run", action="store_true", help="変える内容を出すだけで、書き込まない")
    s.add_argument("--if-configured", action="store_true",
                   help="ボードの設定がないとき（Actions では PROJECT_TOKEN がないときも）、何もせず成功で終わる")
    a = ap.parse_args(argv)
    try:
        target = configured()
        if a.cmd == "sync" and not target:
            if a.if_configured:
                return 0
            raise ProjectError("ボードが設定されていません。先に `python3 scripts/sync_project.py init` を実行してください。")
        token = os.environ.get("PROJECT_TOKEN")
        if not token and os.environ.get("GITHUB_ACTIONS") == "true":
            if a.cmd == "sync" and a.if_configured:
                print("PROJECT_TOKEN がないので、ボードには写しません（手元のスキルの実行で写ります）。")
                return 0
            raise ProjectError("Actions では secret の PROJECT_TOKEN が要ります。")
        token = token or _gh("auth", "token")
        repo = os.environ.get("GITHUB_REPOSITORY") or _gh("repo", "view", "--json", "nameWithOwner", "--jq", ".nameWithOwner")
        if a.cmd == "init":
            if not Path(CONFIG).exists():
                raise ProjectError(f"{CONFIG} がありません。リポジトリの直下で実行してください。")
            r = init(repo, token, a.title, a.owner, a.number)
            print(f"ボード「{r['title']}」: {r['url']}")
            print("\n".join(f"- {d}" for d in r["done"]) or "- 変えたものはない（用意できている）")
            return 0
        r = sync(repo, token, *target, dry_run=a.dry_run)
        print(f"{'写す予定' if a.dry_run else '写した'}: 追加 {len(r['added'])} 件、変更 {len(r['changes'])} 件 — {r['url']}")
        if a.dry_run:
            for n, d in sorted(r["changes"].items()):
                print(f"- #{n}: " + "、".join(f"{'状態' if k == 'status' else k}={v or '（空）'}" for k, v in d.items()))
        return 0
    except (ProjectError, urllib.error.URLError) as e:
        print(f"エラー: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
