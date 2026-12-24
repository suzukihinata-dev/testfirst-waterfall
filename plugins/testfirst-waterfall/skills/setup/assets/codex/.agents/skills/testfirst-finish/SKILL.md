---
name: testfirst-finish
description: >
  This skill should be used when the user runs $testfirst-finish or asks to
  "PR を出して", "このタスクを完了して", "ゲートを確認して", or "wrap up this Issue" in a
  repository using the test-first waterfall method. It checks the phase gate, pushes the
  feature branch, and opens a pull request that closes the Issue. With --as <member> it opens the PR
  for the agent team's review instead of merging.
---

<!-- testfirst-waterfall プラグインから自動生成（tools/build_codex_assets.py）。直接編集しない。 -->

# 完了（ゲートの確認と PR 作成）

引数: ユーザーの依頼文から読み取る。

## 手順

1. 対象の Issue を決める。引数がなければ、現在のブランチ名 `feature/<タスクID>-...` の Issue 番号を使う。
2. フェーズのゲートを確認する（`testfirst-workflow` スキルの `references/phases.md`）。各項目を実際に実行して確かめ、結果を記録する。
   - **まとめた PR**（規模「小」の木で、親とただ1つの子を同じブランチで進めたとき。`references/phases.md` の「まとめた PR」）は、閉じる Issue それぞれの工程のゲートを確かめる（例：要件と基本設計なら、REQ と BD の両方の項目と、それぞれの分け直しの検査）。
   - 共通：`.testfirst-waterfall.json` の `test_command` で全テストを実行して Green。
   - IMP：`grep -rn "<タスクID>" tests/` で pending の印が残っていない。Issue 本文の「外側のテスト」欄に挙がったテストにも、pending の印（理由が他のタスクIDのままのものを含む）が残っていない。Issue 本文のテストリストがすべてチェック済み。
   - 画面が変わる実装：実際に起動して見る。PR の「画面」に起動手順とスクリーンショットを書く（`references/checkpoints.md` の「画面が変わる PR」）。
   - REQ：設定 `checkpoints` の `sample` が `true` なら、見本ができていて、スクリーンショットか入出力の例が要件定義書にある。または Issue に `> 見本: 不要（理由）` がある。
   - BD / DD / IMP：`python3 "$(git rev-parse --show-toplevel)/.agents/skills/testfirst-workflow/scripts/checkpoints.py" gate <番号>` が exit 0 で通る（まとめた PR は、子の基本設計の番号で）。
   - REQ / BD：先に書いたテストが pending として扱われ、失敗にならない。対応表の確認（REQ ↔ 受入テスト、IF ↔ 結合テスト）。
   - REQ / BD / DD：**分け直しの検査** `python3 "$(git rev-parse --show-toplevel)/.agents/skills/testfirst-workflow/scripts/milestone_scan.py" split-check <番号>` が exit 0 で通る（ラベル `maintenance` の Issue は設計の木の外なので、検査は省かれる）。子の Issue が仮のまま（本文に「上流完了後に確定」）なら、この Issue の成果物（要件定義書・基本設計書・詳細設計書）の単位に合わせて、1つ目の単位に書き直し、残りを `$testfirst-new-task` で起票する。仮の Issue があるだけでは、子を起票したことにならない。
   - ラベル `maintenance` の保守・基盤の作業：上の工程の項目の代わりに、`references/phases.md` の「保守・基盤の作業」の3・4（本文の受入基準を、試しの前と後の数字で満たしている）を確かめる。共通の全テストは行う。
   - DD：IMP の Sub-Issue を、テストリスト10項目以内ごとに起票済み（順序があれば依存も登録）。レビューのゲートは PR を作ったあとに扱う（手順5）。
