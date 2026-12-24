---
name: teambuilding
description: >
  This skill should be used when the user runs /testfirst-waterfall:teambuilding or asks
  "チームを作って", "エージェントのチームを定義して", "役割を決めて", "マルチエージェントで回したい",
  "チームの構成を変えて", or "build an agent team" in a repository using the test-first waterfall
  method. It defines an agent team (roles, members, which phases each role takes, who reviews whom,
  and whether reviewer + leader approval can merge without the user), validates it, and commits it
  as .testfirst-waterfall/teams/<name>.json so that achieve / plan / start / new-task can take
  --assign <team>.
argument-hint: "[チーム名] [--preset standard|small|design|impl] [--edit]"
metadata:
  version: "0.16.0"
---

# エージェントのチームを作る（teambuilding）

引数: `$ARGUMENTS`

## 考え方

- **チームは「役割」と「連携」の定義。** 役割には3つの種類（kind）がある。
  - `leader`（ちょうど1人）：着手できる Issue を、工程を受け持つ役割のメンバーに予約して割り当てる。レビュアーの承認のあとに承認してマージする。Milestone の説明・まとめレビュー・マージを書き換えるのはリーダーだけ（同時に書き換えて壊さないため）。受け持つ役割のない工程は自分で進める。
  - `worker`：受け持つ工程（`phases`）の Issue を、`start` → 工程の作業 → `finish` で PR にする。マージしない。
  - `reviewer`：作者とは別の目で PR を確かめ、承認か修正の依頼を記録する。コードを直さない。マージしない。
- **連携は「作業 → レビュー → リーダーの承認 → マージ」。** 作業の役割ごとに、どのレビュアーの役割が見るか（`review_by`）を決める。修正の依頼の往復は `review_rounds` 回までで、超えたら人の判断に回す。
- **承認の方式（`approval`）。**
  - `team`（既定）：レビュアーとリーダーの両方が、PR の今のコミットに承認を記録したら、ユーザーの承認を待たずにマージする（ラベル `team-approved`）。まとめレビューの確認項目には入れない。
  - `human`：AI のレビューのあとも、これまでどおり `review-deferred` でマージし、まとめレビューで人が確かめる。
  - どちらでも、テスト・工程のゲート・CI・フック・ブランチ保護は飛ばさない。
- **並列の度合い（`max_parallel`）。** 同時に進める Issue の数の上限。作業のメンバーの数を超えては並ばない。CI の runner の台数（設定 `ci_runners`）を超えて並べても、PR の CI は台数ずつしか流れず、待ちが伸びるだけ（`team.py validate` が警告する）。
- **動かし方は2通り、定義は共通。**
  - リーダー方式：`achieve <Milestone> --assign <チーム>` のセッションがリーダーになり、メンバーをサブエージェント（worktree で分離）として起動する。
  - 独立セッション方式：メンバーごとに別のセッション（Claude Code・Codex を混ぜてよい）で `achieve <Milestone> --as <メンバー>` を動かす。Issue と PR は、コメントの印による予約で取り合う（先に書いた方が勝つ）。
- **定義はリポジトリに置く**：`.testfirst-waterfall/teams/<名前>.json`。ほかのメンバー（別のセッション・別の作業ツリー）も同じ定義を読むので、develop にマージしてから使う。
- 判定はスクリプトで行う：
  ```bash
  python3 "${CLAUDE_PLUGIN_ROOT}/skills/workflow/scripts/team.py" presets|init|list|validate|show|brief ...
  ```

## 定義の形

```json
{
  "name": "alpha",
  "description": "設計1・実装2・レビュー1。要件から実装まで",
  "approval": "team",
  "max_parallel": 3,
  "review_rounds": 2,
  "roles": {
    "leader":      {"kind": "leader",   "count": 1},
    "designer":    {"kind": "worker",   "count": 1, "phases": ["REQ", "BD", "DD"], "review_by": "reviewer"},
    "implementer": {"kind": "worker",   "count": 2, "phases": ["IMP", "ST"], "review_by": "reviewer",
                    "model": "sonnet", "instructions": "型ヒントを必ず書く"},
    "reviewer":    {"kind": "reviewer", "count": 1, "agent": "claude-code", "model": "opus"}
  }
}
```

| キー | 意味 |
|---|---|
| `name` | チーム名（英小文字・数字・ハイフン。ファイル名と同じ） |
| `approval` | `team`（レビュアー＋リーダーの承認でユーザーの承認を省いてマージ）／ `human`（まとめレビューで人が確かめる） |
| `max_parallel` | 同時に進める Issue の上限 |
| `review_rounds` | 修正の依頼の往復の上限（超えたら人の判断へ） |
| `roles.<役割>.kind` | `leader` / `worker` / `reviewer` |
| `roles.<役割>.count` | 人数。メンバー名は1人なら役割名、2人以上なら `<役割>-<番号>`（例 `implementer-2`） |
| `roles.<役割>.phases` | worker が受け持つ工程（`REQ` `BD` `DD` `IMP` `ST`）。1つの工程を2つの役割で受け持たない |
| `roles.<役割>.review_by` | worker の PR を見るレビュアーの役割（レビュアーの役割が1つなら省略可） |
| `roles.<役割>.agent` | `claude-code` / `codex` / `any`（独立セッション方式で、どのエージェントで起動するかの目安） |
| `roles.<役割>.model` | サブエージェントのモデル（`sonnet`・`opus`・`haiku` など。省略時は既定） |
| `roles.<役割>.instructions` | その役割への追加の指示（指示書の末尾に付く） |

