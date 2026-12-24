---
name: testfirst-achieve
description: >
  This skill should be used when the user runs $testfirst-achieve or asks
  "Milestone #7 を完了させて", "設計を完了させるを進めて", "この目標を終わらせて", "続きを進めて",
  or "complete milestone 7" in a repository using the test-first waterfall method. Given only a
  Milestone, it links Issues to it, decomposes it with plan, then autonomously runs start → phase
  work → finish → merge for each ready Issue, deferring human review to one batch review Issue
  that the user works through after the Milestone's work is done. With --assign <team> (or a team
  recorded on the Milestone) it runs as the team's leader and works Issues in parallel through
  member agents, reviewer approval and leader approval; with --as <member> it runs as one member.
---

<!-- testfirst-waterfall プラグインから自動生成（tools/build_codex_assets.py）。直接編集しない。 -->

# Milestone（目標）を完了させる（自律実行）

引数: ユーザーの依頼文から読み取る。

## 考え方

- **Milestone を指定することは、その範囲の自律実行を許可すること。** 範囲は、Milestone の説明の「対象の工程」と「スコープ（含む／含まない）」、つまり Milestone に入っている Issue の集合。ユーザーは「#7 を完了させて」と言うだけでよい。
- **人のレビューは、目標の作業が終わってからまとめて行う。** 実行中は、PR ごとのレビュー（DD のレビューのゲートを含む）を保留し、AI がマージして先へ進む。保留した PR はすべて「まとめレビュー」の Issue（ラベル `review-batch`）に記録する。この Issue が閉じるまで、Milestone は完了しない。
- **機械のゲートは保留しない。** テスト（`test_command`）、工程のゲート（`finish` の確認）、CI（`test`・`link`。設定 `ci_single_job` が `true` なら、紐付けの検査は `test` の中）、フックのルールは、すべて満たしてからマージする。
- **1つのブランチで1件ずつ、要件の木ごとに縦に進める。** 着手できる Issue（親と依存先が完了している、担当がいない）を選び、`start` → 工程の作業 → `finish` → マージを繰り返す。規模「小」の木では、要件と基本設計、または基本設計と詳細設計を1つの PR にまとめてよい（`testfirst-workflow` スキルの `references/phases.md` の「まとめた PR」）。既定（設定 `achieve_order: "tree"`）では、着手済みの要件の木を実装と受入テストの接続まで通してから、次の木へ進む（動くものと仮定の当否を早く確かめるため）。`"phase"` にすると、全要件 → 全基本設計 →…と工程ごとに横に進む。
- **CI を待つあいだも止まらない。** PR を作ったら、CI の結果を待たずに、着手できるほかの Issue（その PR の Issue に依存しないもの）へ進む。マージは自動マージ（`gh pr merge --auto`）に任せ、通ったことをあとで確かめる。runner が少ないと CI の待ちが長く、待つあいだ何も進まないため。CI を待つ PR は3本までにする（develop との衝突を増やさないため）。
- **見て確かめる確認点では止まる。** 設定 `checkpoints` があれば、見本（設計の前）、骨組み（最初の1要件）、実物（要件ごと）を人に見せ、OK が出るまで、その先だけを止める（`testfirst-workflow` スキルの `references/checkpoints.md`）。PR のレビューのように最後へ回さない。ずれの上に実装を積み上げないため。待つあいだは、止まっていないほかの Issue を進める。
- **人の作業（`ops`）と人の判断（`decision`）には着手しない。** 一覧にして報告し、判断を待つ Issue の下流だけを止めて、ほかは進める。判断は `$testfirst-makedecision` の手順で、対応する Issue のコメントに問いとしてまとめ、答えがコメントに書かれたら、実行のたびに反映してから進む。
- **目標の完了は、完了条件で判定する。** Issue をすべて閉じても、完了条件の各項目に対応する Issue（説明の「→ #番号」）が満たされていなければ完了ではない。
- **状態は毎回 GitHub から読み直す。** 途中で止まっても、再実行すると続きから進む。
- 判定はスクリプトで行う：
  ```bash
  python3 "$(git rev-parse --show-toplevel)/.agents/skills/testfirst-workflow/scripts/milestone_scan.py" next "<Milestone>"
  ```
  出力：進捗、期限と残りの見積もり、着手できる Issue（この順に進める）、作業中、人の判断待ち、待ち、ほかの人が担当、まとめレビュー。

