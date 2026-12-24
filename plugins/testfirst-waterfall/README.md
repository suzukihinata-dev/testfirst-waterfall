# testfirst-waterfall

V字モデルの上流工程でテストを先に書き、実装は Canon TDD で進め、タスクは GitHub Issue だけで管理する開発手法を、Claude Code に守らせるプラグイン。

## 構成

| 種類 | 名前 | 役割 |
|---|---|---|
| Skill（自動） | `workflow` | 手法の手順書。フェーズごとの手順、二重ループ TDD、gh コマンド、pending テストの書き方 |
| Skill（コマンド） | `/testfirst-waterfall:setup` | リポジトリへの導入と更新（ルール、Issue テンプレート、TASK.md と依存関係の図の自動生成、ラベル、Milestone）。入れるファイルは GitHub のプラグインのリポジトリ（最新の `v*` タグ）を正本として取り込み、入れた版を記録する |
| Skill（コマンド） | `/testfirst-waterfall:achieve` | Milestone を指定するだけで、紐付け・分解のあと、着手できる Issue を start → finish → マージで自律的に進める。人のレビューは目標の作業のあとに「まとめレビュー」の Issue でまとめて行う |
| Skill（コマンド） | `/testfirst-waterfall:teambuilding` | エージェントのチームを定義する（役割：リーダー・作業・レビュアー、受け持つ工程、誰が誰をレビューするか、承認の方式、同時に進める数）。`.testfirst-waterfall/teams/<名前>.json` に置き、`--assign <チーム>` で割り当てる |
| Skill（コマンド） | `/testfirst-waterfall:makedecision` | 人の判断が要るもの（`decision` の Issue、まとめレビューの仮定、範囲の重複）を集め、対応する Issue のコメントに問いとしてまとめる。コメントに書かれた答え（`決定: A`）を、止まっていた Issue・Milestone・まとめレビュー・起票へ反映する |
| Skill（コマンド） | `/testfirst-waterfall:triage` | Issue と Milestone の紐付けを点検し、付け替える |
| Skill（コマンド） | `/testfirst-waterfall:new-milestone` | Milestone（目標）を、目的・対象の工程・スコープ・完了条件・期限の説明付きで作る。同じ名前・範囲の重複・工程で切った名前を点検してから、承認を得て作る |
| Skill（コマンド） | `/testfirst-waterfall:plan` | Milestone の目的から、V字の順序に沿って次の層の Issue を分解・起票 |
| Skill（コマンド） | `/testfirst-waterfall:new-task` | Issue の起票と Sub-Issue の接続 |
| Skill（コマンド） | `/testfirst-waterfall:start` | 着手（担当の割り当て、feature ブランチ、手順の開始） |
| Skill（コマンド） | `/testfirst-waterfall:finish` | ゲートの確認と PR の作成 |
| Skill（コマンド） | `/testfirst-waterfall:release` | gitflow の release を PR で進める |
| Hook（SessionStart） | `guard.py session` | 常駐ルールを毎セッションの文脈に入れる |
| Hook（PreToolUse） | `guard.py bash` / `guard.py file` | ルール違反の操作をブロックする |

## 早く見て、軽く直す（確認点）

画面などの結果が最後まで見られないと、ずれの上に実装が積み上がり、直しが重くなる。V字とテスト先行はそのままに、人が見る機会を3つ、前に置く（設定 `checkpoints`）。

| 確認点 | 見るもの | OK が出るまで止まるもの |
|---|---|---|
| 見本 | 仮データで動く画面のモック（API や処理は入出力の例） | その要件の基本設計から下 |
| 骨組み | 画面からデータまでを実際につないだ、最小の1機能 | 目標のほかの要件の、基本設計から下 |
| 実物 | 要件ごとの完成した機能 | その要件に依存する要件の、基本設計から下 |

AI が確認の Issue にスクリーンショットと動かし方を書くので、コメントに `決定: OK` か `決定: 直す。<直したい点>` と書き、`/testfirst-waterfall:achieve <Milestone>` を再実行する。待つあいだ、AI は止まっていない作業を進める。手順は `skills/workflow/references/checkpoints.md`。

## ボード（GitHub Projects）

Issue の進み具合を、GitHub Projects のボードで見られる。`setup` で選ぶか、導入済みのリポジトリで次を実行する。

