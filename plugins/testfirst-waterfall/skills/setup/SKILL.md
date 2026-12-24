---
name: setup
description: >
  This skill should be used when the user runs /testfirst-waterfall:setup or asks to
  "導入して", "セットアップして", "このリポジトリに testfirst-waterfall を入れて",
  "testfirst-waterfall を更新して", or "install the test-first waterfall rules into this repo".
  It installs (or upgrades) the rules file, Issue templates, the TASK.md generator, the test CI,
  labels, and the first Milestone in the current repository, taking the files from the plugin's
  GitHub repository (the latest v* tag) as the source of truth and recording the version it applied.
argument-hint: "[最初の Milestone（目標）の名前] [--ref <タグ・ブランチ・コミット>]"
disable-model-invocation: true
metadata:
  version: "0.16.0"
---

# リポジトリへの導入・更新

引数: `$ARGUMENTS`（`--ref <版>` は取り込む版。残りは最初の Milestone（目標）の名前）

## 正本

- **リポジトリに入れるファイルの正本は、GitHub のプラグインのリポジトリ**（`plugin.json` の `repository`。既定 `suzukihinata-dev/testfirst-waterfall`）の `plugins/testfirst-waterfall/skills/setup/assets/`。インストール済みのプラグインのフォルダ（`${CLAUDE_PLUGIN_ROOT}/skills/setup/assets/`）からはコピーしない（ダウンロードした時点の古い版のことがあるため）。
- 取り込む版は、既定で**最新の `v*` タグ**（リリース済みの版）。`--ref` でタグ・ブランチ・コミットを指定できる（例：まだタグを打っていない `main` を試す）。
- 取り込みと比較は `scripts/upstream.py` が行う。GitHub は `gh` で読む（private のリポジトリでも、`gh auth login` 済みなら読める）。
  ```bash
  python3 "${CLAUDE_PLUGIN_ROOT}/skills/setup/scripts/upstream.py" fetch  [--ref <版>]            # 版を決めて取り込み、プラグイン側の注意を出す（書き換えない）
  python3 "${CLAUDE_PLUGIN_ROOT}/skills/setup/scripts/upstream.py" status [--ref <版>] [--codex]  # ファイルごとの状態（書き換えない）
  python3 "${CLAUDE_PLUGIN_ROOT}/skills/setup/scripts/upstream.py" apply  --ref <版> [--codex] [--skip <パス>]...   # 安全なものだけ書き、版を記録する
  python3 "${CLAUDE_PLUGIN_ROOT}/skills/setup/scripts/upstream.py" ci                              # 設定の runs_on・ci_single_job をワークフローに書く
  ```
- 入れた版は `.testfirst-waterfall.json` の `upstream`（`repo`・`ref`・`commit`・`version`）に記録する。次の更新では、この版（基準）と比べて、ファイルを次のように分ける。
  | 状態 | 意味 | `apply` |
  |---|---|---|
  | 追加 | リポジトリにない | 書く |
  | 更新（手を加えていない古い版） | 基準の版のまま | 置き換える（`test.yml` は言語の準備とテストのコマンドを残す。ワークフローの `runs-on` は設定の `runs_on`、`link-check.yml` の `types` は設定の `ci_single_job`、どちらも設定になければ今の値を残す（比べるときも無視する）。`CLAUDE.md`・`AGENTS.md` は `testfirst-waterfall:begin`〜`end` の節だけ） |
  | 要確認（リポジトリで書き換えている） | 基準とも正本とも違う | 触らない。差分を見せて決めてもらう |
  | 要確認（基準の記録がなく、正本と違う） | `upstream` の記録がない（このやり方の前に導入した） | 触らない。差分を見せて決めてもらう |
  | 要確認（設定に足りないキー） | `.testfirst-waterfall.json` に正本のキーがない | 触らない。§6 の一覧に沿って値を決める |
  | 削除の候補 | 正本からなくなったファイル | 触らない。消すかを聞く |
- 最初の Milestone（目標）の名前が空なら、最初の目標と期限をユーザーに聞く。決まらなければ Milestone は作らない（あとで `/testfirst-waterfall:new-milestone` で作れる）。