## オプション

| オプション | 意味 |
|---|---|
| `--review-each` | 自律マージをやめ、PR ごとに人のレビューとマージを待つ（v0.5 までの動き）。PR を作ったら次の着手できる Issue へ進み、人の判断待ちだけになったら止まる |
| `--max <件数>` | この実行でマージまで進める Issue の数の上限。省略時は、作業の Issue がなくなるか、止まる条件に当たるまで続ける |
| `--assign <チーム>` | この Milestone をチームに任せる（`$testfirst-teambuilding` で作ったチーム）。Milestone の説明の「チーム」に記録し、このセッションがリーダーになって「チームで進める」の手順で並列に進める。記録したあとは `--assign` なしでも同じチームで進む |
| `--as <メンバー>` | 独立セッション方式。このセッションを、チームの1人のメンバー（例 `implementer-2`）として動かす（「独立セッション方式」）。リーダーのメンバー名を指定すると、サブエージェントを起動しないリーダーになる |

## 手順

### 1. 目標を確かめる
1. `.testfirst-waterfall.json` と `test_command` があることを確かめる（なければ Claude Code の `/testfirst-waterfall:setup` を提案して止まる）。
2. **答えの出た判断を先に反映する。** `python3 "$(git rev-parse --show-toplevel)/.agents/skills/testfirst-workflow/scripts/decisions.py" collect --milestone "<Milestone>" --no-overlaps` の「反映を待つ判断」を、`makedecision` の手順3で反映する（この Milestone の範囲の変更は承認なしでよい。開発のルールの変更とほかの Milestone の説明の変更はユーザーに回す）。「返信はあるが『決定』の行がない」と、解釈に迷う答えは反映せず、報告に回す。
   - まとめレビューの Issue に、人が書いた修正の依頼（印のないコメントで、まだ一覧に番号が書き添えられていないもの）があれば、`change-request` の Issue（同じ Milestone）を起票し、その番号を一覧の該当する PR の項目に書き添える。何を直すかが読み取れないものは、起票せずに報告で確かめる。
3. `milestone_scan.py next "<Milestone>"` を実行する。
4. 「対象の工程」：
   - 説明に書かれていれば、それに従う。
   - タイトルからの推定なら、推定した工程を「仮定」として記録して進む（手順5のまとめレビューで確認してもらう）。
   - 推定もできない、または完了条件もスコープも空で範囲が決められない場合だけ、`plan` の手順1に従ってユーザーに質問して止まる。
5. 期限：残りの見積もりが期限までの日数×人数を超えるなら、警告を報告に含めて進む（範囲は勝手に削らない）。
6. ほかに期限を過ぎた目標があれば、報告の最初に書く（この目標の自律実行は続ける。どちらを先にするかはユーザーが決める）。
7. 完了条件：出力の「完了条件」に「対応なし」の項目があれば、手順2で Issue に落とす。完了条件が書かれていなければ、手順1の4と同じく質問して止まる。

### 2. 範囲を整える（初回、または Issue が足りないとき）
1. **紐付け**：`$testfirst-triage` の手順2〜4を、付け先か今の Milestone がこの Milestone の候補に限って、承認を省略して行う（`--auto` と同じ。「要確認」と「（なし）」は付け替えず、報告に回す）。
2. **分解**：`$testfirst-plan <Milestone> --auto` の手順2〜6に従う（完了条件の対応表、足りない REQ / BD / DD の起票、人の作業・人の判断の起票、上流待ちの仮の Issue、期限のチェック）。完了条件の項目に「→ #番号」を書き足すのも、自律実行の許可の範囲で行い、まとめレビューに記録する。
3. 規則に反する実装の仮 Issue（`milestone_scan.py scan` の同名の表のうち、この Milestone のもの）は、`not planned` で閉じる（実装の Issue は詳細設計の finish で起票し直される）。
4. 付け替え・起票・クローズの内容は、まとめレビューの Issue（手順4の1）に「範囲の調整」として記録する。`plan` の「範囲の重複（要判断）」の Issue は付け替えず、その Issue と同じ内容の起票もしない。どの目標で扱うかの判断として、まとめレビューの「範囲の調整」に一覧を書く。