```bash
gh auth refresh -h github.com -s project                         # 1回だけ。Projects の権限を足す
python3 scripts/sync_project.py init --title "<ボードの名前>"    # 既存のボードなら --number <番号>
python3 scripts/sync_project.py sync
```

「人の対応待ち」の列に、人が決める・行う・確認するものが集まる。正は Issue で、ボードでの変更は次の同期で戻る。

## Codex 対応

`/testfirst-waterfall:setup` で「Codex でも使う」を選ぶと、リポジトリに次が入り、Codex でも同じルールで作業できる。

| ファイル | 役割 |
|---|---|
| `AGENTS.md` の節 | 常駐ルール |
| `.agents/skills/testfirst-*` | 手順書（`$testfirst-plan`、`$testfirst-start`、`$testfirst-finish` など） |
| `.codex/hooks.json`、`.codex/hooks/testfirst_guard.py` | 違反のブロック（Claude Code と同じ判定。`apply_patch` によるファイル編集も検査） |

Codex でプロジェクトを信頼済みにし、`/hooks` でフックを信頼済みにすると有効になる。Codex 用のファイルは `tools/build_codex_assets.py` でプラグインのスキルとフックから生成する（`--check` で最新か確認できる）。

## マルチエージェント（チーム）

`/testfirst-waterfall:teambuilding` でチームを作り、`--assign <チーム>` で割り当てると、複数のエージェントが並列に進める。

| | 内容 |
|---|---|
| 役割 | `leader`（1人。割り当て・承認・マージ）、`worker`（受け持つ工程の Issue を start → finish で PR に）、`reviewer`（作者と別の目で確かめ、承認か修正の依頼を記録） |
| 割り当て | Milestone：`achieve` / `plan` の `--assign`（説明の「## チーム」）。Issue：`new-task` / `start` の `--assign`（ラベル `team:<名前>`、Milestone より優先） |
| 動かし方 | リーダー方式：`achieve <Milestone> --assign <チーム>` のセッションが、メンバーを worktree で分離したサブエージェントとして起動する。独立セッション方式：メンバーごとに別のセッションで `achieve <Milestone> --as <メンバー>`（Claude Code と Codex を混ぜてよい） |
| 衝突を防ぐ仕組み | Issue と PR の予約（コメントの印。先に書いた方が勝つ）、メンバーごとの作業ツリー、マージ・Milestone・まとめレビューはリーダーだけが書く |
| 承認 | `approval: "team"`：PR の今のコミットにレビュアー → リーダーの承認がそろったら、ユーザーの承認を待たずにマージ（`team-approved`）。`"human"`：AI のレビューのあともまとめレビューで人が確かめる（`review-deferred`）。テスト・ゲート・CI・フック・ブランチ保護はどちらでも飛ばさない |

判定と記録は `skills/workflow/scripts/team.py`（`validate` / `show` / `brief` / `assign` / `claim` / `release` / `verdict` / `approvals` / `queue`）。同じ GitHub アカウントでは自分の PR を Approve できないので、チームの承認は PR のコメントの印で記録する。

## フックがブロックする操作

`.testfirst-waterfall.json` があるリポジトリでだけ動く。ないリポジトリでは何もしない。

- `docs/TASK.md` / `docs/ARCHIVE.md` / `docs/DEPENDENCIES.md` の編集（Edit / Write、およびシェルからの書き込み）
- 実装の仮 Issue の起票（`gh issue create` / `gh issue edit` で `phase:imp` と `blocked-by-upstream` を同時に付ける）
- 保護ブランチ（既定: main, develop）上での commit / merge / rebase / cherry-pick / revert / am
- 保護ブランチへの push・削除、`--all` / `--mirror`
- force push（`--force-with-lease` は `feature/*` だけ許可）
- `--no-verify`
- `<type>(<タスクID>): <内容>` の形でないコミットメッセージ（`-m` やヒアドキュメントで渡された場合）

## 必要なもの

- Python 3.9 以上（`python3` がパスにあること）
- git、GitHub CLI（`gh`、ログイン済み）

## 使い方

1. プラグインをインストールする。
2. 対象リポジトリで `/testfirst-waterfall:setup` を実行し、作られた PR をマージする（ファイルは GitHub のリポジトリの最新の `v*` タグから取り込む。`--ref main` などで版を選べる）。
3. `/testfirst-waterfall:new-milestone "ログイン機能のリリース"` で目標を作り、`/testfirst-waterfall:plan` で Issue を洗い出す（1件ずつなら `/testfirst-waterfall:new-task req "ログイン機能" --milestone "ログイン機能のリリース"`）。
4. `/testfirst-waterfall:start <番号>` → 作業 → `/testfirst-waterfall:finish` を繰り返す。
5. Milestone が揃ったら `/testfirst-waterfall:release R1 v1.0.0`。

