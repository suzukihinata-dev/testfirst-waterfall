---
name: testfirst-new-milestone
description: >
  This skill should be used when the user runs $testfirst-new-milestone or asks
  "新しいマイルストーンを作って", "目標を追加して", "Milestone を作って", "次の目標を立てて",
  or "create a milestone" in a repository using the test-first waterfall method. It asks for the
  goal, phase scope, scope, completion criteria and due date, checks the draft against the existing
  Milestones (same name, overlapping scope, phase-cut names), creates the Milestone with the template
  description after approval, and hands over to plan / achieve.
---

<!-- testfirst-waterfall プラグインから自動生成（tools/build_codex_assets.py）。直接編集しない。 -->

# 新しい Milestone（目標）を作る

引数: ユーザーの依頼文から読み取る。

## 考え方

- **Milestone は「目標」で、説明が中身。** `plan`・`achieve`・`triage`・紐付けの CI は、説明の「対象の工程」「スコープ」「完了条件」と期限（`due_on`）を読んで動く。名前だけの Milestone は作らず、`../testfirst-plan/assets/milestone-template.md` に沿った説明を付けて作る。
- **「対象の工程」は必ず決める。** 未記入だと、Issue の付け先も範囲の重複も判定できない（`milestone_scan.py` が「未記入」と扱う）。ほかの項目は分からなければ空欄でよい（`plan` の実行時に聞く）。
- **目標は「機能ごとに、要件から実装まで」（縦）で切ることを勧める。** 工程で切った目標（例：「設計を完了させる」）は、機能の目標と範囲が重なり、どちらで進めるかが決まらずに止まりやすい。決めるのはユーザー。
- **保守・基盤の作業は、機能の目標にしない。** CI の設定、開発用のツール、リポジトリの設定のような作業は、要件から実装までの V 字で回すと、小さな変更が工程の数だけの PR になる。目標の名前や目的がそうした作業なら、まず Milestone を作らずに保守の Issue（`$testfirst-new-task maint <タイトル>`、ラベル `maintenance`）で進める案を示す（`testfirst-workflow` スキルの `references/phases.md` の「保守・基盤の作業」：計測と試しの数字で受入基準を書き、1つの PR で直す）。期限や進み具合を見たいので目標にしたい、とユーザーが選んだときだけ作り、その目標には保守の Issue を入れる（`plan` が V 字の木を作らない）。
- **作る前に下書きを示し、承認を得る。** 作るのは Milestone だけ。Issue の起票と付け替えは、作ったあとの `plan`（または `achieve`）が行う。

## 手順

### 1. 前提を確かめる
- リポジトリ直下に `.testfirst-waterfall.json` があることを確かめる。なければ止めて、Claude Code の `/testfirst-waterfall:setup` を案内する。

### 2. 既存の目標を読む（読み取りだけ）
```bash
gh api "repos/{owner}/{repo}/milestones?state=all" --jq '.[] | {number, title, state, due_on, open_issues, closed_issues}'
python3 "$(git rev-parse --show-toplevel)/.agents/skills/testfirst-workflow/scripts/milestone_scan.py" scan
```
- `scan` の「Milestone（目標）ごとの所見」で、Open な目標それぞれの対象の工程と期限を把握する（手順4の重複の判定に使う）。スコープの「含む」は各 Milestone の説明を読む（`gh api "repos/{owner}/{repo}/milestones/<番号>" --jq .description`）。
- 同じ名前の Milestone がすでにあれば、新しくは作らない（GitHub は閉じた Milestone とも同じ名前を許さない）。
  - Open で説明が空かテンプレートのまま：作る代わりに、手順3〜5で説明を埋めて更新する（手順6の「更新する場合」）。
  - Open で説明もある：その目標を使うよう伝え、`$testfirst-plan <名前>` を案内する。
  - Closed：開き直すか、別の名前（例：「<名前> 2」「<名前>（改修）」）にするかを質問する。開き直すのはユーザーが選んだときだけ。

### 3. 中身を聞き取る
引数と会話から分かる項目を先に埋め、足りない項目だけをまとめて1回で質問する。項目名だけを並べて埋めてもらうのではなく、分かっていることから案を作り、選ぶか直すだけで済むように聞く（`../testfirst-workflow/references/asking.md`）。空欄でよい項目は、案が出せなければ聞かない。

| 項目 | 書き方 | 未定のとき |
|---|---|---|
| 名前 | 機能と到達点（例：「ログイン機能のリリース」「Sonovade への接続」） | 必須。目的から案を2〜3個出して選んでもらう |
| 目的 | 達成すると、誰が何をできるようになるか | 空欄でよい |
| 対象の工程 | 要件定義・基本設計・詳細設計・実装・総合テストの語で書く。範囲は「要件定義〜実装」の形でよい。機能の目標なら「要件定義〜実装」（総合テストまでなら「要件定義〜総合テスト」）を既定の案にする | 必須。既定の案で確認する |
| スコープ（含む） | この目標で扱う機能・要件を箇条書きで | 空欄でよい |
| スコープ（含まない） | 扱わないもの。ほかの目標で扱うものは `<内容>（「<目標名>」で扱う）` | 空欄でよい |
| 完了条件 | 確かめられる文（例：「対応必須の自治体すべてで、クロール先が確認済み」）。機能を作るだけでは満たせない条件（実データの投入、人の確認、運用）も書く。「→ #番号」は書かない（`plan` が足す） | 空欄でよい |
| 期限 | `YYYY-MM-DD`（引数 `--due`） | なしでよい（`plan` の期限のチェックを飛ばす） |
| 人数 | 並行して作業する人・エージェントの数 | 書かない（`plan` が聞く） |

