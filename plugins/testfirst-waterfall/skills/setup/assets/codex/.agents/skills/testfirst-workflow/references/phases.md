# フェーズごとの手順

各フェーズの成果物は `feature/<ID>-<名前>` ブランチで作り、PR で develop に取り込む。
PR 本文には `Closes #<Issue番号>` を書く。マージ方法は `--merge`（squash しない）。
1つのブランチと PR で扱う Issue は1件。例外は下の「まとめた PR」だけ。

## まとめた PR（規模「小」の木）

工程ごとに PR を分けると、小さな木でも PR と CI の待ちが工程の数だけ直列につながる。次をすべて満たすときは、2つの工程を1つの PR にまとめてよい。
- 組み合わせが、要件と基本設計、または基本設計と詳細設計（詳細設計と実装はまとめない。実装は詳細設計のレビューのゲートのあとに始める）。
- 親の分け直しの結果、子（次の工程）がただ1件。
- 親と子の本文が、どちらも `> 規模: 小`。
- 要件と基本設計をまとめるときは、見本の確認が要らない（設定 `checkpoints` の `sample` がオフか、「見本: 不要（理由）」がある）。見本の OK の前に設計を始めないため。

進め方：
1. 親の工程の作業を行い、分け直しで子をただ1件にそろえる（中身を書き、「上流完了後に確定」を消し、`blocked-by-upstream` を外す）。
2. 同じブランチで、子の工程の作業を続ける（子にも担当を付ける）。
3. `finish` で、両方の工程のゲート（それぞれの分け直しの検査を含む）を確かめ、本文で両方を閉じる（`Closes #<親>` と `Closes #<子>`）。ブランチとタイトルは親のタスクID。
4. CI の `link` は、子が親のただ1つの子で、どちらも規模「小」であることと、子の分け直しも確かめる。
- 基本設計と詳細設計をまとめた PR は、詳細設計のレビューのゲートの対象になる。
- レビューの単位は大きくなる。工程ごとに確かめたいときは、まとめない。

## 保守・基盤の作業（CI、ツール、設定）

CI の設定、開発用のツール、リポジトリの設定のような保守の作業は、機能の V 字（要件 → 基本設計 → 詳細設計 → 実装）で回さない。小さな保守が工程の数だけの PR になり、しかも要件の指標を確かめないまま先へ進んでしまうため。
1. Issue にラベル `maintenance` と工程ラベル `phase:bd` を付ける（`setup` の導入と同じ扱い。Milestone はなくてよい。期限や進み具合を見たいときは Milestone に入れてもよい）。`$testfirst-new-task maint <タイトル>`。
2. **まず計測と試し（spike）。** 今の数字（例：CI の待ち時間、実行時間、失敗の回数）を取り、効きそうな変更を試しのブランチで試して、効果を数字で確かめる。試しのブランチは PR にしない。
   - ブランチは `spike/<タスクID>-<名前>`（`develop` から）。コミットは `spike(<タスクID>): <試したこと>` でよい（フックが `spike/` のブランチでだけ認める）。
   - CI の時間は runner の上でしか測れない。試しのブランチを push し、Test を手で動かして測る（`workflow_dispatch` は全テスト）。
     ```bash
     git push -u origin spike/<タスクID>-<名前>
     gh workflow run test.yml --ref spike/<タスクID>-<名前>
     gh run list --workflow test.yml --branch spike/<タスクID>-<名前> --limit 1 --json databaseId,status
     gh run view <run-id> --json jobs --jq '.jobs[] | {name, startedAt, completedAt, steps: [.steps[] | {name, startedAt, completedAt}]}'
     ```
   - 比べるときは、同じ runner で、前と後を同じ回数ずつ（目安3回）動かし、中央値で比べる。
   - 終わったら試しのブランチを消す（`git push origin --delete spike/<タスクID>-<名前>`）。
3. その数字から、Issue の本文に「目標の指標」と「受入基準」（確かめられる数字）を書く。
4. 1つの PR で変更する。変更を確かめるテスト（スクリプトなら単体テスト）があれば書く。PR の本文に、試しの前と後の数字を書く。
- 保守の作業に機能の変更が混ざったら、その部分は機能の Issue（要件から）に分ける。

---

## REQ — 要件定義