## 設定（`.testfirst-waterfall.json`）

| キー | 既定値 | 意味 |
|---|---|---|
| `agents` | `["claude-code"]` | 使うエージェント。Codex も使うなら `["claude-code", "codex"]` |
| `review` | `approve` | レビューの方式。`approve`（他のメンバーの Approve）/ `self`（ひとり開発向けのセルフレビュー） |
| `test_command` | `python3 -m pytest -q` | テストの実行コマンド（手元・AI・CI 共通） |
| `protected_branches` | `["main", "develop"]` | 直接の commit・push を禁止するブランチ |
| `feature_prefix` | `"feature/"` | `--force-with-lease` を許可するブランチの接頭辞 |
| `generated_files` | `["docs/TASK.md", "docs/ARCHIVE.md", "docs/DEPENDENCIES.md"]` | 編集を禁止する自動生成ファイル |
| `commit_types` | `test, feat, refactor, fix, docs, chore, revert` | コミットの type |
| `task_id_style` | `number`（新規導入時） | タスクIDの方式。`number` = `T-0012`（Milestone に依存しない）、`milestone` = 旧方式 `R1-0012` / `BL-0012`（キーがないときの既定） |
| `task_id_pattern` | `(?:T|R\d+|BL)-\d{4}` | タスクIDの正規表現（コミットメッセージの検査に使う） |
| `effort_days` | `{"小": 0.5, "中": 1, "大": 2}` | `plan` の期限チェックと TASK.md の完了見込みで使う、規模ごとの人日の目安 |
| `achieve_order` | `"tree"` | `achieve` の進め方。`"tree"`＝要件の木ごとに実装まで縦に通す、`"phase"`＝工程ごとに横に進む |
| `confirm_req_assumptions` | `false` | `true` なら、要件の仮定を `decision` の Issue で確認するまで、その木の基本設計に進まない |
| `checkpoints` | `{"sample": true, "skeleton": true, "demo": true}`（新規導入時） | 人が見て OK を出すまで先を止める確認点。見本（設計の前）、骨組み（目標の最初の1機能）、実物（要件ごと）。キーがなければ、どれも使わない |
| `stale_days` | `3` | TASK.md の「止まっている作業」に出すまでの、動きのない日数 |
| `forecast_days` | `14` | 完了見込みの速度を出すのに使う、直近の日数 |
| `runs_on` | `{"default": "ubuntu-latest"}` | ワークフローごとの `runs-on`（ファイル名 → ラベル。`default` は全体の既定）。`setup` の更新でも残る。書き換えは `upstream.py ci` |
| `ci_runners` | `null` | PR の CI を同時に動かせる runner の台数（`null` は数えない）。期限の見積もりと、チームの `max_parallel` の警告に使う |
| `ci_minutes` | `null` | PR の CI 1回の分数。`null` なら直近の PR の CI のジョブの時間と待ちを測って使う（1時間キャッシュ）。残りの PR の CI にかかる時間の見込みに使う |
| `ci_single_job` | `false` | `true` なら、PR の作成と push での紐付けの検査を Test のジョブの最初の step で行い、Link check は本文と base の編集だけを扱う（runner が1台なら推奨。必須チェックは `test` だけにする） |
| `pr_test_budget_seconds` | `null` | PR で流すテスト（印 `slow` を除く）の時間の予算（秒）。超えると CI が警告する |
| `project` | `null` | Issue の状態を写す GitHub Projects のボード（`{"owner": "…", "number": 1}`）。`scripts/sync_project.py init` が書く。`null` なら使わない |
| `upstream` | （`setup` が書く） | 入れたファイルの正本の版（`repo`・`ref`・`commit`・`version`）。次の `setup` の更新で、手を加えていないファイルと書き換えたファイルを見分ける基準になる。手で消さない |

## 変更履歴

