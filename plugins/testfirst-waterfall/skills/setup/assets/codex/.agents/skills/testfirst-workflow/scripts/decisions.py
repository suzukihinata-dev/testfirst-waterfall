#!/usr/bin/env python3
"""人の判断を集めて Issue のコメントで聞き、コメントに書かれた答えを読む（makedecision 用）。

GitHub は gh CLI で読み書きする（リポジトリ内で実行する）。書き込むのは ask / answer / applied だけ。

サブコマンド:
  collect [--milestone M]     判断の一覧（読み取りだけ）
      - 反映を待つ判断：聞いた問いに「決定」の行で答えがある、または decision の Issue に結論がある・閉じられた
      - 返信はあるが「決定」の行がない（読んで解釈する）
      - 答えを待っている
      - まだ聞いていない候補：Open な decision の Issue、まとめレビューの未確認の仮定、範囲の重複（要判断）
  ask <Issue> --body-file F --kind K [--items N] [--prs 12,15] [--issues 5,6]
                              判断のお願いを Issue のコメントに書く（印と答え方を付ける）。印の key を出力する
  answer <Issue> --key K --body-file F
                              ユーザーがチャットで答えた内容を、「決定」の行として Issue のコメントに書き写す
  applied <Issue> --key K --body-file F
                              反映したことを Issue のコメントに記録する（同じ判断を二度反映しない）

  共通オプション: --json（機械向けの出力）

  ask の本文の形は references/asking.md の「Issue のコメントで聞くとき」。形が違えば書き込まない。

答え方（人）：問いのコメントのあとに、`決定: A`、項目が複数なら `決定 1: A` `決定 2: B` の行を書く。
`決定: すべて推奨どおり` は、個別の答えのない項目すべての答えになる。
decision の Issue では、本文の「## 結論」に書いて閉じてもよい。
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from datetime import date
from pathlib import Path

DECISION = "decision"
REVIEW_BATCH = "review-batch"
KINDS = ("decision", "assumption", "overlap", "checkpoint", "other")
CHECKPOINT_RE = re.compile(r"<!--\s*testfirst-checkpoint:")   # 見て確かめる確認点（checkpoints.py）
MARK_RE = re.compile(r"<!--\s*testfirst-decision:(ask|answer|applied)\s+([^>]*?)\s*-->")
ANY_MARK_RE = re.compile(r"<!--\s*testfirst-")
ANSWER_RE = re.compile(r"^[ \t>]*(?:\*\*)?決定[ \t]*(\d+)?[ \t]*(?:\*\*)?[ \t]*[:：][ \t]*(.*?)[ \t]*$", re.M)
ALL_RECOMMENDED_RE = re.compile(r"^(?:すべて|全て|全部)?[ \t、]*(?:推奨|おすすめ)(?:どおり|通り|のとおり|の通り)?(?:で(?:よい|いい|お願いします)?)?[。.]?$")
ITEM_RE = re.compile(r"^###\s*(\d+)[.．]\s*(.*)$", re.M)
OPTION_RE = re.compile(r"^\s*[-*]\s*(?:\*\*)?([A-Z])(?![A-Za-z0-9])(.*)$", re.M)
FOOTER_RE = re.compile(r"\n---[ \t]*\n(?:[ \t]*(?:>[^\n]*)?(?:\n|\Z))+\Z")   # 末尾の「> 規模:」などの行
SECTION_RE = re.compile(r"^##\s*(.+?)\s*$", re.M)
ISSUE_REF_RE = re.compile(r"#(\d+)")
BATCH_ITEM_RE = re.compile(r"^\s*-\s*\[( |x|X)\]\s*PR\s*#(\d+)\s*(.*)$")
ASSUMPTION_RE = re.compile(r"^\s+-\s*仮定\s*[:：]\s*(.*)$")
NONE_WORDS = {"", "なし", "無し", "ない", "—", "-", "なし。"}
IS_CODEX = ".agents" in Path(__file__).resolve().parts


def _cmd(name: str) -> str:
    return f"$testfirst-{name}" if IS_CODEX else f"/testfirst-waterfall:{name}"


# ---------- 本文と印を読む ----------

def sections(body: str | None) -> dict[str, str]:
    """`## 見出し` ごとの中身（HTML コメントを除き、前後の空白を落とす）。"""
    body = re.sub(r"<!--.*?-->", "", body or "", flags=re.S)
    body = FOOTER_RE.sub("\n", body)
    out, heads = {}, list(SECTION_RE.finditer(body))
    for k, m in enumerate(heads):
        end = heads[k + 1].start() if k + 1 < len(heads) else len(body)
        out[m.group(1)] = body[m.end():end].strip()
    return out


def _filled(text: str | None) -> bool:
    """箇条書きの記号やラベル（`- A:`）だけでなく、中身が書かれているか。"""
    for line in (text or "").splitlines():
        line = re.sub(r"^\s*[-*]\s*(\[[ xX]\]\s*)?", "", line)
        line = re.sub(r"^[A-Za-z0-9]{1,3}\s*[:：.)]\s*", "", line).strip()
        if line and line != "#":
            return True
    return False


def decision_fields(issue: dict) -> dict:
    """decision の Issue の本文（テンプレート decision.md）から、問い・選択肢・止まる Issue・結論を読む。"""
    s = sections(issue.get("body"))
    get = lambda *names: next((s[n] for n in s for w in names if n.startswith(w)), "")  # noqa: E731
    question, options, blocks, conclusion = get("問い"), get("選択肢"), get("決まらないと止まる"), get("結論")
    return {"question": question if _filled(question) else "",
            "options": options if _filled(options) else "",
            "blocks": sorted({int(n) for n in ISSUE_REF_RE.findall(blocks)}),
            "conclusion": conclusion if _filled(conclusion) else ""}


def _attrs(text: str) -> dict[str, str]:
    return dict(re.findall(r"([a-z_]+)=(\S+)", text))


def _ints(text: str | None) -> list[int]:
    return [int(x) for x in re.findall(r"\d+", text or "")]


def _order(comments: list[dict]) -> list[dict]:
    return sorted(comments, key=lambda c: (c.get("createdAt") or "", str(c.get("id"))))


def marks(comments: list[dict]) -> list[dict]:
    out = []
    for pos, c in enumerate(_order(comments)):
        for kind, attrs in MARK_RE.findall(c.get("body") or ""):
            out.append({"type": kind, "pos": pos, "url": c.get("url"), **_attrs(attrs)})
    return out


def answers_in(text: str) -> dict[str, str]:
    """`決定: A` / `決定 2: B` の行。番号のない行は "1"。同じ番号は後の行が勝つ。"""
    out = {}
    for num, ans in ANSWER_RE.findall(text or ""):
        if ans and (num or not ALL_RECOMMENDED_RE.match(ans)):   # 「すべて推奨どおり」は fill_recommended が広げる
            out[num or "1"] = ans
    return out


def fill_recommended(text: str, answers: dict[str, str], items: int) -> dict[str, str]:
    """番号のない `決定: すべて推奨どおり` を、個別の答えのない項目に広げる。"""
    for num, ans in ANSWER_RE.findall(text or ""):
        if not num and ALL_RECOMMENDED_RE.match(ans):
            return {**{str(k): "推奨どおり" for k in range(1, items + 1)}, **answers}
    return answers


def asks_of(issue: dict) -> list[dict]:
    """Issue のコメントの問い（ask の印）ごとに、返信・答え・反映済みかを読む。"""
    comments = _order(issue.get("comments") or [])
    mk = marks(comments)
    applied = {m.get("key") for m in mk if m["type"] == "applied"}
    asks = [m for m in mk if m["type"] == "ask"]
    out = []
    for k, a in enumerate(asks):
        end = asks[k + 1]["pos"] if k + 1 < len(asks) else len(comments)
        # 人の返信（印なし）と、この問いへのチャットの答えの記録（answer の印。あとから別の問いを書いても key で結ぶ）
        noted = {m["pos"] for m in mk if m["type"] == "answer" and m.get("key") == a.get("key")}
        replies = [c for pos, c in enumerate(comments) if pos in noted
                   or (a["pos"] < pos < end and not ANY_MARK_RE.search(c.get("body") or ""))]
        items = int(a.get("items") or 1)
        answers: dict[str, str] = {}
        for c in replies:
            answers.update(answers_in(c.get("body") or ""))
        answers = fill_recommended("\n".join(c.get("body") or "" for c in replies), answers, items)
        if a.get("key") in applied:
            state = "applied"
        elif answers and len(answers) >= items:
            state = "answered"
        elif answers:
            state = "partial"
        elif replies:
            state = "replied"
        else:
            state = "waiting"
        out.append({"issue": issue["number"], "title": issue.get("title"), "key": a.get("key"),
                    "kind": a.get("kind", "other"), "items": items, "prs": _ints(a.get("prs")),
                    "issues": _ints(a.get("issues")), "state": state, "answers": answers,
                    "replies": [(c.get("body") or "").strip() for c in replies], "url": a.get("url")})
    return out


def batch_assumptions(issue: dict) -> list[dict]:
    """まとめレビューの本文から、チェックの付いていない PR の、空でない仮定。"""
    out, cur = [], None
    for line in (issue.get("body") or "").splitlines():
        m = BATCH_ITEM_RE.match(line)
        if m:
            cur = {"pr": int(m.group(2)), "checked": m.group(1) != " ", "title": m.group(3).strip()}
            continue
        m = ASSUMPTION_RE.match(line)
        if m and cur and not cur["checked"] and m.group(1).strip() not in NONE_WORDS:
            out.append({"pr": cur["pr"], "title": cur["title"], "assumption": m.group(1).strip()})
            cur = None
        elif line.strip() and not line.startswith((" ", "\t")):
            cur = None
    return out


def _labels(issue: dict) -> set[str]:
    return {(x["name"] if isinstance(x, dict) else x) for x in issue.get("labels") or []}


def _ms_title(issue: dict) -> str | None:
    ms = issue.get("milestone")
    return ms.get("title") if isinstance(ms, dict) else None


def collect(issues: list[dict], overlaps: list[dict] | None = None, milestone: str | None = None) -> dict:
    """判断の一覧。issues は gh issue list --json …,comments の形（Open なものと、閉じた decision）。"""
    pending, replied, waiting, candidates = [], [], [], []
    for i in sorted(issues, key=lambda x: x["number"]):
        if milestone and _ms_title(i) != milestone:
            continue
        labels, is_open = _labels(i), (i.get("state") or "").lower() == "open"
        asks = asks_of(i)
        applied_keys = {a["key"] for a in asks if a["state"] == "applied"}
        applied_keys |= {m.get("key") for m in marks(i.get("comments") or []) if m["type"] == "applied"}
        for a in asks:
            if a["state"] in ("answered", "partial"):
                pending.append(a)
            elif a["state"] == "replied":
                replied.append(a)
            elif a["state"] == "waiting" and is_open:
                waiting.append(a)
        if DECISION in labels:
            f = decision_fields(i)
            key = f"{i['number']}-0"
            open_asks = [a for a in asks if a["kind"] in ("decision", "checkpoint") and a["state"] != "applied"]
            if key not in applied_keys and (f["conclusion"] or not is_open) and not open_asks:
                # 問いを書く前に、本文の「結論」に書かれた・閉じられた
                pending.append({"issue": i["number"], "title": i.get("title"), "key": key, "kind": "decision",
                                "items": 1, "prs": [], "issues": f["blocks"],
                                "state": "answered" if f["conclusion"] else "closed",
                                "answers": {"1": f["conclusion"]} if f["conclusion"] else {}, "replies": [],
                                "url": i.get("url"), "closed": not is_open})
            elif is_open and not asks and not f["conclusion"] and not CHECKPOINT_RE.search(i.get("body") or ""):
                # 確認点は、見せるものができてから聞く（milestone_scan.py next の「人に見てもらう確認点」）
                candidates.append({"issue": i["number"], "title": i.get("title"), "kind": "decision",
                                   "question": f["question"], "options": f["options"], "blocks": f["blocks"],
                                   "thin": not (f["question"] and f["options"])})
        if REVIEW_BATCH in labels and is_open:
            asked = {p for a in asks if a["kind"] == "assumption" for p in a["prs"]}
            items = [x for x in batch_assumptions(i) if x["pr"] not in asked]
            if items:
                candidates.append({"issue": i["number"], "title": i.get("title"), "kind": "assumption",
                                   "assumptions": items})
    by_num = {i["number"]: i for i in issues}
    for o in overlaps or []:
        i = by_num.get(o["number"])
        if i is None or (milestone and o.get("milestone") != milestone and _ms_title(i) != milestone):
            continue
        if any(a["kind"] == "overlap" for a in asks_of(i)):
            continue
        candidates.append({"issue": o["number"], "title": o.get("title"), "kind": "overlap",
                           "current": o.get("current"), "other": o.get("other", []),
                           "milestone": o.get("milestone"), "reason": o.get("reason"),
                           "choices": overlap_choices(o)})
    return {"milestone": milestone, "pending": pending, "replied": replied, "waiting": waiting,
            "candidates": candidates}


def overlap_choices(o: dict) -> list[str]:
    """どの目標で扱うかの選択肢：今の目標（なければ「Milestone なし」）、調べた目標、ほかの候補。重ねない。"""
    out = []
    for t in [o.get("current") or "Milestone なし", o.get("milestone"), *(o.get("other") or [])]:
        if t and t not in out:
            out.append(t)
    return out


# ---------- 書き込む本文 ----------

def ask_problems(body: str, items: int) -> list[str]:
    """問いの本文が、読むだけで選べる形か（references/asking.md）。足りない点を返す。"""
    text = re.sub(r"<!--.*?-->", "", body, flags=re.S)
    heads = list(ITEM_RE.finditer(text))
    out = []
    if [int(m.group(1)) for m in heads] != list(range(1, items + 1)):
        out.append(f"見出し「### 1. <問い>」を、--items の数（{items}）だけ1から順に書いてください（今は {len(heads)} 件）。")
    for k, m in enumerate(heads):
        part = text[m.end():heads[k + 1].start() if k + 1 < len(heads) else len(text)]
        options = OPTION_RE.findall(part)
        first = OPTION_RE.search(part)
        n = m.group(1)
        if not m.group(2).strip():
            out.append(f"{n}: 問いの文がありません。")
        if len(options) < 2:
            out.append(f"{n}: 選択肢を「- **A（推奨）：…**」「- **B：…**」の形で2つ以上書いてください。")
        elif sum("推奨" in rest for _, rest in options) != 1:
            out.append(f"{n}: 選択肢のうち1つだけに「（推奨）」を付けてください。")
        if not part[:first.start() if first else None].strip():
            out.append(f"{n}: 選択肢の前に、なぜ決める必要があるかを1〜3文で書いてください。")
    return out


def ask_body(key: str, kind: str, items: int, body: str, prs: list[int] | None = None,
             issues: list[int] | None = None) -> str:
    attrs = f"key={key} kind={kind} items={items}"
    if prs:
        attrs += " prs=" + ",".join(map(str, prs))
    if issues:
        attrs += " issues=" + ",".join(map(str, issues))
    if items == 1:
        how = "チャットで答えるか、このコメントの下に `決定: A` のように書いてください。"
    else:
        how = ("チャットで答えるか、このコメントの下に書いてください。\n"
               "- 全部おすすめでよければ、1行だけ：`決定: すべて推奨どおり`\n"
               "- 項目ごとに選ぶなら：`決定 1: A`、`決定 2: B`（書かない項目があると、答え待ちのままになります）")
    return (f"<!-- testfirst-decision:ask {attrs} -->\n{body.rstrip()}\n\n---\n"
            f"**答え方**：{how}\n\n選択肢にない答えや条件も、同じ行に書けます。"
            f"答えたあとに `{_cmd('makedecision')}` を実行すると、関係する Issue などへ反映します。\n")


def next_key(issue_number: int, comments: list[dict]) -> str:
    used = {m.get("key") for m in marks(comments)}
    k = 1
    while f"{issue_number}-{k}" in used:
        k += 1
    return f"{issue_number}-{k}"


def answer_problems(body: str, items: int) -> list[str]:
    """チャットの答えの記録に、この問いの「決定」の行があるか。"""
    if ANY_MARK_RE.search(body):
        return ["印はスクリプトが付けます。本文から消してください。"]
    found = answers_in(body)
    if not fill_recommended(body, found, items):
        return ["「決定: A（選んだ内容）」の行がありません。"]
    extra = sorted(int(n) for n in found if not 1 <= int(n) <= items)
    return [f"項目 {n} はこの問いにありません（項目は {items} 件）。" for n in extra]


def answer_body(key: str, body: str) -> str:
    return (f"<!-- testfirst-decision:answer key={key} -->\n"
            f"**チャットで受けた答えの記録**（ユーザーの答えを AI が書き写したもの）\n\n{body.strip()}\n")


def applied_body(key: str, body: str) -> str:
    return f"<!-- testfirst-decision:applied key={key} -->\n{body.rstrip()}\n"


# ---------- 表示 ----------

KIND_JA = {"decision": "人の判断", "assumption": "PR の仮定", "overlap": "範囲の重複",
           "checkpoint": "見て確かめる", "other": "そのほか"}
STATE_JA = {"answered": "答えあり", "partial": "一部の答え", "closed": "結論なしで閉じた", "replied": "返信あり",
            "waiting": "答え待ち"}


def _short(text: str, n: int = 60) -> str:
    text = " ".join((text or "").split())
    return text if len(text) <= n else text[:n - 1] + "…"


def format_collect(r: dict) -> str:
    out = ["# 人の判断" + (f"（{r['milestone']}）" if r.get("milestone") else ""), ""]

    def asks_table(title, rows, note):
        out.extend([f"## {title}（{len(rows)}）", "", note, ""])
        if rows:
            out.extend(["| Issue | key | 種類 | 状態 | 答え |", "|---|---|---|---|---|"])
            for a in rows:
                ans = "；".join(f"{k}: {_short(v, 40)}" for k, v in sorted(a["answers"].items())) or \
                      _short(" / ".join(a["replies"]), 50) or "—"
                out.append(f"| #{a['issue']} | {a['key']} | {KIND_JA.get(a['kind'], a['kind'])} | "
                           f"{STATE_JA.get(a['state'], a['state'])} | {ans} |")
            out.append("")

    asks_table("反映を待つ判断", r["pending"], "答えが書かれた（または decision の Issue に結論がある・閉じられた）。反映する。")
    asks_table("返信はあるが「決定」の行がない", r["replied"], "返信を読んで答えを解釈し、ユーザーに確かめてから反映する。")
    asks_table("答えを待っている", r["waiting"], "まだ答えがない。")
    c = r["candidates"]
    out.extend([f"## まだ聞いていない候補（{len(c)}）", ""])
    if c:
        out.extend(["| Issue | 種類 | 内容 |", "|---|---|---|"])
        for x in c:
            if x["kind"] == "decision":
                what = _short(x["question"]) or "（問いが未記入）"
                what += "（本文が足りない）" if x["thin"] else ""
                if x["blocks"]:
                    what += "／止まる: " + "、".join(f"#{n}" for n in x["blocks"])
            elif x["kind"] == "assumption":
                what = "；".join(f"PR #{a['pr']}: {_short(a['assumption'], 40)}" for a in x["assumptions"])
            else:
                what = "か".join(f"「{t}」" for t in x["choices"]) + "か"
            out.append(f"| #{x['issue']} {_short(x.get('title') or '', 30)} | {KIND_JA[x['kind']]} | {what} |")
    else:
        out.append("なし")
    return "\n".join(out) + "\n"


# ---------- GitHub ----------

ISSUE_FIELDS = "number,title,body,labels,milestone,state,url,comments"


def _gh(*args: str, stdin: str | None = None) -> str:
    res = subprocess.run(["gh", *args], capture_output=True, text=True, input=stdin)
    if res.returncode != 0:
        raise RuntimeError(res.stderr.strip() or f"gh {' '.join(args)} が失敗しました")
    return res.stdout


def _repo() -> str:
    return _gh("repo", "view", "--json", "nameWithOwner", "--jq", ".nameWithOwner").strip()


def load_issues() -> list[dict]:
    issues = json.loads(_gh("issue", "list", "--state", "open", "--limit", "1000", "--json", ISSUE_FIELDS))
    closed = json.loads(_gh("issue", "list", "--state", "closed", "--label", DECISION, "--limit", "200",
                            "--json", ISSUE_FIELDS))
    seen = {i["number"] for i in issues}
    return issues + [i for i in closed if i["number"] not in seen]


def load_overlaps(milestone: str | None) -> tuple[list[dict], str | None]:
    """milestone_scan の「範囲の重複（要判断）」。milestone を省くと Open な目標すべて。"""
    import milestone_scan as ms
    data = ms.load()
    targets = [ms.resolve_milestone(milestone, data["milestones"])] if milestone else \
        [m for m in data["milestones"] if m["state"] == "open"]
    out, seen = [], set()
    for m in targets:
        try:
            r = ms.scope_check(data, str(m["number"]), date.today())
        except SystemExit:
            continue
        for o in r["overlaps"]:
            if o["number"] not in seen:
                seen.add(o["number"])
                out.append({**o, "milestone": m["title"]})
    title = targets[0]["title"] if milestone else None
    return out, title


def issue_comments(repo: str, number: int) -> list[dict]:
    raw = json.loads(_gh("issue", "view", str(number), "--json", "comments"))
    return raw.get("comments") or []


def post_comment(repo: str, number: int, body: str) -> dict:
    return json.loads(_gh("api", "-X", "POST", f"repos/{repo}/issues/{number}/comments", "-F", "body=@-",
                          stdin=body))


def main(argv: list[str] | None = None) -> int:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--json", action="store_true")
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("collect", parents=[common], help="判断の一覧")
    s.add_argument("--milestone")
    s.add_argument("--no-overlaps", action="store_true", help="範囲の重複を調べない（GitHub の読み込みを減らす）")
    s = sub.add_parser("ask", parents=[common], help="判断のお願いを Issue のコメントに書く")
    s.add_argument("number", type=lambda x: int(x.lstrip("#")))
    s.add_argument("--body-file", required=True)
    s.add_argument("--kind", choices=KINDS, required=True)
    s.add_argument("--items", type=int, default=1)
    s.add_argument("--prs", default="")
    s.add_argument("--issues", default="")
    s = sub.add_parser("answer", parents=[common], help="チャットで受けた答えを Issue のコメントに書き写す")
    s.add_argument("number", type=lambda x: int(x.lstrip("#")))
    s.add_argument("--key", required=True)
    s.add_argument("--body-file", required=True)
    s = sub.add_parser("applied", parents=[common], help="反映したことを記録する")
    s.add_argument("number", type=lambda x: int(x.lstrip("#")))
    s.add_argument("--key", required=True)
    s.add_argument("--body-file", required=True)
    a = ap.parse_args(argv)
    try:
        if a.cmd == "collect":
            overlaps, title = ([], None) if a.no_overlaps else load_overlaps(a.milestone)
            if a.milestone and title is None:
                import milestone_scan as ms
                title = ms.resolve_milestone(a.milestone, json.loads(_gh(
                    "api", f"repos/{_repo()}/milestones?state=all&per_page=100")))["title"]
            r = collect(load_issues(), overlaps, title)
            print(json.dumps(r, ensure_ascii=False, indent=2) if a.json else format_collect(r).rstrip("\n"))
            return 0
        repo = _repo()
        body = Path(a.body_file).read_text(encoding="utf-8")
        if not body.strip():
            raise ValueError("本文が空です。")
        if a.cmd == "ask":
            if a.items < 1:
                raise ValueError("--items は 1 以上にしてください。")
            problems = ask_problems(body, a.items)
            if problems:
                raise ValueError("問いの形を直してください（references/asking.md）。書き込んでいません。\n- "
                                 + "\n- ".join(problems))
            key = next_key(a.number, issue_comments(repo, a.number))
            c = post_comment(repo, a.number, ask_body(key, a.kind, a.items, body, _ints(a.prs), _ints(a.issues)))
            r = {"issue": a.number, "key": key, "url": c.get("html_url")}
            print(json.dumps(r, ensure_ascii=False) if a.json else f"#{a.number} に書きました（key={key}）: {r['url']}")
            return 0
        mk = marks(issue_comments(repo, a.number))
        if f"{a.number}-0" != a.key and a.key not in {m.get("key") for m in mk if m["type"] == "ask"}:
            raise ValueError(f"#{a.number} に key={a.key} の問いがありません。")
        if a.key in {m.get("key") for m in mk if m["type"] == "applied"}:
            raise ValueError(f"#{a.number} の key={a.key} は反映済みです。")
        if a.cmd == "answer":
            items = next((int(m.get("items") or 1) for m in mk if m["type"] == "ask" and m.get("key") == a.key), 1)
            problems = answer_problems(body, items)
            if problems:
                raise ValueError("答えの記録を直してください。書き込んでいません。\n- " + "\n- ".join(problems))
            c = post_comment(repo, a.number, answer_body(a.key, body))
            r = {"issue": a.number, "key": a.key, "url": c.get("html_url")}
            print(json.dumps(r, ensure_ascii=False) if a.json else f"#{a.number} に答えを書き写しました（key={a.key}）: {r['url']}")
            return 0
        c = post_comment(repo, a.number, applied_body(a.key, body))
        r = {"issue": a.number, "key": a.key, "url": c.get("html_url")}
        print(json.dumps(r, ensure_ascii=False) if a.json else f"#{a.number} に反映を記録しました（key={a.key}）: {r['url']}")
        return 0
    except (ValueError, FileNotFoundError, RuntimeError) as e:
        print(f"エラー: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