## 1. 事前確認（変更しない）
1. `git rev-parse --show-toplevel` でリポジトリ直下に移動する。
2. `gh auth status` と `gh repo view --json nameWithOwner,defaultBranchRef` で、GitHub に接続できることと、デフォルトブランチを確認する。
3. 作業ツリーに未コミットの変更がないことを確認する（`git status --porcelain`）。あれば止めてユーザーに伝える。
4. 正本の版を決め、プラグイン側の注意を確かめる。
   ```bash
   python3 "${CLAUDE_PLUGIN_ROOT}/skills/setup/scripts/upstream.py" fetch [--ref <版>]
   ```
   - 「インストール済みのプラグインが正本より古い」と出たら止める。スキルとフックは手元のプラグインで動くので、リポジトリ側だけ新しくすると食い違う。プラグインを更新して（`claude plugin marketplace update <マーケットプレイス>` → `claude plugin update testfirst-waterfall@<マーケットプレイス>` → `/reload-plugins`）、setup をやり直すよう伝える。
   - 「マーケットプレイスの directory から入れている」と出たら、プラグインも GitHub から取る形への切り替え（マーケットプレイスの README の「入れる」）を勧める。切り替えるかはユーザーが決める（続けてもよい）。
   - 「版を上げずにタグを打った」と出たら、その版でよいかを確かめる。
   - 以降は、ここで決まった版（`ref`）を `--ref` に渡す（途中で新しいタグが出ても版がずれないように）。
5. 既に `.testfirst-waterfall.json` がある場合は **§6 更新モード** に進む。
6. テストの実行コマンド（`test_command`）、レビューの方式（`review`）、使うエージェント（`agents`）、CI の runner と形（`runs_on`・`ci_runners`・`ci_minutes`・`ci_single_job`・`pr_test_budget_seconds`）、ボード（`project`）、見て確かめる確認点（`checkpoints`）を決める（§2、§2b、§2c、§2d、§2e、§2f）。聞き方は `skills/workflow/references/asking.md`：調べて分かる値は案として示し、設定のキーの名前ではなく、選ぶと何が変わるかで聞く。
7. 次の内容をユーザーに一覧で示し、**実行してよいか確認する**。
   - GitHub に作るもの：ラベル15種、Milestone、導入用の Issue、`develop` ブランチ（なければ）
   - 取り込む正本の版（リポジトリ、タグ、コミット）
   - リポジトリに追加するファイル（`upstream.py status --ref <版>` の結果。§4 の表）
   - `test_command`、`review`、`agents`、`runs_on`・`ci_runners`・`ci_minutes`・`ci_single_job`・`pr_test_budget_seconds`・`checkpoints` の値
   - デフォルトブランチを `develop` に変えるかどうか（`Closes #番号` の自動クローズと、Issue 用のワークフローの動作に必要）

## 2. テストの実行コマンドを決める
1. リポジトリのファイルから推定する。

| 見つかったもの | `test_command` | CI の準備（`references/ci-setup.md`） |
|---|---|---|
| `pyproject.toml` / `pytest.ini` / `requirements.txt` / `*.py` のテスト | `python3 -m pytest -q` | Python |
| `package.json`（`scripts.test` あり） | `npm test` | Node |
| `Cargo.toml` | `cargo test` | Rust |
| `build.gradle` / `build.gradle.kts` | `./gradlew test` | Java（Gradle） |
| `pom.xml` | `mvn -q test` | Java（Maven） |
| 上のどれもない | Python の既定値を提案する | Python |

2. 推定した値をユーザーに示して確認を取る。違えばユーザーの答えを使う。
3. 手元で一度実行し、コマンドが存在すること（`command not found` にならないこと）を確かめる。テストが0件でもよい。
   - 実行できない場合は、必要なツールの導入をユーザーに頼み、実行できるまで先へ進まない。
4. **言語の版を、手元と CI でそろえる。** 手元の版（Python なら `python3 --version`、Node なら `node --version`）と、`test.yml` の版（`python-version` など）を比べる。違うと、手元のゲートでは通ったのに CI で落ちる（例：新しい Python では名前に使える文字が、古い版では構文エラーになる）。
   - プロジェクトに版の指定（`.python-version`、`pyproject.toml` の `requires-python`、`.nvmrc`、`package.json` の `engines`）があれば、CI をそれに合わせる。
   - なければ、手元の版に合わせる案と、版の指定ファイルを追加する案をユーザーに示す。

