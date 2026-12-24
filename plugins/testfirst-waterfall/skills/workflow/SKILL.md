---
name: workflow
description: >
  This skill should be used when working in a repository that has `.testfirst-waterfall.json`
  or `DEVELOPMENT_RULES.md`, or when the user asks to "implement Issue #N", "TDDで実装して",
  "要件定義して", "基本設計して", "詳細設計して", "テストを先に書いて", "タスクを起票して",
  "次のタスクに着手して", or mentions TASK.md, Sub-Issue, gitflow, pending tests, or the
  test-first waterfall method. It defines how to run V-model phases with tests written first,
  implement with Canon TDD, and manage tasks only through GitHub Issues.
metadata:
  version: "0.16.0"
---

# テストファースト・ウォーターフォール（作業手順）

V字モデルの上流工程で、対応するテストを先に書く。実装は Canon TDD の二重ループで進める。タスクは GitHub Issue だけで管理する。

## 0. 最初に確認する

1. リポジトリ直下に `.testfirst-waterfall.json` があるか確認する。なければ `/testfirst-waterfall:setup` を提案して止まる。
2. `.testfirst-waterfall.json` の `test_command`（テストの実行コマンド）を確認する。未設定なら `/testfirst-waterfall:setup`（更新モード）を提案する。
3. リポジトリに `DEVELOPMENT_RULES.md` があれば読む。このスキルと食い違う場合はリポジトリ側を優先する。
4. 対象の Issue を特定する（`gh issue view <番号> --json number,title,body,labels,milestone,assignees`）。Issue がない作業は始めず、先に `/testfirst-waterfall:new-task` で起票する。
5. ラベル `phase:*` からフェーズを判定し、`references/phases.md` の該当する節を読む。

## 1. 絶対ルール

- `docs/TASK.md`・`docs/ARCHIVE.md`・`docs/DEPENDENCIES.md` を編集しない。Issue から自動生成される。
- タスクの追加・着手・完了は Issue の操作で行う（起票、Assignee、ラベル、Milestone、クローズ）。
- 依存する Issue は Sub-Issue でつなぐ（REQ → BD → DD → IMP）。親子以外の依存は「blocked by」と本文の `> 依存: #番号` で表す（`references/github-ops.md`）。
- 作業は `feature/<タスクID>-<短い英語名>` ブランチで行う。main / develop に直接 commit・push しない。
- テストより先に実装コードを書かない。例外は、本番に入れない見本（`spike/<タスクID>-sample` のブランチ）だけ。
- 設定 `checkpoints` があれば、人が見て OK を出すまで先を積み上げない：見本（設計の前）、骨組み（目標の最初の1機能）、実物（要件ごと）。着手とマージの前に `checkpoints.py gate <番号>` を通す（`references/checkpoints.md`）。
- コミットは `<type>(<タスクID>): <内容>`。タスクIDは `T-<Issue番号4桁>`（旧方式のリポジトリでは `R1-0012` / `BL-0012`。`.testfirst-waterfall.json` の `task_id_style` で分かる）。
- Milestone は「目標」（例:「設計を完了させる」）。`number` 方式ではタスクIDに影響しないので、目標に合わせて付け替えてよい。旧方式（`milestone`）では、着手後と完了後に付け替えない。
- ラベル `blocked-by-upstream`（上流待ち）の Issue には着手しない。`start` が上流のゲートを確かめてからラベルを外す。
- テストは必ず `test_command` で実行する。実行できない（`command not found` など）ときは、テストの結果を推測で扱わず、コミットもしない。
- 違反するとフックにブロックされる。ブロックされたら回避しようとせず、メッセージに書かれた正しい手順に切り替える。

## 2. フェーズの全体像