- 0.16.0：聞かれたことがその場で分かり、承認したあとの操作を AI に任せられるようにする。答えを頼む報告には、問い・状況・選択肢と結果・推奨を書き、「#N を見て `決定: A` とコメントして」とだけ頼まない（`references/asking.md`）。チャットで答えると、AI が Issue に書き写して反映する（`decisions.py answer`）。ユーザーが内容を見て承認したら、PR のマージ、まとめレビューのチェック、Issue と Milestone のクローズを AI が行う（`references/review.md` の「承認を受けて、閉じる・マージする」）。承認なしには行わず、CI・ゲート・確認点・ブランチ保護は承認があっても飛ばさない
- 0.15.0：アジャイルの「小さく作り、早く見て、直す」を取り入れ、人が見て確かめる確認点を3つ加える（設定 `checkpoints`。新規の導入ではオン、導入済みのリポジトリは `setup` の更新で選ぶ）。見本（要件定義で作る、仮データの画面のモックや入出力の例。OK が出るまで要件の PR をマージせず、設計に進まない）、骨組み（`plan` が選ぶ、端から端までつなぐ最初の1要件。OK が出るまで、ほかの要件は要件定義と見本まで）、実物（要件ごとの実装のあと。依存する要件を止める）。確認は印の付いた `decision` の Issue で行い、`決定: OK` / `決定: 直す。…` で答える（`decisions.py ask --kind checkpoint`）。`achieve` は待つあいだ、止まっていない作業を進める。画面が変わる PR に、起動手順とスクリーンショットの欄を追加。判定は `skills/workflow/scripts/checkpoints.py`（`gate`）と `milestone_scan.py next` の「人に見てもらう確認点」
- 0.14.0：GitHub Projects に対応し、Issue・PR の文章と人への質問を読みやすくする。設定 `project` があれば、Issue の状態（人の対応待ち・着手できる・作業中・確認中・待ち・完了）、工程、規模、何を待っているかを、ボードへ一方向に写す（`scripts/sync_project.py init` / `sync`。gh のトークンに `project` の権限が要る。Actions で写すなら secret `PROJECT_TOKEN`）。書き方（`references/writing.md`）と聞き方（`references/asking.md`）の決まりを足し、すべてのスキルから使う。Issue のテンプレートは先頭を「概要」にし、規模・依存の行を末尾に移した。PR のテンプレートを追加（概要・見てほしいところ・変わること・確かめたこと）。まとめレビューは、項目ごとに見るところを書く。`decisions.py ask` は、選択肢が2つ以上・推奨が1つ・状況の説明がある形でなければ書き込まない。答えは `決定: すべて推奨どおり` の1行でも書ける
- 0.13.0：self-hosted の runner で雛形のまま動くようにし、runner 1台での待ちをさらに減らす。ワークフローは checkout のあとで作業場所を戻し（`git sparse-checkout disable; git reset --hard HEAD`）、`actions/setup-python` は GitHub のホストの runner でだけ使い、self-hosted では uv（なければ runner の python3）で、依存の venv を `runner.tool_cache` の下に依存のファイルのハッシュごとに置いて使い回す。Link check の sparse checkout をやめた（self-hosted の作業場所を壊していた）。設定 `ci_single_job` で PR の CI を1つのジョブにできる（紐付けの検査を `test` の最初の step にし、Link check は本文と base の編集だけ。`upstream.py ci` が書く）。PR では重いテスト（印 `slow`）を除いて流し（`Run PR tests`）、設定 `pr_test_budget_seconds` を超えたら警告する。重いテストは毎日の定期実行と release で流す（`phases.md` の「重いテスト」）。TASK.md の同期は develop への push で動かさず1時間ごとの定期実行を主にし、Python の準備をやめ、読み取りを並べて行い、マージ済みの PR の数を検索の1回で数える（閉じた PR の全ページを読まない）。紐付けの検査は、マージ済み・閉じた PR では行わない（順番待ちのあいだのマージで誤って失敗していた）。`ci_minutes` が `null` なら、`milestone_scan.py next` が直近の PR の CI のジョブの時間と待ちを測って見込みに使う。保守の試しは `spike/<タスクID>-<名前>` のブランチで、`gh workflow run test.yml --ref …` で runner の上で測る（フックが `spike/` のブランチで `spike(<タスクID>): …` のコミットを認める）。フックは、同じコマンドの中で `git switch -c` などで切り替えたブランチで、コミットと push を判定する
- 0.12.0：runner が少ない環境で CI の待ちが何倍にもなる既定の動きを直す。TASK.md の同期（`sync-tasks.yml`）は、Issue の作成・クローズ・開き直し、Milestone の変更、develop への push、毎日1回だけで動き（ラベル・担当・本文の編集では動かさない）、起票ごとの `sleep 30` をやめ、続けて起きたきっかけは実行中のものも止めて最後の1回にまとめる。Test ワークフローは1つのジョブ `test` にまとめ（生成スクリプトのテストは `scripts/` が変わったときだけ、pending の検査は main に入る直前だけ、どちらも step）、develop への push では流さず毎日1回の定期実行にし、上流の PR で変えたのが `docs/` とテストのファイルだけなら変わったテストだけを流す（`Run changed tests`）。`link` は PR のタイトルだけの編集では動かさず、スクリプトと設定だけを取り出して Python の準備をしない。ワークフローの `runs-on` を設定 `runs_on` で選べるようにし（`upstream.py runs-on`）、`setup` の更新で runner の変更が戻らないようにした。`achieve` は PR を作ったら CI を待たずに、依存のないほかの Issue へ進み（CI を待つ PR は3本まで）、develop の必須チェックがあれば自動マージ（`gh pr merge --auto`）に任せる。規模「小」の木では、要件と基本設計、または基本設計と詳細設計を1つの PR にまとめてよい（`check_pr_link.py` が、子がただ1つで規模「小」であることと子の分け直しを確かめる）。CI・ツール・設定の保守は V 字にせず、`maintenance` の Issue で、計測と試しの数字から受入基準を書いて1つの PR で直す（`new-task maint`、`new-milestone`・`plan` が案内する）。Issue のラベル・Milestone・担当・本文は起票の1回で付ける。設定 `ci_runners`・`ci_minutes` から、残りの PR の CI の時間の見込み（`milestone_scan.py next`）と、`max_parallel` が runner の台数より多いときの警告（`team.py validate`）を出す。**更新するリポジトリでは、ブランチ保護の必須チェックを `test`・`link` にする**（`tooling`・`no-pending` はジョブでなくなった）
- 0.11.1：範囲の重複の誤検出を直す（#6）。機能ごとに切った目標（対象の工程がどれも「要件定義〜総合テスト」など）が複数あると、ほかの目標に付いた Issue がすべて「範囲の重複」になっていた。ほかの Open な目標に付いた Issue は、2つの目標のスコープの「含む」が両方書かれていて同じ項目がないとき、またはどちらかの「含まない」がもう一方を「<目標名>」で名指ししているときは、重複にしない（`milestone_scan.py scope` と `scan` の「対象の工程が重なる」、`decisions.py collect`）。`decisions.py collect` の範囲の重複の表示を、「<今の目標>」か「<調べた目標>」か、に直す（同じ目標が2回並んでいた）
- 0.11.0：`makedecision` を追加。人の判断が要るもの（Open な `decision` の Issue、まとめレビューの確認されていない仮定、範囲の重複、作業中に出た重い問い）を集め、対応する Issue に1件のコメントで、問い・背景・選択肢と影響・推奨・止まるものを書く。人はそのコメントのあとに `決定: A`（複数なら `決定 1: A`）と答える（`decision` の Issue は本文の「結論」でもよい）。答えは、`decision` の Issue の結論と完了、止まっていた Issue へのコメントと本文の「前提となる判断」、Milestone の説明、付け替え、直す Issue の起票へ反映し、反映した内容を問いの Issue に記録する（二度反映しない）。解釈に迷う返信はユーザーに確かめてから反映する。`achieve` は実行のたびに答えを反映し、止まる前に判断を聞く。`start` は「前提となる判断」と判断の記録を読む。判定は `skills/workflow/scripts/decisions.py`（`collect` / `ask` / `applied`）。Codex では `$testfirst-makedecision`
- 0.10.0：マルチエージェントに対応。`teambuilding` を追加し、エージェントのチームの役割（`leader` / `worker` / `reviewer`）、受け持つ工程、レビューの連携（`review_by`）、承認の方式（`approval`）、同時に進める数（`max_parallel`）、往復の上限（`review_rounds`）を `.testfirst-waterfall/teams/<名前>.json` に定義する（雛形 `standard` / `small` / `design` / `impl`）。`achieve` / `plan` の `--assign <チーム>` で Milestone に（説明の「## チーム」）、`new-task` / `start` の `--assign` で Issue に（ラベル `team:<名前>`）割り当てる。`achieve` は、リーダー方式（サブエージェントを worktree で並列に起動）と独立セッション方式（`--as <メンバー>`）で進め、Issue と PR はコメントの印で予約する。`approval: "team"` なら、PR の今のコミットにレビュアーとリーダーの承認がそろうと、ユーザーの承認を待たずに `team-approved` でマージする（まとめレビューの確認項目にしない）。往復の上限を超えた PR は `decision` に回す。`start` は `team-approved` の DD を、レビューのゲートを満たしたものとして扱う。`milestone_scan.py next` に `--team` / `--member`（予約・他チームのラベル・受け持つ役割）。ラベル `team-review` / `team-approved`。Milestone のテンプレートに「## チーム」。判定は `skills/workflow/scripts/team.py`。Codex では `$testfirst-teambuilding`
- 0.9.1：ラベル `maintenance` の Issue（setup の導入・更新など）を、分け直しの検査（紐付けの CI `link` の 7 と `milestone_scan.py split-check`）から外す。setup の Issue は `phase:bd` と `maintenance` なので、0.9.0 では導入・更新の PR が「子の DD Issue がありません」で必ず失敗していた
- 0.9.0：`new-milestone` を追加。目的・対象の工程・スコープ・完了条件・期限を聞き取り、同じ名前の目標、範囲の重複、工程で切った名前、確かめられない完了条件を点検してから、承認を得てテンプレートの説明付きで Milestone を作る（同じ名前の空の目標があれば説明を埋める）。作ったあと `milestone_scan.py scope` で対象の工程が読めることを確かめ、`plan` / `achieve` へつなぐ。Codex では `$testfirst-new-milestone`。`setup` が、リポジトリに入れるファイルを、インストール済みのプラグインのフォルダではなく GitHub のリポジトリ（`plugin.json` の `repository`、既定は最新の `v*` タグ、`--ref` で指定可）から取り込むように。入れた版を `.testfirst-waterfall.json` の `upstream` に記録し、更新モードでは、その版と比べて「手を加えていない古いファイル」（置き換える）と「リポジトリで書き換えたファイル」（差分を見せて決める）と「正本からなくなったファイル」を見分ける。`test.yml` は言語の準備とテストのコマンドを、`CLAUDE.md`・`AGENTS.md` は節の外を残す。プラグインが正本より古いとき、プラグインをローカルのフォルダから入れているときに知らせる。判定は `skills/setup/scripts/upstream.py`（`fetch` / `status` / `apply`）
- 0.8.1：TASK.md の行に、閉じていない依存先（blocked by と本文の「依存:」）を `（待ち: #番号）` で出す。フェーズのラベルがなく `task` のラベルがある Issue を `[TASK]` と表示する。
- 0.8.0：目標の完了条件を Issue に対応させる表（説明の各項目の「→ #番号」）を `plan` が作り、`achieve` が完了を判定する。人の作業 `ops`・人の判断 `decision` のラベルとテンプレートを追加し、AI は着手しない（`decision` は止まる Issue の blocked by）。`achieve` は要件の木ごとに縦に進める（`achieve_order`）、重い判断は `decision` の Issue に、要件の仮定の確認を選べる（`confirm_req_assumptions`）、マージ前に CI と分け直しを確かめ、完了後にクローズとリリースを提案する。紐付けの CI が要件・基本設計・詳細設計の PR で分け直しを検査する。TASK.md に「未リリース」と、期限順に積み上げた完了見込み、`[OPS]`・`[DECISION]` の表示。`setup` が手元と CI の言語の版、マージ後のブランチの自動削除を確かめる。規模の記載を必須に
- 0.7.0：`plan` の骨組み（親1件につき1件の仮 Issue）を、実際の設計の単位に「分け直す」手順を追加。REQ / BD / DD の finish で `milestone_scan.py split-check` を実行し、仮のままの子があればゲートを満たさない。`start` は仮 Issue を確定するときに分け直す。`plan` は実装の Issue を作らない（フックが `phase:imp` ＋ `blocked-by-upstream` の起票を止める）。`triage` が規則に反する実装の仮 Issue を見つけて閉じる案を出す。TASK.md と図に「分け直し待ち」と「実装の仮 Issue」の印。完了見込みの速度で、極端に多く閉じた日を中央値の2倍までに抑える
- 0.6.1：`plan` が、工程がほかの目標の範囲とも重なる既存の Issue を「範囲の重複（要判断）」として示し、移すか残すかを決めてから起票するように（紐付け漏れと重複起票を防ぐ）。重複の判定はリポジトリの全 Issue を相手に行う。判定は `milestone_scan.py scope <Milestone>`。`triage` が対象の工程の重なる目標を指摘する
- 0.6.0：`achieve` を自律実行に（Milestone の指定＝その範囲のマージの許可。PR ごとの人のレビューを保留して AI がマージし、`review-deferred` を付けて「まとめレビュー」の Issue に記録。テスト・CI・工程のゲート・フック・ブランチ保護は保留しない）。TASK.md に完了見込み（直近の実績から）と「止まっている作業」。紐付けの CI チェック（`link-check.yml`：ブランチ名のタスクID・`Closes #N`・`phase:*`・Open な Milestone・対象の工程）。ラベル `maintenance` / `review-batch` / `review-deferred`、設定 `stale_days` / `forecast_days`
- 0.5.0：`achieve`（「Milestone #7 を完了させて」で、紐付け → 分解 → 1件ずつ start / finish。`--merge` で AI がマージ）と `triage`（Issue と Milestone の紐付けの点検と付け替え）を追加。判定は `skills/workflow/scripts/milestone_scan.py`。TASK.md と依存関係の図に、Issue のない目標・進捗・期限切れを表示し、Backlog に紐付けを促す。`new-task` の Milestone の決め方（工程が合う目標を優先）と `release` の古い説明を修正
- 0.4.0：Issue の依存関係を Mermaid の図（`docs/DEPENDENCIES.md`）として自動生成。Sub-Issue（実線）と「blocked by」・本文の `依存: #N`（点線）を、目標の Milestone ごとに描き、完了・作業中・待ち・着手可を色分けし、循環を警告する。`new-task` / `plan` が親以外の依存を「blocked by」で登録し、`start` が未完了の依存を確かめる
- 0.3.0：Milestone を「目標」として扱うように変更。タスクIDを `T-<番号>`（Milestone に依存しない）に。`plan` が下流の基本設計・詳細設計を「上流待ち」の仮の Issue として先に起票し、期限に間に合うかを見積もって警告する。TASK.md は目標ごと・期限の近い順に並ぶ。release ブランチはバージョン名（`release/v1.0.0`）
- 0.2.0：Codex 対応。setup で AGENTS.md の節、`.agents/skills/testfirst-*`、`.codex/hooks.json` とフックを入れられるようにした。フックが `apply_patch`（Codex のファイル編集）とパッチ形式の書き込みを検査
- 0.1.6：release の関門を強化。release / hotfix ブランチへの push でも全テストと pending の検査を実行し、release の手順はその成功を確かめてから承認を求める。戻す差分がなければ develop への PR を省略
- 0.1.5：`/testfirst-waterfall:plan`（Milestone からのタスク分解）を追加。Milestone の説明テンプレート、`planned` ラベル。変数経由のコミットメッセージを分かりやすい理由でブロック。最初から通るテストは `[pass]` でコミット
- 0.1.4：レビューの方式 `review`（approve / self）を追加。ひとり開発でも詳細設計のゲートを満たせるようにした
- 0.1.3：TASK.md の同期を完全自動化（生成スクリプト・ワークフローの更新時にも自動実行。手動実行の案内を削除）。pending の理由はリテラルで書くよう明記
- 0.1.2：テスト用 CI（`test.yml`）と `test_command` を追加。setup に更新モードを追加。タスクIDと Milestone のルールを明記。Red の確認を厳格化
- 0.1.1：setup がテストのキャッシュをコミットしないよう修正
- 0.1.0：初版

## 開発

```bash
python3 -m pytest -q tests                                   # フックのテスト
python3 -m pytest -q skills/setup/assets/scripts/tests       # TASK.md・依存関係の図の生成のテスト
# tests/ にはフック・milestone_scan.py・team.py（チーム）・decisions.py（人の判断）・upstream.py（setup の正本の取り込み）のテストも入っている
python3 tools/build_codex_assets.py                          # Codex 用の資材を生成（スキルやフックを直したら必ず実行）
```

## 制限

- `setup` は正本を `gh` で読む。正本のリポジトリを読める GitHub のアカウントで `gh auth login` しておくこと。
- フックはコマンド文字列を解析して判定する。エディタで書いたコミットメッセージや、変数経由の push 先などは検査できない。最終的な関門は GitHub のブランチ保護と CI に置くこと。