### 3. 進める（繰り返し）
チームが決まっているとき（`--assign`、または Milestone の説明の「チーム」）は、この手順の代わりに「チームで進める」に従う。
1. `milestone_scan.py next "<Milestone>"` で状況を読み直す。Issue を1件終えるごとに、手順1の2（答えの出た判断の反映）も行う。
2. **CI を待っている PR を先に片付ける**（`--review-each` のときを除く）。「PR の判断待ち」のうち、この Milestone の Issue の PR を1本ずつ見る（`gh pr view <PR番号> --json state,mergedAt,autoMergeRequest,isDraft` と `gh pr checks <PR番号>`）。前回の実行で作ったものも同じに扱う。
   - **マージの前に見本の確認を待っている**（`next` の行に「マージの前に：見本の…」）：マージも自動マージの予約もしない。確認の Issue が閉じたら、手順6でマージする。CI を待つ PR の数（3本まで）には数えない。
   - **マージ済み**：手順4の記録（まとめレビュー）をして、`git fetch origin develop` で develop を最新にする。
   - **CI が失敗**：今のブランチの作業をコミットしてから、その PR のブランチに切り替えて直し、push する（手順6の失敗の扱い）。直したら元のブランチに戻る。
   - **CI がすべて成功していて、自動マージを使っていない**（`autoMergeRequest` が空）：手順6でマージする。
   - **develop と衝突**：その PR のブランチで `git merge origin/develop` して直し、push する。
   - **CI がまだ終わっていない**：待たずに次へ。
   - **見せるものができていたら、先に見せる**：`next` の「人に見てもらう確認点」の各行について、確認の Issue がなければ作り、まだ聞いていなければ（`decisions.py collect` の「答えを待っている」「反映を待つ判断」にない）、起動して確かめ、スクリーンショットと動かし方を付けて聞く（`references/checkpoints.md` の「見せて聞く」）。小さな要件の実物は、続けて終わったものを1つにまとめてよい。
3. 次の順で、取り組む Issue を1件決める。
   1. 「作業中（自分）」があれば、その続き（ブランチ `feature/<タスクID>-…` に切り替える）。
   2. なければ「着手できる」の先頭。ただし、CI を待つ PR が3本あるときは新しく着手せず、4へ。
   3. どちらもなく、CI を待つ PR があれば、1本を `gh pr checks <PR番号> --watch` で待ってから1へ戻る。
   4. どれもなければ、手順5へ。
4. `$testfirst-start <番号>` の手順で着手する。DD のレビューが保留（PR にラベル `review-deferred`）でも、IMP に着手してよい。
5. `testfirst-workflow` スキルの `references/phases.md` の、その工程の作業を行う（IMP は `references/tdd-loop.md` の Canon TDD）。
   - **まとめた PR**：要件（または基本設計）の分け直しで、子の基本設計（または詳細設計）がただ1件になり、親と子の規模がどちらも「小」なら、子の作業も同じブランチで続けて行い、1つの PR にする（`references/phases.md` の「まとめた PR」）。それ以外は、子は子の PR で進める。
   - Issue・設計書・Milestone の記述から決められない判断は、重さで扱いを分ける。
     - **小さい判断**（その Issue の中で閉じる、あとで直しても影響が小さい）：いちばん妥当な読み方を選んで進め、PR の本文の `## 仮定（まとめレビューで確認）` に書く。
     - **重い判断**（範囲や方針が変わる、下流の多くの Issue の前提になる、外部の人や運用が関わる）：ラベル `decision` の Issue を起票し（テンプレート `decision.md`）、止まる Issue の blocked by に登録する。この Issue は進めずに、次の着手できる Issue へ移る。
   - 設定 `confirm_req_assumptions` が `true` のときは、要件の PR をマージしたあと、その PR に仮定があれば `decision` の Issue「要件 #<番号> の仮定の確認」を起票し、子の基本設計の blocked by に登録する（その木は確認まで止まり、ほかの木を進める）。見本の確認をする要件では別の Issue を作らず、見本を聞くコメントの2項目めから仮定を聞く（`--items` を項目の数に合わせる）。