## 手順

### 1. 準備
1. `.testfirst-waterfall.json` があることを確かめる（なければ `/testfirst-waterfall:setup` を提案して止まる）。
2. 既存のチームを見る：`team.py list`。引数のチーム名が既にあれば、`--edit` がなくても編集として扱い、`team.py show <名前>` で今の定義を示す。

### 2. 聞き取る（引数と雛形で決まっていれば省く）
1. 雛形を示して選んでもらう：`team.py presets`。
   - `standard`：設計1・実装2・レビュー1（要件から実装まで）
   - `small`：開発1・レビュー1（直列。別のエージェントのレビューだけ欲しいとき）
   - `design`：設計2・レビュー1（設計を完了させる目標）
   - `impl`：実装3・レビュー2（実装の目標）
2. 次を確かめ、雛形を直す。
   - 役割と人数、受け持つ工程（どの目標で使うかを聞き、その「対象の工程」を受け持つ役割があるか）
   - 承認の方式：レビュアー＋リーダーの承認で、ユーザーの承認を待たずにマージしてよいか（`team`）、まとめレビューで人が確かめるか（`human`）
   - 同時に進める数、レビューの往復の上限
   - 役割ごとのエージェント（Claude Code / Codex）とモデル、追加の指示
3. 名前を決める（英小文字・数字・ハイフン。例：`alpha`、`design-team`）。

### 3. 下書きと点検
1. 雛形から書き、聞き取った内容で直す。
   ```bash
   python3 "${CLAUDE_PLUGIN_ROOT}/skills/workflow/scripts/team.py" init <名前> --preset <雛形> --out /tmp/<名前>.json
   ```
2. `team.py validate /tmp/<名前>.json` でエラーがないことを確かめる。警告（受け持つ役割のない工程、並びきらない `max_parallel`、runner の台数を超える `max_parallel`）は、そのままでよいかを確かめる。
3. 承認を得るために示す：`team.py show /tmp/<名前>.json`（役割の表と連携の図）と、次の点。
   - `approval: team` なら「レビュアーとリーダーが承認した PR は、あなたの承認なしでマージされます。まとめレビューには載りません（`gh pr list --label team-approved --state merged` で見られます）」
   - Issue とラベルの変更（下の4）

### 4. リポジトリに入れる（承認後）
1. ラベルを作る（なければ）：
   ```bash
   gh label create team-review --color 0E8A16 --description "チームのレビュー待ちの PR" --force
   gh label create team-approved --color 2EA44F --description "レビュアーとリーダーの承認でマージした PR" --force
   gh label create "team:<名前>" --color 0E8A16 --description "チーム <名前> が受け持つ" --force
   ```
2. Issue を起票する（タイトル「チーム <名前> の定義」（編集なら「チーム <名前> の変更」）、ラベル `phase:bd` と `maintenance`、Milestone なし）。番号から `T-<4桁>` のタスクIDを作る。
3. `git switch -c feature/<タスクID>-team-<名前> origin/develop`
4. 下書きを `.testfirst-waterfall/teams/<名前>.json` に置き、`team.py validate <名前>` をもう一度通す。
5. `test_command` を実行して Green を確かめ、コミットする：`chore(<タスクID>): チーム <名前> を定義`（変更なら `を変更`）。
6. `/testfirst-waterfall:finish` の手順で PR を作る。本文に `team.py show <名前>` の出力（役割の表と図）を入れる。
7. チームの定義は自律実行の許可の範囲を変えるので、承認の方式（`approval`）と役割を示して、マージしてよいかを必ずユーザーに聞く。承認されたら AI がマージする。

### 5. 報告する
- チームの役割の表と連携の図、承認の方式。
- PR の URL。マージしたら使えるようになること。
- 使い方：
  - 目標ごとに任せる：`/testfirst-waterfall:achieve <Milestone> --assign <名前>`（Milestone の説明の「チーム」に記録され、次からは `--assign` なしでもこのチームで進む）。分解だけなら `/testfirst-waterfall:plan <Milestone> --assign <名前>`。
  - Issue ごとに任せる：`/testfirst-waterfall:new-task ... --assign <名前>`、`/testfirst-waterfall:start <番号> --assign <名前>`（ラベル `team:<名前>`。Milestone のチームより優先）。
  - 独立セッションで動かす：メンバーごとにセッションを開き、`/testfirst-waterfall:achieve <Milestone> --as <メンバー>`（Codex では `$testfirst-achieve`）。メンバー名は `team.py show <名前>` の表にある。

## 守ること

- リーダーはちょうど1人。`approval: team` ならレビュアーの役割を必ず入れる（`validate` が止める）。
- 定義のファイルは手で書いてもよいが、必ず `team.py validate` を通してからコミットする。
- チームの定義を変える PR を、ユーザーの承認なしにマージしない（チームの承認や自律実行の許可では代えられない）。
