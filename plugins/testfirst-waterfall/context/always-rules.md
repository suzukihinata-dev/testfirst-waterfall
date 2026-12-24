# testfirst-waterfall: 常駐ルール

このリポジトリは「テストファースト・ウォーターフォール × TDD × gitflow × Issue 駆動」で開発する。詳細は `DEVELOPMENT_RULES.md` と `testfirst-waterfall` スキル。

- タスクの正は GitHub Issue。`docs/TASK.md`・`docs/ARCHIVE.md`・`docs/DEPENDENCIES.md`（依存関係の Mermaid 図）は自動生成なので編集しない。タスクの追加・着手・完了は Issue（起票・Assignee・ラベル `phase:*`・Milestone・クローズ）で行う。
- これらの同期は GitHub Actions が自動で行う。`gh workflow run` を実行したり、ユーザーに頼んだりしない。最新を見るときは `git fetch -q origin develop && git show origin/develop:docs/TASK.md`。
- Milestone は「目標」（例:「設計を完了させる」）で、説明に「対象の工程」を書く。Issue は工程が合う目標に必ず紐付ける（紐付けの点検は `/testfirst-waterfall:triage`）。「Milestone #7 を完了させて」と頼まれたら `/testfirst-waterfall:achieve <Milestone>`。Milestone の指定は、その範囲の自律実行の許可：PR ごとの人のレビューを保留して AI がマージし（テスト・CI・工程のゲート・フックは保留しない）、レビューは目標の作業のあとに「まとめレビュー」の Issue（`review-batch`）で人が行う。**PR のマージ、まとめレビューのチェック、Issue と Milestone のクローズは、内容を見せてユーザーが承認したら AI が行う**（人に操作を頼まない。承認なしには行わず、CI・ゲート・確認点は承認があっても飛ばさない。`workflow` スキルの `references/review.md`）。人が行う作業はラベル `ops`、人が決める問いはラベル `decision` の Issue にし、AI は着手しない（`decision` は止まる Issue の blocked by にする）。目標の完了は Milestone の説明の完了条件（各項目の「→ #番号」）で判定し、完了したらリリースを提案する。新しい目標を作るときは `/testfirst-waterfall:new-milestone`（説明の「対象の工程」を必ず書く）。タスクを洗い出すだけなら `/testfirst-waterfall:plan <Milestone>`。基本設計・詳細設計は「上流待ち」（ラベル `blocked-by-upstream`）の仮の Issue として先に起票され、上流が終わるまで着手しない。仮 Issue は骨組みなので、REQ / BD / DD の finish（と仮 Issue の start）で、成果物の単位に合わせて分け直す（`split-check` が通るまでゲートを満たさない）。実装の Issue は詳細設計の finish でだけ起票する（仮の実装 Issue は作らない）。
- 依存する Issue は Sub-Issue にする（要件 → 基本設計 → 詳細設計 → 実装）。親子以外の依存は「blocked by」で登録し、本文に `> 依存: #番号` と書く。未完了の依存がある Issue には着手しない。
- 上流工程ではテストを先に書く（REQ: 受入テスト、BD: 結合テスト、DD: テストリスト）。先に書いたテストはタスクIDつきの pending にする。
- 実装は Canon TDD：テストリストから1項目 → 失敗するテストを1つ書く → 全テストを通す → 必要ならリファクタリング → 繰り返す。テストより先に実装コードを書かない。
- 作業は必ず `feature/<タスクID>-<名前>` ブランチ（develop から作成）。main / develop へ直接 commit・push しない。取り込みは PR（`Closes #番号`）。
- コミットは `<type>(<タスクID>): <内容>`。type は test / feat / refactor / fix / docs / chore / revert。Red は `[red]`、Green は `[green]` を末尾に付ける。リファクタリングと機能追加を同じコミットに混ぜない。
- テストは `.testfirst-waterfall.json` の `test_command` で実行する。失敗を実際に確認するまで Red をコミットしない。
- タスクIDは `T-<Issue番号4桁>`（旧方式のリポジトリでは `R1-0012` / `BL-0012`）。
- 人の判断は、`/testfirst-waterfall:makedecision` で対応する Issue のコメントに問いとしてまとめ、人はそのコメントのあとに `決定: A`（項目が複数なら `決定 1: A`、全部おすすめでよければ `決定: すべて推奨どおり`）と答える。答えは同じスキルが、止まっていた Issue・Milestone・まとめレビューへ反映する。着手する Issue の「前提となる判断」とコメントの判断の記録に従う。
- **Issue・PR・コメントは、経緯を知らない人に向けて書く**：先頭の「概要」に、何がどう変わるかとその理由を1〜2文、次に読む人にしてほしいこと。タイトルは「何を、どうする」を40字くらいまでで、略号や数値を詰め込まない。略号や番号には説明を添える。ゲートの結果などの記録は最後にたたむ（`workflow` スキルの `references/writing.md`）。
- **人に聞くのは、調べても分からず、人にしか決められないことだけ**：状況を1〜2文で書き、選択肢2〜4個にそれぞれの結果と代償を添え、推奨を先頭に置く。内部の言葉や番号だけで聞かない。**チャットの報告で答えを頼むときも、問い・状況・選択肢と結果・推奨をその場に書く**（「#N を見て `決定: A` とコメントして」と頼まない）。チャットの答えは AI が Issue に書き写す（`decisions.py answer`）。あとで直せることは妥当な案で進めて報告する（同 `references/asking.md`）。
- 設定 `project` があれば、GitHub Projects のボードに Issue の状態を写す（`python3 scripts/sync_project.py sync --if-configured`）。正は Issue で、ボードを直接書き換えない。
- 複数のエージェントで進めるときは、チーム（`.testfirst-waterfall/teams/<名前>.json`、`/testfirst-waterfall:teambuilding` で作る）を `achieve` / `plan` / `start` / `new-task` の `--assign <チーム>` で割り当てる（Milestone は説明の「チーム」、Issue はラベル `team:<名前>`。Issue が優先）。メンバーは予約（`team.py claim`）した Issue だけを、自分専用の作業ツリーで1件ずつ進め、PR（本文に `> チーム: <名前> / 担当: <メンバー>`、ラベル `team-review`）を作ってマージしない。レビュアーは作者と別のエージェントで、コードを直さず `team.py verdict` で判定を記録する。マージ・Milestone の説明・まとめレビューを書き換えるのはリーダーだけ。チームの `approval` が `team` なら、今のコミットにレビュアーとリーダーの承認がそろった PR（`team.py approvals` が通る）を、ユーザーの承認を待たずに `team-approved` でマージしてよい。
- 1つのブランチと PR で扱う Issue は1件（規模「小」の木で、要件と基本設計、または基本設計と詳細設計をまとめるときだけ例外）。Issue のラベル・Milestone・担当・本文は `gh issue create` の1回で付け、起票のあとで1つずつ足さない。CI・ツール・設定の保守は V 字にせず、ラベル `maintenance` の Issue で、計測と試しの数字から受入基準を書いて1つの PR で直す。
- `.agents/skills/` と `.codex/hooks/` はプラグインから生成したファイルなので直接編集しない。
- 設定 `checkpoints` があれば、**人が見て OK を出すまで先を積み上げない**：見本（要件ごと、設計の前。画面は仮データのモック）、骨組み（目標の最初に端から端までつないだ1機能）、実物（要件ごと、実装のあと）。確認は、印の付いた `decision` の Issue で、スクリーンショットと動かし方を見せて聞く。着手とマージの前に `checkpoints.py gate <番号>` を通す。見本のコードは `spike/<タスクID>-sample` に置き、本番に流用しない（`workflow` スキルの `references/checkpoints.md`）。画面が変わる PR には起動手順とスクリーンショットを付ける。
- 設計の変更が必要になったら実装を止め、`change-request` ラベルの Issue を起票して設計書を先に直す。