- 「対象の工程」の節には、工程の語を上の表の語で書く（`milestone_scan.py` はこの語で工程を読む。「リリース」は総合テストとして読まれる）。

### 4. 下書きを点検する
次に当たれば、下書きを示すときに指摘し、直す案を添える（決めるのはユーザー）。
- **保守・基盤の作業**：名前・目的・スコープが CI・ツール・設定の変更なら、考え方の「保守・基盤の作業」の案を示す。目標にする場合は、「対象の工程」を「基本設計」とし、目的の行に「保守・基盤の作業（maintenance の Issue で進める）」と書く。
- **工程で切った名前**：名前が工程だけで機能がない（例：「設計を完了させる」「実装フェーズ」）なら、機能ごとの目標に分ける案を示す。
- **範囲の重複**：対象の工程が重なる Open な目標があり、スコープの「含む」が同じ機能を指しているなら、重複として示す。案は (a) 新しい目標の「含まない」に `（「<目標名>」で扱う）` と書く、(b) 既存の目標の「含まない」に新しい目標で扱うものを追記する、(c) 新しい目標を作らず既存の目標に含める。(b) は既存の目標の説明を書き換えるので、文面ごと承認を得る。対象の工程が重なるだけで、扱う機能が違うなら重複ではない（機能ごとの目標は、どれも「要件定義〜実装」になる）。
- **確かめられない完了条件**：「〜を改善する」「〜を充実させる」のような文は、確かめられる文に言い換える案を出す。
- **期限**：過去の日付なら警告する。期限に間に合うかの見積もりは、Issue ができてから `plan` が行う。

### 5. 下書きを示す
次を示し、承認を待つ。修正の指示があれば直して示し直す。
- 名前、期限（なければ「なし」）
- 説明の全文（`../testfirst-plan/assets/milestone-template.md` の見出しと順序のまま。説明用の `<!-- -->` は消し、空欄の項目は見出しだけ残す）
- 手順4の指摘と、選ばれた対処（既存の目標の説明を書き換える場合は、その文面も）

### 6. 作る（承認後）
説明をファイルに書いて作る。期限がなければ `-f due_on=…` を省く。
```bash
gh api "repos/{owner}/{repo}/milestones" -f title="<名前>" -f due_on="<YYYY-MM-DD>T00:00:00Z" \
  -F description=@/tmp/milestone.md --jq '{number, title, due_on, html_url}'
```
- 更新する場合（手順2で同じ名前の空の目標があったとき）：
  ```bash
  gh api -X PATCH "repos/{owner}/{repo}/milestones/<番号>" -F description=@/tmp/milestone.md
  ```
- 手順4の (b) が選ばれていれば、既存の目標の説明を承認された文面で更新する（同じ `PATCH`）。
- 失敗したら止めて、エラーをそのまま報告する（名前の重複、権限など）。

### 7. 確かめる
```bash
python3 "$(git rev-parse --show-toplevel)/.agents/skills/testfirst-workflow/scripts/milestone_scan.py" scope "<名前>"
```
- 対象の工程の根拠が「説明の「対象の工程」」になっていること（「推定」や「未記入」なら、説明の書き方を直して更新する）。
- 「付け替え（迷いなし）」「範囲の重複（要判断）」に出た既存の Issue は、ここでは動かさない。`plan` がこの結果を使って付け替えと判断を行う。

### 8. 報告する
- 作った Milestone：番号、名前、URL、期限、対象の工程。
- 手順7で見つかった、この目標に入りそうな既存の Issue の数（付け替え・要判断）。
- 次の一手：Issue を洗い出すなら `$testfirst-plan <名前>`、最後まで自律的に進めるなら `$testfirst-achieve <名前>`。エージェントのチームに任せるなら `$testfirst-achieve <名前> --assign <チーム>`（チームは `$testfirst-teambuilding` で作る。説明の「## チーム」に記録される）。
- TASK.md と依存関係の図には、Milestone の変更をきっかけに自動で目標の見出しが出る（手動で実行しない）。

## 守ること

- Issue の起票・付け替え・クローズは行わない（`plan`・`triage`・`achieve` の役目）。
- 既存の Milestone の説明の書き換え、開き直しは、ユーザーが文面または操作を承認したときだけ行う。Milestone のクローズ・削除は行わない。
- 何度実行しても、同じ名前の Milestone を二重に作らない（手順2）。