| フェーズ | 成果物 | 先に書くテスト | ゲート |
|---|---|---|---|
| REQ 要件定義 | `docs/requirements/*.md`、見本 | 受入テスト `tests/acceptance/`（pending） | 全要件に受入テストがある。見本に人の OK がある（`checkpoints`） |
| BD 基本設計 | `docs/design/basic/*.md`、IFスタブ | 結合テスト `tests/integration/`（pending） | IFごとに結合テスト、スタブがビルドできる |
| DD 詳細設計 | `docs/design/detail/*.md` | テストリスト（チェックリスト） | テストリストがレビュー済み（`review` の設定による） |
| IMP 実装 | コード、単体テスト | ― | CI Green、pending の印を外した、テストリスト完了 |
| ST 受入 | release ブランチ | ― | pending ゼロ、承認 |

各フェーズの詳しい手順とコマンドは `references/phases.md` にある。

## 3. 実装（IMP）の進め方：二重ループ

1. 外側：この Issue に紐づく pending の受入テスト／結合テストを1つ選び、印を外して Red にする。
2. 内側（Canon TDD）：
   1. Issue のテストリストから1項目選ぶ。
   2. その項目の単体テストを1つ書き、`test_command` で実行して失敗を確認する → `test(<ID>): <項目> [red]`
   3. 全テストを通す最小の変更をする → `feat(<ID>): <項目> [green]`
   4. 必要ならリファクタリングする（全テストが Green のまま）→ `refactor(<ID>): <内容>`
   5. Issue 本文と詳細設計書のテストリストにチェックを付け、2-1 に戻る。
3. 外側のテストが Green になったら、次の外側テストへ進む。

詳細（一度に1つだけテストを書く、Red で止めない、テストリストの増やし方、よくある失敗）は `references/tdd-loop.md` を読む。

## 4. 作業中に新しいタスクが出たとき

| 状況 | 対応 |
|---|---|
| 今の Issue のテストリストに収まる | Issue 本文と詳細設計書のテストリストに1行足す |
| 新しい目標（Milestone）が必要 | `/testfirst-waterfall:new-milestone <名前>` で説明付きの目標を作る |
| Milestone の範囲で、まとまった作業を洗い出したい | `/testfirst-waterfall:plan <Milestone>` で分解する |
| Milestone を最後まで進めたい | `/testfirst-waterfall:achieve <Milestone>` |
| 複数のエージェントで並列に進めたい | `/testfirst-waterfall:teambuilding` でチーム（役割と連携）を作り、`/testfirst-waterfall:achieve <Milestone> --assign <チーム>` |
| CI・ツール・設定の保守の作業 | V 字にせず、`/testfirst-waterfall:new-task maint <タイトル>`（ラベル `maintenance`）。まず計測と試しで数字を取り、受入基準を書いてから1つの PR で直す（`references/phases.md` の「保守・基盤の作業」） |
| 規模「小」の木で、子がただ1件 | 要件と基本設計、または基本設計と詳細設計を1つの PR にまとめてよい（`references/phases.md` の「まとめた PR」） |
| Milestone の付いていない Issue がある | `/testfirst-waterfall:triage` で付け先を決める |
| 人が行う作業・人が決めること | ラベル `ops`／`decision` の Issue にする（AI は着手しない。`decision` は止まる Issue の blocked by に） |
| 人の判断を聞きたい・答えを反映したい | `/testfirst-waterfall:makedecision` が、判断が要るものを集めて対応する Issue のコメントとチャットで聞き、答えを止まっていた Issue・Milestone・まとめレビューへ反映する |
| ユーザーが承認した（マージ・クローズ） | AI がマージし、Issue・Milestone を閉じる（`references/review.md` の「承認を受けて、閉じる・マージする」） |
| 新しい作業だが設計は変わらない | `/testfirst-waterfall:new-task` で起票し、今の Issue の親の Sub-Issue にする |
| 設計の変更が必要 | 実装を止める。`change-request` ラベルの BD / DD Issue を起票し、ユーザーに報告して指示を待つ |
| 要件があいまい | 推測で実装せず、ユーザーに質問する（聞き方は `references/asking.md`） |
| Issue・PR・コメントを書く | `references/writing.md` に従う（先頭に結論、略号に説明、タイトルは1つのことだけ） |

