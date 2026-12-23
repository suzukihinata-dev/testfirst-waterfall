#!/usr/bin/env python3
"""人が「見て確かめる」確認点（見本・骨組み・実物）の判定。読み取り専用。

確認点は、ラベル decision の Issue で、本文の先頭に印を持つ（references/checkpoints.md）:
  <!-- testfirst-checkpoint:sample req=#12 -->      見本：要件 #12 の基本設計より下を止める
  <!-- testfirst-checkpoint:skeleton req=#12 -->    骨組み：同じ目標の、ほかの要件の基本設計より下を止める
  <!-- testfirst-checkpoint:demo req=#12,#15 -->    実物：#12・#15 の木に依存する要件の、基本設計より下を止める
Issue が閉じると、確認は済み。設定 checkpoints（{"sample": …, "skeleton": …, "demo": …}）が true のものだけ働く。
要件の Issue の本文に `> 見本: 不要（理由）` / `> 実物: 不要（理由）` があれば、その確認を省く（理由は必須）。

使い方:
  checkpoints.py gate <Issue番号>    着手・マージしてよいか。止まる理由があれば表示して exit 1
Milestone 全体の状況は milestone_scan.py next の「人に見てもらう確認点」に出る。
"""
from __future__ import annotations

import argparse
import re
import sys

import milestone_scan as ms

KINDS = {"sample": "見本", "skeleton": "骨組み", "demo": "実物"}
MARK_RE = re.compile(r"<!--\s*testfirst-checkpoint:(sample|skeleton|demo)\s+req=([#\d,]+)\s*-->")
WAIVE_RE = re.compile(r"^[ \t]*>?[ \t]*(見本|実物)[ \t]*[:：][ \t]*不要[ \t]*[（(][ \t]*[^）)\s]", re.M)
DOWNSTREAM = {"BD", "DD", "IMP"}


def marker(kind: str, reqs) -> str:
    return f"<!-- testfirst-checkpoint:{kind} req={','.join(f'#{n}' for n in reqs)} -->"


def is_checkpoint(issue: dict) -> bool:
    return bool(MARK_RE.search(issue.get("body") or ""))


def _ms_title(issue: dict | None) -> str | None:
    return ((issue or {}).get("milestone") or {}).get("title")