6. `$testfirst-finish` の手順で、ゲートを確かめて PR を作る（セルフレビューのコメントは投稿しない。手順4で記録する）。CI の結果は待たない（手順3の2で確かめる）。
   - CI が失敗したら、原因を直して再実行する。2回直しても通らなければ、その Issue を止めて報告に回し、ほかの着手できる Issue へ進む。
7. **マージ**（`--review-each` のときは行わず、次の Issue へ）：
   0. 閉じる Issue それぞれで `python3 "$(git rev-parse --show-toplevel)/.agents/skills/testfirst-workflow/scripts/checkpoints.py" gate <Issue番号>` が exit 0 であることを確かめる。exit 1 なら、マージも自動マージの予約もせず、次の Issue へ進む。
   1. 要件・基本設計・詳細設計の PR なら、分け直しの検査 `python3 "$(git rev-parse --show-toplevel)/.agents/skills/testfirst-workflow/scripts/milestone_scan.py" split-check <Issue番号>` が通ることを確かめる（まとめた PR は、閉じる Issue それぞれで。CI の `link` も同じ検査をする）。通らなければ子の Issue を分け直してから戻る。
   2. ラベルを付ける：`gh pr edit <PR番号> --add-label review-deferred`
   3. **自動マージを使えるとき**（`gh repo view --json autoMergeAllowed` が true で、develop の必須チェックに `test` と `link`（設定 `ci_single_job` が `true` なら `test`）がある：`gh api "repos/{owner}/{repo}/branches/develop/protection/required_status_checks" --jq .contexts`）は、CI の途中でも自動マージを予約して、次の Issue へ進む。CI がすべて通ると GitHub がマージする。まとめレビューへの記録は、マージを確かめたとき（手順3の2）に行う。
      ```bash
      gh pr merge <PR番号> --auto --merge
      ```
      必須チェックがないと、自動マージは CI を待たずにマージしてしまう。使えないときは、予約しない。
   4. **使えないとき**（無料プランの private リポジトリなど、必須チェックを設定できない）は、CI のチェックがすべて成功し、PR が Draft でないことを確かめてから（`gh pr checks <PR番号>`。`link` が skipping なら、本文の編集か Re-run で実際の結果を出す）、まとめレビューに記録して（手順4の2）マージする。CI がまだなら、手順3の2で通ったのを見てからマージする。
      ```bash
      gh pr merge <PR番号> --merge --delete-branch
      git fetch origin develop
      ```
   5. ブランチ保護（Approve が必須など）でマージできない場合は、保護を迂回せず（`--admin` は使わない）止まり、ブランチ保護の設定（Approve を必須にしない）を案内する。
8. ボードを使っていれば写す：`python3 scripts/sync_project.py sync --if-configured`（Issue を1件終えるごとに1回。失敗しても止めない）。
9. `--max` に達したら手順5へ。そうでなければ1へ戻る。

### 4. まとめレビューの記録
`testfirst-workflow` スキルの `references/review.md` の「まとめレビュー」に従う。
1. Milestone にまとめレビューの Issue（`まとめレビュー: <Milestone 名>`、ラベル `review-batch`、同じ Milestone、担当はユーザー）がなければ作る。
2. マージした PR ごとに、Issue の本文の末尾へ1項目を追記する（既存の行とチェックは変えない）。DD の PR には、DD のレビューの観点を子項目として付ける。PR の「仮定」も書き写す。
3. チームの承認（`approval: team`）でマージした PR は、確認項目（チェックボックス）にしない。「## チームが承認した PR（参考）」に1行ずつ足す（`references/review.md` の「チームのレビュー」）。

### チームで進める（`--assign <チーム>`、または Milestone の説明の「チーム」）
スクリプト：`T="$(git rev-parse --show-toplevel)/.agents/skills/testfirst-workflow/scripts/team.py"`。役割と連携の定義は `.testfirst-waterfall/teams/<チーム>.json`、レビューの観点は `references/review.md` の「チームのレビュー」。