## 2b. レビューの方式（`review`）を決める
1. 書き込み権限を持つ人数を調べる：`gh api "repos/{owner}/{repo}/collaborators" --jq length`（失敗したらユーザーに聞く）。
2. 1人なら `"self"`、2人以上なら `"approve"` を提案し、ユーザーに確認する（違いは `skills/workflow/references/review.md`）。
3. 決めた値を `.testfirst-waterfall.json` の `review` に書く。

## 2c. 使うエージェント（`agents`）を決める
1. Claude Code に加えて Codex でも作業するかをユーザーに聞く。
2. `.testfirst-waterfall.json` の `agents` を `["claude-code"]` または `["claude-code", "codex"]` にする。
3. `codex` を含める場合は、§4 の「Codex 用」の行もコピーする。

## 2d. CI の runner と形を決める（`runs_on`・`ci_runners`・`ci_minutes`・`ci_single_job`・`pr_test_budget_seconds`）
CI の待ちは、runner の台数で大きく変わる。GitHub のホストの runner はほぼ並列に動くが、self-hosted の runner が1台なら、PR の CI も TASK.md の同期も1列に並ぶ。
1. どこで CI を動かすかを聞く：GitHub のホストの runner（既定 `ubuntu-latest`）か、self-hosted の runner（ラベル。例 `["self-hosted", "mac-mini"]`）か。既にワークフローがあれば、その `runs-on` を既定の案にする。
2. `runs_on` を決める：ワークフローのファイル名（拡張子なし）→ ラベル。`default` は全体の既定。例：PR の CI は self-hosted、TASK.md の同期だけ GitHub のホストにして、PR の CI と runner を取り合わないようにする。
   ```json
   "runs_on": {"default": ["self-hosted", "mac-mini"], "sync-tasks": "ubuntu-latest"}
   ```
   private リポジトリで GitHub のホストの runner を使うと、無料の分を超えた時間は課金される。どちらにするかはユーザーが決める。
   **self-hosted の runner のとき**：ワークフローの雛形は、どちらの runner でも動く（`runner.environment` で分ける）。self-hosted では次のようになる。runner の機械に `uv` を入れることを勧める（なくても `python3 -m venv` で動く）。
   - checkout のあとで作業場所を戻す（`git sparse-checkout disable; git reset --hard HEAD`）。self-hosted の runner はジョブの間で作業場所を使い回すため。
   - `actions/setup-python` を使わない（self-hosted の macOS では書き込めずに落ちる）。Python は `uv`（3.12）か、runner の `python3`。
   - 依存の venv は、作業場所の外（`runner.tool_cache` の下、依存のファイルのハッシュごと）に置いて使い回す（checkout の `git clean` で消えず、毎回作り直さない）。
   - 言語の準備（`setup: begin`〜`end`）を手で直したリポジトリは、`references/ci-setup.md` の Python の節と比べ、同じ形にする案を出す。
3. `ci_runners`（PR の CI を同時に動かせる runner の台数）を決める。GitHub のホストの runner だけなら `null`（数えない）。
4. `ci_minutes`（PR の CI 1回の分数）は、既定の `null` のままにする。`null` なら、`milestone_scan.py` が直近の PR の CI のジョブの時間と待ちを測って使う（1時間キャッシュ）。固定の値にしたいときだけ数を書く。
5. `ci_single_job`：PR の CI を1つのジョブにするか。`true` なら、PR の作成と push での紐付けの検査（`link`）を Test のジョブ（`test`）の最初の step で行い、Link check のワークフローは本文と base の編集だけを扱う。runner の待ちが1つ減り、ジョブ1つ分の準備（約15秒）が要らなくなる。**`ci_runners` が 1 なら `true` を勧める。** `true` にしたら、ブランチ保護の必須チェックは `test` だけにする（`link` は本文の編集のときにしか動かないので、必須にすると PR がマージできなくなる）。
6. `pr_test_budget_seconds`：PR で流すテストの時間の予算（秒）。超えると CI が警告し、重いテストに印 `slow` を付ける合図にする（`workflow` スキルの `references/phases.md` の「重いテスト」）。分からなければ `null`（警告しない）。目安は、今の PR のテストの時間の1.5倍。
7. `ci_runners` と `ci_minutes` は、`plan` の期限のチェックと `achieve` の CI の見込み（`milestone_scan.py next`）、チームの `max_parallel` の警告（`team.py validate`）に使う。