class Checkpoints:
    def __init__(self, data: dict):
        cfg = data.get("checkpoints") or {}
        self.on = {k: cfg.get(k) is True for k in KINDS}
        self.issues = [i for i in data["issues"] if "pull_request" not in i]
        self.by_num = {i["number"]: i for i in self.issues}
        self.points = []
        self.trees: dict[int, list[dict]] = {}
        if not any(self.on.values()):
            return
        for i in self.issues:
            m = MARK_RE.search(i.get("body") or "")
            if m:
                self.points.append({"issue": i["number"], "kind": m.group(1), "open": i["state"] == "open",
                                    "reqs": [int(n) for n in re.findall(r"\d+", m.group(2))],
                                    "milestone": _ms_title(i)})
            elif ms.phase_of(i) in ms.PHASES and i.get("state_reason") != "not_planned":
                self.trees.setdefault(ms._root_of(i, self.by_num), []).append(i)

    def _is_req_root(self, n: int) -> bool:
        i = self.by_num.get(n)
        return bool(i) and ms.phase_of(i) == "REQ" and "maintenance" not in ms._labels(i)

    def _of(self, kind: str, req: int) -> list[dict]:
        return [p for p in self.points if p["kind"] == kind and req in p["reqs"]]

    def _waived(self, req: int, kind: str) -> bool:
        body = re.sub(r"<!--.*?-->", "", self.by_num[req].get("body") or "", flags=re.S)
        return KINDS[kind] in WAIVE_RE.findall(body)

    def _built(self, req: int) -> bool:
        """要件の木が実装まで終わり、動かして見られるか。"""
        tree = self.trees.get(req, [])
        return any(ms.phase_of(i) == "IMP" for i in tree) and all(i["state"] == "closed" for i in tree)

    def _needs_sample(self, req: int) -> bool:
        """見本がまだなく、要る。設計が始まっている木（導入の前からのもの）には求めない。"""
        if not self.on["sample"] or self._waived(req, "sample") or self._of("sample", req):
            return False
        return not any(ms.phase_of(i) in DOWNSTREAM and (i["state"] == "closed" or i.get("assignees"))
                       for i in self.trees.get(req, []))

    def _needs_demo(self, req: int) -> bool:
        """実物の確認がまだなく、見せられる。骨組みの確認をする要件では、それが実物の確認を兼ねる。"""
        return (self.on["demo"] and self._built(req) and not self._waived(req, "demo")
                and not self._of("demo", req) and not (self.on["skeleton"] and self._of("skeleton", req)))

    def _sample_hold(self, req: int) -> str | None:
        if not self.on["sample"]:
            return None
        waiting = [p for p in self._of("sample", req) if p["open"]]
        if waiting:
            return f"見本の確認 #{waiting[0]['issue']} 待ち"
        return "見本の確認がまだ（見本を作って人に見せる）" if self._needs_sample(req) else None

    def _depends_on(self, req: int) -> set[int]:
        """この要件の木が依存する、ほかの要件の木。"""
        roots = {ms._root_of(self.by_num[b], self.by_num) for i in self.trees.get(req, [])
                 for b in ms.blockers_of(i) if b in self.by_num}
        return {r for r in roots if r != req and self._is_req_root(r)}

    def hold(self, issue: dict) -> str | None:
        """この Issue を止める確認点（なければ None）。要件の Issue では、PR のマージを止める見本の確認。"""
        if not any(self.on.values()) or "maintenance" in ms._labels(issue):
            return None
        root = ms._root_of(issue, self.by_num)
        if not self._is_req_root(root):
            return None
        phase = ms.phase_of(issue)
        if phase == "REQ":
            return self._sample_hold(root) if issue["number"] == root and issue["state"] == "open" else None
        if phase not in DOWNSTREAM:
            return None
        why = self._sample_hold(root)
        if why:
            return why
        if self.on["skeleton"]:
            for p in self.points:
                if p["kind"] == "skeleton" and p["open"] and root not in p["reqs"] \
                        and p["milestone"] == _ms_title(issue):
                    return f"骨組みの確認 #{p['issue']} 待ち"
        if self.on["demo"]:
            for dep in sorted(self._depends_on(root)):
                waiting = [p for p in self._of("demo", dep) if p["open"]]
                if waiting:
                    return f"依存する要件 #{dep} の実物の確認 #{waiting[0]['issue']} 待ち"
                if self._needs_demo(dep):
                    return f"依存する要件 #{dep} の実物の確認がまだ（動かして人に見せる）"
        return None

    def skeleton_roots(self, milestone: str) -> set[int]:
        """この目標の、確認の済んでいない骨組みの要件（先に進める）。"""
        if not self.on["skeleton"]:
            return set()
        return {n for p in self.points if p["kind"] == "skeleton" and p["open"] and p["milestone"] == milestone
                for n in p["reqs"]}

    def due(self, milestone: str, submitted: set[int]) -> list[dict]:
        """いま人に見せるもの。issue が None なら、確認の Issue をこれから作る。submitted は PR のある Issue。"""
        out = []
        reqs = sorted(n for n in self.trees if self._is_req_root(n) and _ms_title(self.by_num[n]) == milestone)
        for n in reqs:
            i = self.by_num[n]
            if self._needs_sample(n) and (i["state"] == "closed" or n in submitted):
                out.append({"kind": "sample", "reqs": [n], "issue": None})
        for p in self.points:
            if p["kind"] != "sample" and self.on[p["kind"]] and p["open"] and p["milestone"] == milestone \
                    and all(self._built(n) for n in p["reqs"]):
                out.append({"kind": p["kind"], "reqs": p["reqs"], "issue": p["issue"]})
        out += [{"kind": "demo", "reqs": [n], "issue": None} for n in reqs if self._needs_demo(n)]
        for x in out:
            x["titles"] = [self.by_num[n]["title"] for n in x["reqs"] if n in self.by_num]
        return out


def gate(data: dict, number: int) -> str | None:
    c = Checkpoints(data)
    if number not in c.by_num:
        raise SystemExit(f"Issue #{number} が見つかりません。")
    return c.hold(c.by_num[number])


def format_due(rows: list[dict]) -> list[str]:
    out = [f"## 人に見てもらう確認点（{len(rows)}）"]
    for x in rows:
        what = "・".join(f"#{n}" for n in x["reqs"]) + (f" {' / '.join(x['titles'])}" if x["titles"] else "")
        todo = f"確認の Issue #{x['issue']} で、まだ聞いていなければ見せて聞く" if x["issue"] else \
            "確認の Issue を作り、見せて聞く"
        out.append(f"- {KINDS[x['kind']]}の確認：{what} — {todo}")
    return out + ([] if rows else ["- なし"]) + [""]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("gate", help="着手・マージしてよいか（止まるなら exit 1）")
    s.add_argument("number", type=lambda x: int(x.lstrip("#")))
    a = ap.parse_args(argv)
    why = gate(ms.load(), a.number)
    print(f"#{a.number} は止まっています：{why}" if why else f"#{a.number} を止める確認点はありません。")
    return 1 if why else 0


if __name__ == "__main__":
    sys.exit(main())