#### A. チームを決める（手順1・2のあと、手順3の代わりに）
1. `--assign <チーム>` があれば、`python3 "$T" validate <チーム>` を通してから `python3 "$T" assign <チーム> --milestone "<Milestone>"` で Milestone の説明に記録する（ほかのチームが書かれていれば、上書きしてよいかユーザーに確かめる）。なければ `python3 "$T" resolve --milestone "<Milestone>"` で記録済みのチームを読む。
2. 定義に問題があれば止まる（`teambuilding` を案内する）。出力の「受け持つ役割がありません」の工程は、リーダー（このセッション）が手順3と同じく自分で進める。
3. `python3 "$T" show <チーム>` の役割・メンバーと、`approval`・`max_parallel`・`review_rounds` を読む。
4. 実行方式を決める。
   - サブエージェント（Agent ツール）を起動できるなら **リーダー方式**（B）。
   - 起動できない（Codex など）なら、メンバーを順に演じて1件ずつ進める。ただし同じ文脈のレビューは「別の目」にならないので、`approval: team` でも人の承認は省かない（`review-deferred` でマージし、まとめレビューに確認項目として載せる）。並列にしたいときは、独立セッション方式（C）を案内する。

#### B. リーダー方式（このセッションがリーダー）
状態は GitHub に置く（予約は Issue のコメント、レビューと承認は PR のコメント）。サブエージェントの報告だけを信じず、毎回 GitHub から読み直す。
1. **読み直す**：`milestone_scan.py next "<Milestone>" --member <リーダー> --json` と `python3 "$T" queue <チーム> <リーダー> --json`。`checkpoints` に行があれば、手順3の2と同じく、リーダーが確認の Issue で見せて聞く。`human` のうち `hold` のある PR（見本の確認待ち）は、進行中の数に数えない。
2. **割り当てる**：進行中の数（`next` の「作業中」と、このチームの PR がある「PR の判断待ち」の合計。レビュー中の PR も枠を使う）が `max_parallel` に満たない間、「着手できる」を先頭から選ぶ（各行の `role` が受け持つ役割）。
   1. その役割で、いま何も予約していないメンバーを1人選ぶ（全員ふさがっていれば次の Issue へ）。`role` がリーダーなら、手順3と同じく自分で進める（並列の枠を1つ使う）。
   2. `python3 "$T" claim <番号> --team <チーム> --member <メンバー>` で予約する（exit 1 なら、ほかのセッションが取ったので次へ）。
   3. `python3 "$T" brief <チーム> <メンバー> --issue <番号> --milestone "<Milestone>"` の指示書を prompt にして、サブエージェントを起動する（バックグラウンド、`isolation: "worktree"`、定義に `model` があれば指定）。指示書のほかに書き足すのは、Issue の番号とタイトルだけにする（リーダーの推測を渡さない）。
3. **PR をレビューに回す**：`queue` の出力と、メンバーの報告で PR ができたら、作者の役割の `review_by` のレビュアーで、いま手の空いているメンバーを選び、`python3 "$T" brief <チーム> <レビュアー> --pr <PR番号>` でサブエージェントを起動する（作者とは別の、新しいエージェント。作者の報告や自分の見立ては渡さない）。
4. **修正の依頼**：`queue` の「直す PR」が出たら、作者のメンバーに続きを頼む（同じサブエージェントに SendMessage、終わっていれば同じ指示書で新しく起動し、「PR #N の修正の依頼に対応する」と足す）。往復が `review_rounds` を超えたもの（「往復の上限に達した PR」）は、マージせず、人の判断として `decision` の Issue を起票し（問い：どちらの見解を採るか。PR と両者の主張へのリンク）、その Issue を止めて報告に回す。
5. **承認してマージする**（`queue` の「承認してマージする PR」）：
   1. CI のチェックがすべて成功し、PR が Draft でないこと（`gh pr checks <PR番号>`）と、手順3の7の0（見て確かめる確認点）と1（分け直しの検査）を確かめる。確認点を待つ PR は、承認だけ済ませてマージしない。PR が develop と衝突していれば、作者に `git merge origin/develop` で直してもらい、レビューからやり直す（コミットが変わると承認は無効になる）。
   2. レビュアーのメモを読み、目標の範囲（Milestone の「スコープ」）から外れていないか、仮定が重い判断を含んでいないかを確かめる。問題があれば修正の依頼として作者に戻すか、`decision` を起票する。
   3. 問題がなければ、承認を記録する：`python3 "$T" verdict <PR番号> --team <チーム> --member <リーダー> --approve --body-file <メモ>`。
   4. `python3 "$T" approvals <PR番号>` が exit 0 なら、マージする。
      - `approval: team`：`gh pr edit <PR番号> --add-label team-approved --remove-label team-review`、まとめレビューの「チームが承認した PR（参考）」に1行足す。
      - `approval: human`：手順3の7と同じく `review-deferred` を付け、まとめレビューに確認項目として足す。
      ```bash
      gh pr merge <PR番号> --merge --delete-branch
      ```
   5. マージしたメンバーの予約は、Issue が閉じたので外さなくてよい。メンバーが途中で止まったときだけ、`python3 "$T" release <番号> --team <チーム> --member <メンバー> --by <リーダー> --force` で外し、報告に書く。