## 2e. ボード（GitHub Projects）を使うかを決める（`project`）
1. ユーザーに聞く：Issue の進み具合を GitHub Projects のボードでも見るか（新しく作る／既存のボードにつなぐ／使わない）。使わないなら `project` は `null` のまま。
2. 使うなら、権限を確かめる：`gh auth status` の Token scopes に `project` があるか。なければ、ユーザーに `gh auth refresh -h github.com -s project` を実行してもらう（ブラウザでの許可が要る）。
3. ボードは、§4 でファイルを置いたあとに用意する。`project` は `init` が書く。
   ```bash
   python3 scripts/sync_project.py init --title "<ボードの名前>"      # 既存のボードなら --number <番号> [--owner <持ち主>]
   python3 scripts/sync_project.py sync --dry-run                      # 載る件数を見せてから、--dry-run を外して写す
   ```
   - 既に使われているボードの Status は書き換えず、項目「進み具合」を足す。
   - Actions でも1時間ごとに写したいときだけ、`project` と `repo` の権限のトークンを、ユーザーに secret `PROJECT_TOKEN` として登録してもらう（`gh secret set PROJECT_TOKEN`。AI はトークンの値を受け取らない）。なくても、スキルの実行のたびに手元から写る。

## 2f. 見て確かめる確認点（`checkpoints`）を決める
途中で人が見る回数と、あとでの直しの重さの釣り合いなので、ユーザーが選ぶ。
1. 「作ったものを、途中で何回見て確かめますか？」と聞く。
   - **A（推奨）3つとも**：設計の前に見本、目標の最初に骨組み（端から端までつないだ1機能）、要件ごとに実物を見る。ずれが小さいうちに直せる。見る回数は、目標ごとに1回と要件ごとに2回。
   - **B 見本だけ**：見る回数は要件ごとに1回。つないで初めて分かる問題は、最後まで見つからない。
   - **C 使わない**：最後にまとめて見る。止まらずに進むが、ずれの上に実装が積み上がる。
2. `.testfirst-waterfall.json` に書く：A は `{"sample": true, "skeleton": true, "demo": true}`、B は `sample` だけ `true`、C はすべて `false`。

## 3. GitHub 側の準備（承認後）
1. ラベルを作る（`skills/workflow/references/github-ops.md` の「ラベル」）。
2. 目標が決まっていれば Milestone を作る（既にあれば使う。導入後に目標を足すときは `/testfirst-waterfall:new-milestone`）。説明には `skills/plan/assets/milestone-template.md` を入れ、目的・対象の工程・スコープ・完了条件をユーザーに聞いて埋める（分からなければ空欄のままでよい。`plan` の実行時に聞く）。期限があれば `due_on` に入れる。
   ```bash
   gh api "repos/{owner}/{repo}/milestones" -f title="<目標の名前>" -f due_on="<YYYY-MM-DD>T00:00:00Z" -F description=@/tmp/milestone.md
   ```
3. `develop` がリモートになければ、デフォルトブランチから作って push する。
   ```bash
   git switch -c develop origin/<デフォルトブランチ> && git push -u origin develop
   ```
   この時点ではまだ `.testfirst-waterfall.json` がないので、フックはブロックしない。
4. ユーザーが承認した場合だけ、デフォルトブランチを変える。
   ```bash
   gh repo edit --default-branch develop
   ```

## 4. ファイルの追加
1. 導入用の Issue を起票する（タイトル「testfirst-waterfall の導入」、ラベル `phase:bd` と `maintenance`、Milestone なし。`maintenance` は、目標に属さない保守作業として紐付けの CI チェックを通すため）。番号から `T-<4桁>` のタスクIDを作る。
2. `git switch -c feature/<タスクID>-setup-testfirst-waterfall develop`
3. 正本のファイルを置く。`apply` は、ないファイルを書き、`CLAUDE.md` などへの節と `.gitignore` への行を追記し、最後に `.testfirst-waterfall.json` の `upstream` に版を記録する。既に同名のファイルがあって正本と違うものは上書きしない（「要確認」として出るので、差分を見せて判断を仰ぐ）。
   ```bash
   python3 "${CLAUDE_PLUGIN_ROOT}/skills/setup/scripts/upstream.py" apply --ref <版> [--codex]
   ```
   置き先の対応は次のとおり（`apply` が行う。手でコピーしない）。

