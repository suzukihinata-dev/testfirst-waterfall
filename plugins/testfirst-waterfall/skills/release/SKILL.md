---
name: release
description: >
  This skill should be used when the user runs /testfirst-waterfall:release or asks to
  "リリースして", "release ブランチを切って", "R1 を出して", or "ship milestone R1" in a
  repository using the test-first waterfall method. It runs the gitflow release for a
  Milestone through pull requests, verifies CI on the release branch, tags the version,
  and closes the Milestone.
argument-hint: "<Milestone 名（複数可）> <バージョン>（例: \"ログイン機能のリリース\" v1.0.0）"
disable-model-invocation: true
metadata:
  version: "0.16.0"
---

# リリース（ST フェーズ）

引数: `$ARGUMENTS`（例: `"ログイン機能のリリース" v1.0.0`）。リリースに含める Milestone（1つ以上）とバージョン。

main / develop へのローカルでのマージと直接の push はフックでブロックされる。取り込みはすべて PR で行う。

## 手順

1. **準備の確認**
   - Milestone の Open な Issue を一覧する（`gh issue list --milestone "<Milestone>" --state open`（含める Milestone ごと））。IMP / DD / BD / REQ が残っていれば止めて報告する。
   - Milestone に Issue が1件もない場合は、リリースするものがないと報告して止まる。完了済みの Issue を後から付け替えて数を合わせることはしない（ARCHIVE.md の履歴が変わるため）。紐付けが疑わしければ `/testfirst-waterfall:triage` を提案する。
   - 引数にバージョンがなければ、ユーザーに聞く。

2. **release ブランチ**
   ```bash
   git fetch origin
   git switch -c release/<バージョン> origin/develop
   git push -u origin release/<バージョン>
   ```

3. **手元での検査**
   - `.testfirst-waterfall.json` の `test_command` で全テストを実行する。
   - pending が残っていないか確認する（`workflow` スキルの `references/pending-tests.md` の release 前の検査）。1件でもあれば止めて報告する。

4. **CI での検査（必須）**
   release ブランチの最新コミットで、Test ワークフローの `test` が成功していることを確かめる（生成スクリプトのテストと pending の検査は、`test` の中の step。0.11 までの版のワークフローなら、`tooling`・`no-pending` のジョブも成功していること）。main 向けの PR ではイベントが来ないことがあるため、**release ブランチへの push の実行結果を正とする**。
   ```bash
   sha=$(git rev-parse HEAD)
   run=$(gh run list --workflow test.yml --branch release/<バージョン> --limit 10 \
         --json databaseId,headSha --jq "[.[] | select(.headSha==\"$sha\")][0].databaseId")
   gh run watch "$run" --exit-status
   gh run view "$run" --json jobs --jq '.jobs[] | {name, conclusion}'
   ```
   - 2分待っても実行が見つからない場合は、`gh workflow run test.yml --ref release/<バージョン>` で起動し、同じ手順で確かめる。それでも見つからなければ止めて報告する。
   - 3つのジョブのどれかが `success` でなければ止める（`skipped` も不可）。失敗のログ（`gh run view "$run" --log-failed`）を読んで原因を報告する。
   - ST の修正を release ブランチにマージしたあとは、最新のコミットで改めてこの確認を行う。

5. **システム・受入テスト**
   - CI の結果（ジョブごとの結果と実行の URL）、自動テストの結果、人が確認すべき項目（要件定義書の受入基準）をユーザーに一覧で示す。
   - 不具合が見つかったら `/testfirst-waterfall:new-task st ...` で起票し、`release/<バージョン>` から切った feature ブランチで TDD で直す（再現テスト → 修正）。PR の base は `release/<バージョン>`。

6. **承認を得る**：受入の結果を見せ、main へのマージ、タグ、公開、Milestone のクローズまで行ってよいかを、まとめて1回で聞く。承認されるまで次へ進まない。

7. **main への取り込み**（承認後）
   ```bash
   gh pr create --base main --head release/<バージョン> --title "release: <バージョン>" --body "Milestone: <Milestone 名の一覧>

   CI（release/<バージョン> の最新コミット）: <実行の URL>"
   gh pr checks <PR番号> --watch
   ```
   - PR にチェックが出ない場合でも、手順4で同じコミットの CI が成功していれば進めてよい。その旨をユーザーに伝える。
   - マージとタグ付けは、「<バージョン> を main にマージし、タグを付けて公開する」ことをユーザーが承認したときだけ、AI が行う（手順6の承認でこの3つを聞いていれば、聞き直さない）。マージ前に、PR の head が手順4で確かめたコミットと同じであることを確認する（`gh pr view <PR番号> --json headRefOid`）。
   ```bash
   gh pr merge <PR番号> --merge
   gh release create <バージョン> --target main --title "<バージョン>" --generate-notes
   ```

8. **develop へ戻す**
   ```bash
   git fetch origin
   git rev-list --count origin/develop..origin/release/<バージョン>
   ```
   - 0 なら、release ブランチに develop にない変更（ST の修正など）がないので、戻しの PR は作らない。その旨を報告する。
   - 1 以上なら PR を作る。
     ```bash
     gh pr create --base develop --head release/<バージョン> --title "release: <バージョン> を develop に戻す" --body ""
     ```

9. **Milestone のクローズ**（`references/github-ops.md` の「Milestone」）。手順6で承認されていれば AI が閉じる。ARCHIVE.md への移動は自動で行われる。数分後に `git fetch -q origin develop && git show origin/develop:docs/ARCHIVE.md` で確認する。

10. 作った PR、CI の結果、タグ、戻しの PR の有無、クローズした Milestone を報告する。