6. 1に戻る。サブエージェントの完了の知らせを待つ間に、ほかの手順（割り当て・レビューの依頼）を進める。`--max` は、この実行でマージした数で数える。
7. 止まる・完了するは手順5と同じ。加えて、作業中のサブエージェントが残っているうちは「完了」としない。止まるときは、作業中のメンバーと予約を報告に書く（再実行すると、予約のある Issue は作業中として続きから扱う）。

#### C. 独立セッション方式（`--as <メンバー>`）
メンバーごとに別のセッションを開き、それぞれ自分専用の作業ツリーで動かす（`git worktree add --detach ../<リポジトリ名>-<メンバー> origin/develop`。同じ作業ツリーで2つのセッションを動かさない）。手順1・2と「範囲の調整」・まとめレビュー・マージは、リーダーのセッションだけが行う。
- **作業のメンバー**：`python3 "$T" brief <チーム> <メンバー> --milestone "<Milestone>"` の指示書に従い、次を繰り返す。
  1. `python3 "$T" queue <チーム> <メンバー>` に「直す PR」があれば、先に直す。
  2. `milestone_scan.py next "<Milestone>" --member <メンバー>` の「作業中」（自分の予約）があれば続ける。なければ「着手できる」（自分の役割の Issue だけが出る）の先頭を `claim` する（exit 1 なら次の行）。
  3. `$testfirst-start <番号> --as <メンバー>` → 工程の作業 → `$testfirst-finish --as <メンバー>`（PR を作り、マージしない）。
- **レビュアー**：`queue` の「レビューする PR」を先頭から `claim <PR番号>` し、指示書（`brief ... --pr <PR番号>`）のとおり確かめて `verdict` を記録する。
- **リーダー**（`--as <リーダー>`）：手順1・2を行い、B の5（承認してマージ）と B の4（往復の上限）を繰り返す。サブエージェントは起動しない。受け持つ役割がない工程の Issue は自分で進める。
- どのメンバーも、自分の受け持ちがなくなったら、何を待っているか（ほかのメンバーの作業・レビュー・人の判断）を報告して止まる。Claude Code では `/loop` で定期的に再実行してよい。

### 5. 止まる・完了する
- **作業の Issue がすべて完了したら**：出力の「完了条件」を1項目ずつ確かめる（対応する Issue の完了に加えて、テストの実行や成果物の存在も見る）。「対応なし」や満たしていない項目は、不足分を Issue（開発・`ops`・`decision`）として起票し、開発の分は手順3へ戻る。そのうえで、`makedecision` の手順4で、まだ聞いていない判断（`decision` の Issue、まとめレビューの仮定、範囲の重複）を対応する Issue のコメントに書き（自律実行の中なので示さずに書いてよい）、まとめレビューの Issue をユーザーに渡す（何件の PR を、どの観点で見てほしいか、残っている人の作業と人の判断）。
- **まとめレビューが閉じていて、完了条件をすべて満たしていたら**（再実行したとき）：Milestone のクローズと、リリース（`$testfirst-release <Milestone> <版>`）を提案する。どちらも、承認されたら AI が行う。リリースしないまま次の目標へ進むと、main が古いまま変更が溜まる（TASK.md の「未リリース」に出る）。
- 止まる条件に当たったときも、止まる前に `makedecision` の手順4で、まだ聞いていない判断をコメントに書く（人が答えれば、次の実行で反映して進む）。
- 止まる前に、CI を待つ PR がなくなるまで手順3の2を繰り返す（自動マージを予約した PR は、マージされたかを確かめてまとめレビューに記録する。待っても終わらないものは、PR と状態を報告に書く）。
- **止まる条件**：残りが人の作業・人の判断・まとめレビューだけになった、範囲が決められない（手順1の4）、ブランチ保護でマージできない、CI を2回直しても通らない Issue しか残らない、ほかの人の担当や外部の待ちしか残らない、`--max` に達した。いずれも、何を待っているかを示して終わる。再実行すると続きから進む。