| コピー元（assets/） | コピー先 |
|---|---|
| `DEVELOPMENT_RULES.md` | `DEVELOPMENT_RULES.md` |
| `testfirst-waterfall.json` | `.testfirst-waterfall.json`（置いたあと、`test_command`・`review`・`agents` と §2d の値にする。`upstream` は消さない） |
| `scripts/gen_tasks.py` | `scripts/gen_tasks.py` |
| `scripts/tests/test_gen_tasks.py` | `scripts/tests/test_gen_tasks.py` |
| `scripts/sync_project.py`、`scripts/tests/test_sync_project.py` | 同じ場所 |
| `scripts/check_pr_link.py` | `scripts/check_pr_link.py` |
| `scripts/tests/test_check_pr_link.py` | `scripts/tests/test_check_pr_link.py` |
| `.github/workflows/link-check.yml` | `.github/workflows/link-check.yml` |
| `.github/workflows/sync-tasks.yml` | `.github/workflows/sync-tasks.yml` |
| `.github/workflows/guard-generated-docs.yml` | `.github/workflows/guard-generated-docs.yml` |
| `.github/workflows/test.yml` | `.github/workflows/test.yml`（置いたあと、`setup: begin`〜`end`・`Run tests`・`Run PR tests`・`Run changed tests` を §2 の結果で書き換える。`references/ci-setup.md`） |
| `.github/ISSUE_TEMPLATE/*.md` | `.github/ISSUE_TEMPLATE/` |
| `.github/PULL_REQUEST_TEMPLATE.md` | `.github/PULL_REQUEST_TEMPLATE.md` |
| `claude-md-section.md` | `CLAUDE.md` の末尾に追記（`testfirst-waterfall:begin` の印が既にあれば置き換え） |
| `gitignore-section.txt` | `.gitignore` の末尾に追記（既にある行は足さない。ファイルがなければ作る） |
| **Codex 用**（`agents` に `codex` があるとき）`codex/.codex/hooks.json` と `codex/.codex/hooks/` | `.codex/hooks.json`、`.codex/hooks/`（フック一式） |
| **Codex 用** `codex/.agents/skills/` | `.agents/skills/`（`testfirst-*` のスキル） |
| **Codex 用** `codex/agents-md-section.md` | `AGENTS.md` の末尾に追記（`testfirst-waterfall:begin` の印が既にあれば置き換え） |

4. 設定の `runs_on`・`ci_single_job` を決めたら、ワークフローに書く：`python3 "${CLAUDE_PLUGIN_ROOT}/skills/setup/scripts/upstream.py" ci`
5. `docs/requirements/`、`docs/design/basic/`、`docs/design/detail/`、`tests/acceptance/`、`tests/integration/`、`tests/unit/` を、`.gitkeep` を置いて作る。既存のテスト配置があれば、その構成を優先し、`DEVELOPMENT_RULES.md` のディレクトリ節を合わせて直す。
6. キャッシュを作らない設定で、TASK.md 生成スクリプトのテストと `test_command` を実行し、通ることを確認する。
   ```bash
   PYTHONDONTWRITEBYTECODE=1 python3 -m pytest -q -p no:cacheprovider scripts/tests
   ```

## 5. コミットと PR
`git add -A` は使わず、追加・変更したファイルだけを指定する。
```bash
git add DEVELOPMENT_RULES.md .testfirst-waterfall.json .gitignore CLAUDE.md scripts/gen_tasks.py scripts/tests/test_gen_tasks.py \
  scripts/check_pr_link.py scripts/tests/test_check_pr_link.py scripts/sync_project.py scripts/tests/test_sync_project.py \
  .github/workflows/sync-tasks.yml .github/workflows/guard-generated-docs.yml .github/workflows/test.yml \
  .github/workflows/link-check.yml .github/ISSUE_TEMPLATE .github/PULL_REQUEST_TEMPLATE.md \
  docs/requirements docs/design tests/acceptance tests/integration tests/unit
# Codex 用も入れた場合は、さらに: git add .codex/hooks.json .codex/hooks .agents/skills AGENTS.md
git status --porcelain     # 上の一覧以外のファイル（__pycache__ など）がステージされていないことを確認する
git commit -m "chore(<タスクID>): testfirst-waterfall <版> を導入"
git push -u origin HEAD
gh pr create --base develop --title "chore(<タスクID>): testfirst-waterfall <版> を導入" \
  --body "Closes #<番号>

正本: <リポジトリ> <版>（コミット <コミット>）"
gh pr checks --watch       # 追加した Test ワークフローが Green になることを確認する
```