**入力**：ユーザーの要望、既存の要件定義書
**手順**
1. `docs/requirements/<要件名>.md` に要件を書く。各要件に `REQ-<連番>` を振る。
   - 書く項目：目的、利用者、振る舞い（入力 → 出力）、制約、受入基準
   - あいまいな点はユーザーに質問する。推測で埋めない。
2. 要件ごとに受入テストを `tests/acceptance/` に書く（Given/When/Then）。
   - テスト名かコメントに `REQ-<連番>` を入れ、要件と対応させる。
   - すべて pending にする（`pending-tests.md`）。理由の欄にこの Issue のタスクIDを入れる。
   - 重いテストに印を付ける（下の「重いテスト」）。要件ごとに、PR で流す速い受入テストを1つ以上残す。
3. **見本を作る**（設定 `checkpoints` の `sample` が `true` のとき。`checkpoints.md` の「見本の作り方」）。画面なら仮データで動くモック、API や処理なら入出力の例を、`spike/<タスクID>-sample` のブランチで作り、スクリーンショットか例だけを要件定義書に残す。要らない要件では、Issue の本文に `> 見本: 不要（理由）` と書く。
4. 基本設計の Issue を、要件定義書から決まる単位（機能のまとまり・モジュール）ごとにそろえ、この Issue の Sub-Issue にする（**分け直し**）。`plan` が作った仮の基本設計（本文に「上流完了後に確定」）があれば、1つ目の単位に中身を書き直し、残りの単位は新しく起票する。仮のまま残さない。

**ゲートの確認**
- 分け直しの検査 `python3 "$(git rev-parse --show-toplevel)/.agents/skills/testfirst-workflow/scripts/milestone_scan.py" split-check <番号>` が通る（子の基本設計があり、仮のままのものがない）。
- 要件の `REQ-*` がすべて、どれかの受入テストから参照されている（grep で照合する）。
- 受入テストを実行すると、pending として扱われ、失敗にならない。
- 見本が要る要件では、PR を作ったあとに確認の Issue で見せ、OK が出るまでマージしない（`checkpoints.py gate <番号>` が通る）。

---

## BD — 基本設計

**入力**：親の REQ Issue、要件定義書
**手順**
1. `docs/design/basic/<モジュール>.md` に書く。
   - 書く項目：責務、公開インターフェース（関数・クラス・API のシグネチャ）、依存関係、エラーの扱い
2. インターフェースのスタブを実装する（シグネチャだけ、本体は未実装の例外を投げる）。
3. 結合テスト・システムテストを `tests/integration/` に書き、pending にする。重いもの（外部のサービス、大きなデータ、end-to-end）には印を付ける（下の「重いテスト」）。インターフェースごとに、PR で流す速い結合テストを1つ以上残す。
4. 新しい技術を使う場合は、試作用の Issue（`[BD] spike: <内容>`）を起票する（要件の指標そのものを数字で確かめたいときは、要件を書く前に試す。下の「保守・基盤の作業」の2と同じ）。試作は TDD で行い、使い捨てる。設計が固まったら試作ブランチは PR せずに閉じる。
5. 詳細設計の Issue を、基本設計書のモジュール・公開インターフェースの単位ごとにそろえ、Sub-Issue にする（**分け直し**）。仮の詳細設計（本文に「上流完了後に確定」）は1つ目の単位に書き直し、残りは新しく起票する。設計の中で別の設計課題（共有の基盤、横断的な規則など）が見つかったら、`change-request` の BD として起票し、それに依存する Issue の「依存」に書く。

**ゲートの確認**
- 分け直しの検査 `python3 "$(git rev-parse --show-toplevel)/.agents/skills/testfirst-workflow/scripts/milestone_scan.py" split-check <番号>` が通る（子の詳細設計があり、仮のままのものがない）。
- 設計書のインターフェースそれぞれに、結合テストが1つ以上ある。
- ビルドと型チェックが通る（スタブを含む）。

---

## DD — 詳細設計

**入力**：親の BD Issue、基本設計書、スタブ
**手順**
1. `docs/design/detail/<モジュール>.md` に、関数ごとのテストリストを書く。
   ```markdown
   ## auth.verify_password
   - [ ] 正しいパスワードで true
   - [ ] 誤ったパスワードで false
   - [ ] 空文字で ValidationError
   ```
   - 正常系 → 境界値 → 異常系の順に並べる。
   - 1項目 = 1つの単体テストで確かめられる振る舞い。