### 6. 報告する
先頭に3行で、どこまで進んだか、あなたにしてほしいこと（決めること・行うこと・確認すること。なければ「なし」）、次に何が起きるかを書く。詳細はそのあとに続ける。Issue や PR は、番号だけでなく内容の言葉で呼ぶ（`testfirst-workflow` スキルの `references/writing.md`）。
- ボードを使っていれば、報告の前に写す：`python3 scripts/sync_project.py sync --if-configured`。失敗したら、エラーを報告に含める。
- 進捗（完了 / 全体）、期限と残りの見積もり（間に合わない見込みなら警告）。
- この実行でマージした PR（Issue、タスクID、工程）と、止めた Issue とその理由。チームのときは、担当とレビュアーのメンバー、承認の方式（`team-approved` か `review-deferred` か）、作業中のメンバーと予約。
- 記録した仮定と、起票した人の判断（`decision`）・人の作業（`ops`）。まとめレビューの Issue の URL と、残っている確認の件数。
- 反映した判断（結論と反映先）、確かめが要る返信、コメントで聞いた判断。
- 完了条件ごとの状況（満たした見込み／未完了／対応なし）。
- **決めてほしいこと**：聞いた判断、マージやクローズの承認を、報告の最後にまとめる。問い・状況・選択肢と結果・推奨を、リンクを開かなくても分かるように書く（`testfirst-workflow` スキルの `references/asking.md` の「チャットの報告で答えを頼むとき」）。「#N を見て `決定: A` と書いてください」とだけ頼まない。
- 次の一手（再実行のコマンド `$testfirst-achieve <Milestone>`、またはまとめレビュー）。

## 守ること

- 見て確かめる確認点（`checkpoints`）は保留しない。人の OK が出る前に、確認の Issue を閉じたり、止まっている PR をマージしたりしない。
- 保留するのは人のレビューだけ。テスト、工程のゲート、CI、フックは飛ばさない。ブランチ保護を迂回しない。
- マージするのは、この Milestone の Issue の PR だけ。main へのマージ、release、タグ、Milestone のクローズは、自律実行の許可に含まれない。内容を見せて聞き、承認されたら AI が行う（`testfirst-workflow` スキルの `references/review.md` の「承認を受けて、閉じる・マージする」）。
- まとめレビューのチェックとクローズは、ユーザーの承認なしに行わない。承認されたら AI が行う。
- 1つのブランチと PR で扱う Issue は1件。例外は、規模「小」の木で、親とただ1つの子（要件と基本設計、または基本設計と詳細設計）をまとめるときだけ（チームで並列に進めるときも、メンバー1人が持つのは1件ずつ）。
- CI を待つ PR は3本まで。自動マージは、develop の必須チェックに `test` と `link`（設定 `ci_single_job` が `true` なら `test`）があるリポジトリでだけ使う。
- チームで進めるとき：マージ・Milestone の説明・まとめレビューを書き換えるのはリーダーだけ。レビュアーは作者と別のエージェントにする。承認はコミットごとで、承認のあとに push されたら承認し直す。予約していない Issue に手を付けない。
- まとめレビューで問題が見つかったら、`change-request` の Issue として起票し、同じ Milestone で直す（`testfirst-workflow` スキルの「作業中に新しいタスクが出たとき」）。