最後にユーザーへ伝えること：
- PR のリンクと CI の結果、変わること。マージしてよいかを聞き、承認されたら AI がマージする（merge commit で）。
- マージ後に GitHub の画面で行う設定：
  - Settings → Actions → General → Workflow permissions を「Read and write permissions」にする（TASK.md の同期が push できない場合）
  - main / develop のブランチ保護：PR を必須にする、force push を禁止する、必須のステータスチェックに `test`・`link` を入れる（`ci_single_job` が `true` なら `test` だけ。紐付けの検査も `test` の中で行うため）。main 向けの PR で CI が走らなかった場合もマージできなくなり、気づける。`link` は PR と Issue と目標の紐付けの検査。生成スクリプトのテストと pending の検査は `test` の中で行う。レビューの Approve は必須にしない（`achieve` の自律実行では AI がマージし、レビューは目標の完了後にまとめて行うため）。無料プランの private リポジトリではブランチ保護を使えないので、必須チェックの代わりに `achieve` がマージ前に CI と分け直しを確かめる
  - 自動マージを許す設定（Settings → General → Pull Requests → Allow auto-merge）。必須チェック（`test`・`link`）と合わせると、`achieve` は CI を待たずに次の Issue へ進み、通った PR を GitHub がマージする。ユーザーの承認を得て `gh api -X PATCH "repos/{owner}/{repo}" -F allow_auto_merge=true` で有効にする（必須チェックを設定できないリポジトリでは有効にしても使わない）
- マージ後に head ブランチを自動で削除する設定（使い終わった feature ブランチが残らない）。ユーザーの承認を得て `gh api -X PATCH "repos/{owner}/{repo}" -F delete_branch_on_merge=true` で有効にする
- Codex 用を入れた場合：Codex でこのリポジトリを開き、プロジェクトを信頼済みにしてから `/hooks` でフックを確認し、信頼済みにする（信頼するまでフックは動かない。フックを変えると再確認が必要）。スキルは `$testfirst-start` のように呼ぶ。
- TASK.md と依存関係の図（`docs/DEPENDENCIES.md`）はマージ後に自動で初回生成される（手動実行は不要）。数分後に `git fetch -q origin develop && git show origin/develop:docs/TASK.md` で確認できる。
- デフォルトブランチを `develop` にしなかった場合は、ワークフローを `main` にも入れる必要がある。

## 6. 更新モード（導入済みのリポジトリ）
1. 正本と比べる（書き換えない）。基準は `.testfirst-waterfall.json` の `upstream`（なければ「基準の記録がない」として比べる）。
   ```bash
   python3 "${CLAUDE_PLUGIN_ROOT}/skills/setup/scripts/upstream.py" status --ref <版>
   ```
   - 「要確認」のファイルは、出力の `diff -u` で差分を見て、ファイルごとに「正本に置き換える／今のままにする／手で合わせる」の案を出す。`DEVELOPMENT_RULES.md` などをリポジトリ側で書き換えている場合は、上書きしない案を基本にする。
   - 「削除の候補」は、消すかを聞く（リポジトリで書き換えているものは、特に慎重に）。
   - `upstream` の記録がないリポジトリ（このやり方の前に導入した）は、すべての違いが「要確認」になる。違いがプラグインの更新によるものかを差分で確かめ、置き換えてよいものを選んでもらう。今回の更新で `upstream` が記録され、次からは自動で見分けられることを伝える。