2. テストリストを、半日〜1日で終わるまとまり（目安：10項目以内）に分ける。
3. まとまりごとに IMP の Issue を起票し、本文のテストリスト欄に項目を貼り、Sub-Issue にする。実装の順序（あるまとまりが別のまとまりの関数を使う、など）があれば、後のまとまりに先のまとまりを「blocked by」で登録し、本文に `> 依存: #N` と書く（`references/github-ops.md` の「依存」）。実装の Issue は、ここ（詳細設計）でだけ起票する。`plan` は実装の Issue を作らない。

**ゲートの確認**
- 分け直しの検査 `python3 "$(git rev-parse --show-toplevel)/.agents/skills/testfirst-workflow/scripts/milestone_scan.py" split-check <番号>` が通る（子の実装があり、どれもテストリストが1〜10項目で、仮のままのものがない）。
- 設計書の PR がレビュー済み。満たし方は `.testfirst-waterfall.json` の `review` で決まる（`references/review.md`）。
  - `approve`：他のメンバーの Approve（`reviewDecision` が `APPROVED`）
  - `self`：PR のセルフレビューのコメントで、人がすべての項目にチェックを付けている

---

## 重いテスト（PR の CI の時間の予算）

上流で受入テストと結合テストを先に書くので、end-to-end に近い重いテストが機能ごとに増え、PR の CI が少しずつ遅くなる。PR の CI には時間の予算（設定 `pr_test_budget_seconds`）を置き、重いテストは PR から外す。
- **印**：重いテスト（1件で数秒以上、外部のサービス・ネットワーク・大きなデータ・ブラウザを使う、end-to-end に近い）には印 `slow` を付ける。pytest なら `@pytest.mark.slow`（印は `pyproject.toml` か `pytest.ini` の `markers` に登録する）。ほかの言語は `setup` の `references/ci-setup.md` の表に従う。
- **残すもの**：要件ごとに受入テストを、インターフェースごとに結合テストを、それぞれ1つ以上は印なし（PR で流す）にする。印を付けるのは、同じ振る舞いを重い条件で確かめる残り。
- **流れる場所**：印の付いたテストは、PR の CI（`Run PR tests`）では流れず、毎日の定期実行と release / hotfix / main への push（`Run tests`）で流れる。手元のゲート（`finish` の `test_command`）では流す。
- **予算を超えたら**：CI の警告（「PR のテストが … 秒かかり、予算 … 秒を超えました」）が出たら、時間のかかるテスト（pytest なら `--durations=10`）を見て印を付ける Issue（`maintenance`）を起票する。予算を上げるかはユーザーが決める。
- 受け入れるリスク：印の付いたテストの失敗は、マージのあと（翌日の定期実行か release）に見つかる。見つかったら `fix` の Issue にする。

---

## IMP — 実装

`tdd-loop.md` に従う。

**ゲートの確認（`$testfirst-finish` で行う）**
- 全テストが Green（ローカルと CI）。
- この Issue のタスクIDが付いた pending の印が、テストコードに残っていない。
  ```bash
  grep -rn "<タスクID>" tests/
  ```
- Issue 本文のテストリストがすべてチェック済み。
- 画面が変わるなら、実際に起動して見て、PR の「画面」に起動手順とスクリーンショットを書いた（`checkpoints.md` の「画面が変わる PR」）。

要件の木の実装がすべて終わったら、骨組みまたは実物の確認で人に見せる（`checkpoints.md`）。

---

## ST — システム・受入テスト（release）

`$testfirst-release` に従う。

1. Milestone の IMP Issue がすべてクローズされていることを確認する。
2. `git switch -c release/<バージョン> develop` → `git push -u origin release/<バージョン>`
3. 全テストを実行する。pending の印が1つでも残っていたら止める（`pending-tests.md` の検査コマンド）。さらに、release ブランチの最新コミットで CI の `test`（生成スクリプトのテストと pending の検査を含む）が成功していることを確かめる（`$testfirst-release` の手順4）。
4. 不具合は `[ST]` Issue として起票し、`feature/<ID>-<名前>` を release ブランチから切って TDD で修正する（再現テスト → 修正）。PR の base は `release/<バージョン>`。
5. 承認されたら PR で main に取り込み、タグを付ける。release ブランチに develop にない変更があるときだけ、develop にも PR で戻す。
6. Milestone をクローズする。ARCHIVE.md への移動は自動で行われる。