## 5. 参照ファイル

- `references/phases.md`：フェーズごとの手順、成果物、ゲートの確認方法
- `references/tdd-loop.md`：二重ループ TDD の詳細とコミットの規律
- `references/github-ops.md`：Issue・Sub-Issue・Milestone・PR の `gh` コマンド集
- `references/writing.md`：Issue・PR・コメント・まとめレビューの書き方。**書く前に読む**
- `references/asking.md`：人への質問と承認の求め方。**聞く前に読む**
- `references/checkpoints.md`：人が見て確かめる確認点（見本・骨組み・実物）の作り方、見せ方、答えの反映
- `references/pending-tests.md`：言語ごとの pending テストの書き方と検査方法
- `references/review.md`：レビューのゲート（`approve` / `self`）の満たし方と確認方法、まとめレビュー、チームのレビュー（レビュアー → リーダーの承認）
- `scripts/milestone_scan.py`：Issue と Milestone の点検（`scan`）、Milestone の範囲の点検（`scope <Milestone>`：範囲の重複）、分け直しの検査（`split-check <番号>`：REQ / BD / DD のゲート）、Milestone の次に着手する Issue の判定（`next <Milestone> [--team <チーム>] [--member <メンバー>]`）。読み取り専用
- `scripts/team.py`：エージェントのチームの定義（`.testfirst-waterfall/teams/<名前>.json`）の検査と表示（`validate`・`show`）、メンバーへの指示書（`brief`）、割り当て（`assign`・`resolve`）、Issue と PR の予約（`claim`・`release`）、レビューと承認の記録と判定（`verdict`・`approvals`）、メンバーごとの受け持ち（`queue`）
- `scripts/checkpoints.py`：確認点の判定（`gate <番号>`：止まる理由があれば exit 1）。読み取り専用
- `scripts/decisions.py`：人の判断の一覧（`collect`：反映を待つ・答え待ち・まだ聞いていない候補）、Issue のコメントでの問い（`ask`）と反映の記録（`applied`）

## 6. 関連コマンド

- `/testfirst-waterfall:setup`：リポジトリへの導入
- `/testfirst-waterfall:new-milestone [名前]`：Milestone（目標）を、目的・対象の工程・スコープ・完了条件・期限の説明付きで作る（既存の目標との重複を点検）
- `/testfirst-waterfall:plan <Milestone>`：Milestone の目的・対象の工程・期限から Issue を分解・起票する（下流は上流待ちの仮の Issue として）
- `/testfirst-waterfall:achieve <Milestone>`：Milestone を指定するだけで、紐付け → 分解 → 着手できる Issue を1つのブランチで1件ずつ start → finish → マージで自律的に進める（CI を待つあいだは、依存のないほかの Issue を進める）。人のレビューは保留し、目標の作業のあとに「まとめレビュー」の Issue でまとめて行う（`references/review.md`）
- `/testfirst-waterfall:triage`：Issue と Milestone の紐付けを点検し、付け先を提案して付け替える
- `/testfirst-waterfall:teambuilding [チーム名]`：エージェントのチームの役割（リーダー・作業・レビュアー）と連携、承認の方式を定義する。`achieve` / `plan` / `start` / `new-task` の `--assign <チーム>` で割り当てる
- `/testfirst-waterfall:makedecision [<Milestone>|#<Issue>]`：人の判断が要るものを集めて、対応する Issue のコメントにまとめて書き、コメントに書かれた答えを、止まっていた Issue・Milestone・まとめレビュー・起票へ反映する
- `/testfirst-waterfall:new-task`：Issue の起票（Sub-Issue の接続まで）
- `/testfirst-waterfall:start <番号>`：着手（担当の割り当て、ブランチ作成、手順の開始）
- `/testfirst-waterfall:finish`：ゲートの確認と PR の作成
- `/testfirst-waterfall:release <Milestone> <バージョン>`：release の進行