2. 設定（`.testfirst-waterfall.json`）と GitHub 側を確かめる。「設定に足りないキー」に出たキーは、次に沿って値を決める（勝手に既定値を入れない）。
   - `test_command` がなければ §2 で決めて追加する。
   - `review` がなければ §2b で決めて追加する。
   - `task_id_style` がなければ（旧方式 `R1-0012` / `BL-0012` で運用中）、新方式 `number`（`T-0012`、Milestone を目標として自由に使える）への切り替えを提案する。切り替える場合は `task_id_style: "number"` と、`task_id_pattern: "(?:T|R\\d+|BL)-\\d{4}"` にする。過去のコミットやブランチの旧IDはそのまま有効で、TASK.md の表示だけが `T-` に変わる、と説明する。
   - `effort_days` がなければ追加する（`plan` の期限チェック用）。
   - `generated_files` に `docs/DEPENDENCIES.md` がなければ追加する（依存関係の図。フックが編集を止める対象）。
   - `stale_days`・`forecast_days` がなければ追加する（TASK.md の「止まっている作業」と「完了見込み」）。
   - `achieve_order`（既定 `"tree"`）と `confirm_req_assumptions`（既定 `false`）がなければ追加する。
   - `checkpoints` がなければ §2f で決めて追加する（キーがないあいだは、どの確認点も働かない）。進行中の目標があれば、次が変わると伝える：設計を始めていない要件は見本の確認まで止まる。実装が終わった要件は実物の確認の対象になる。骨組みは、新しく分解する目標から働く。
   - `runs_on`・`ci_runners`・`ci_minutes`・`ci_single_job`・`pr_test_budget_seconds` がなければ §2d で決めて追加する。`runs_on` の既定の案は、今のワークフローの `runs-on`（runner を変えていれば、その値）。`ci_single_job` の既定の案は、`ci_runners` が 1 なら `true`。決めたら `upstream.py ci` で書く。`ci_single_job` を `true` にしたら、必須チェックから `link` を外すよう案内する。
   - self-hosted の runner で、ワークフローに手で入れた変更（作業場所を戻す手順、uv、venv の置き場所）は、0.13.0 から正本に入った。正本に置き換える案を出す（言語の準備を手で直していれば、`references/ci-setup.md` の Python の節と比べる）。
   - **ブランチ保護の必須チェック**：0.12.0 から、Test ワークフローのジョブは `test` だけになった（`tooling` と `no-pending` は `test` の中の step）。必須チェックに `tooling` や `no-pending` が残っていると、報告されないチェックを待って PR がマージできなくなる。更新の PR をマージする前に、必須チェックを `test`・`link` にするよう案内する（`gh api "repos/{owner}/{repo}/branches/develop/protection/required_status_checks" --jq .contexts` で確かめる。変えるのはユーザーの承認を得てから）。
   - 自動マージの設定（`gh repo view --json autoMergeAllowed`）が無効で、必須チェックがあるなら、有効にする案を出す。
   - `project` がなければ §2e で決めて追加する（使わないなら `null`）。
   - `agents` がなければ §2c で決めて追加する。`codex` を含むなら、`status` / `apply` に `--codex` を付ける（Codex 用のファイルも比べる）。
   - ラベル `blocked-by-upstream`・`maintenance`・`review-batch`・`review-deferred`・`ops`・`decision`・`team-review`・`team-approved` がなければ作る。
   - `link-check.yml` を新しく入れる場合は、ブランチ保護の必須チェックに `link` を加えるよう案内する。
   - §2 の4（言語の版を手元と CI でそろえる）を確かめ、違えば合わせる案を出す。
   - `delete_branch_on_merge` が無効なら、有効にする案を出す（`gh api "repos/{owner}/{repo}" --jq .delete_branch_on_merge`）。
3. 一覧（正本の版と基準の版、`apply` で書くもの、要確認のものへの案、設定の値、GitHub 側の変更）を示して承認を得る。
4. 承認を得たら、Issue（`testfirst-waterfall の更新（<版>）`、ラベル `phase:bd` と `maintenance`）を起票し、§4 の2と同じく feature ブランチを作る。
5. 書き込む。置き換えないと決めた「更新」のファイルは `--skip` で外す。
   ```bash
   python3 "${CLAUDE_PLUGIN_ROOT}/skills/setup/scripts/upstream.py" apply --ref <版> [--codex] [--skip <パス>]...
   ```
   続けて、要確認のうち「正本に置き換える／手で合わせる」と決まったものを直し、「削除」と決まったものを `git rm` する。設定のキーを足す（`upstream` は `apply` が書いたものを消さない）。`runs_on`・`ci_single_job` を足したり変えたりしたら、`upstream.py ci` でワークフローに書く。ラベル・Milestone・develop の作成は、無いものだけ行う。
6. §4 の6（テスト）と §5（コミットと PR）と同じ流れで PR にする。コミットとタイトルは `chore(<タスクID>): testfirst-waterfall を <版> に更新`、PR の本文に正本の版と基準の版、置き換えなかったファイルとその理由を書く。