3. 満たしていない項目があれば、PR を作らずに一覧で報告し、続けて直すかユーザーに聞く。
4. すべて満たしていれば、push して PR を作る（`references/github-ops.md` の「Pull Request」）。
   - base：通常は `develop`。ST の修正は `release/<バージョン>`。
   - タイトル：`<type>(<タスクID>): <内容>`（内容は「何がどうなるか」を40字くらいまでで。実験番号や数値を詰め込まない）
   - 本文：`.github/PULL_REQUEST_TEMPLATE.md` の形で、`../testfirst-workflow/references/writing.md` に従って書く。1行目に `Closes #<番号>`、続けて概要・見てほしいところ・変わること・確かめたこと。ゲートの確認結果は最後にたたむ。**出す前に、タイトルと「概要」だけで、経緯を知らない人に通じるかを読み直す。** まとめた PR は、子の Issue も `Closes #<子の番号>` で閉じ、ゲートの確認結果を工程ごとに書く（タイトルとブランチは親のタスクID）
   - `--as <メンバー>`（チームのメンバー）のとき：本文の2行目に `> チーム: <チーム> / 担当: <メンバー>` を入れ（承認の判定がこの行で作者を見分ける）、ラベル `team-review` を付ける（`gh pr create ... --label team-review`）。置いた仮定は `## 仮定（まとめレビューで確認）` に書く。
5. `achieve` の自律実行の中で呼ばれた場合と、`--as` のときは、このステップを行わない（`--as` のレビューはチームのレビュアーが行う）（レビューはまとめレビューに記録する。`references/review.md` の「まとめレビュー」）。それ以外で、DD の PR で `review` が `self` の場合は、`testfirst-workflow` スキルの `references/review.md` のセルフレビューのコメントを PR に投稿する。チェックは付けず、ユーザーに確認とチェックを頼む。`approve` の場合は、他のメンバーにレビューを依頼するよう伝える。
   - PR を作ったら、ボードを使っていれば写す：`python3 scripts/sync_project.py sync --if-configured`（`achieve` の中と `--as` のときは、まとめて写すので行わない）。
   - **見て確かめる確認点**（`references/checkpoints.md`。`achieve` の中と `--as` でも行う）：
     - REQ の PR を作ったあと、`checkpoints.py gate <番号>` が「見本の確認がまだ」なら、確認の Issue を作り、見せて聞く。OK が出るまで PR をマージしないことを伝える。
     - IMP の PR では、これが要件の木の最後の実装なら、マージのあとで骨組みまたは実物の確認が要ることを報告に書く（`achieve` の中では `achieve` が行う）。
6. CI の結果を待つ：`gh pr checks <PR番号> --watch`
   - `achieve` の自律実行の中では待たない。PR の番号を返して、`achieve` に戻る（`achieve` の手順3の2で、ほかの作業のあいだに確かめる）。
   - 上流（要件・基本設計・詳細設計）の PR で、変えたのが `docs/` とテストのファイルだけなら、CI は変わったテストだけを流す（全テストは手元のゲートで確かめている）。スタブやコードを含む PR は、CI でも全テストを流す。
   - 手元のゲートでは通ったのに CI で落ちた場合は、まず実行環境の違い（言語の版、OS、環境変数、DB の有無）を疑う。CI のログで原因を確かめ、コードを直すか、版の違いなら `setup` の更新モード（§2 の4）を提案する。
   - チェックが1つもない場合は「CI Green」を満たしたと書かず、Test ワークフローがないことを報告し、Claude Code の `/testfirst-waterfall:setup` の更新モードを提案する。
   - 失敗した場合は、ログ（`gh run view <run-id> --log-failed`）を読んで原因を報告し、直すかユーザーに聞く。
7. 報告する：何が変わったかを1文、見てほしいところ、PR の URL、CI の結果の順に書く。続けて、この PR をマージしてよいかを聞き、**承認されたら AI がマージする**（`testfirst-workflow` スキルの `references/review.md` の「承認を受けて、閉じる・マージする」）。承認の前にはマージしない。`--as` のときは、リーダーへの報告として、PR 番号・ゲートの確認結果・仮定・起票した Issue を最後に書いて終える（マージはリーダーが、レビュアーとリーダーの承認のあとに行う）。例外は、ユーザーに明示的に頼まれた場合と、`$testfirst-achieve` の自律実行（Milestone の指定がその範囲のマージの許可。CI が Green のときだけ、ラベル `review-deferred` を付けて merge commit でマージする。develop の必須チェックに `test` と `link`（設定 `ci_single_job` が `true` なら `test`）があるなら、自動マージ `gh pr merge --auto --merge` を予約してよい）。
