---
name: setup
description: >
  This skill should be used when the user runs /testfirst-waterfall:setup or asks to
  "導入して", "セットアップして", "このリポジトリに testfirst-waterfall を入れて",
  "testfirst-waterfall を更新して", or "install the test-first waterfall rules into this repo".
  It installs (or upgrades) the rules file, Issue templates, the TASK.md generator, the test CI,
  labels, and the first Milestone in the current repository.
argument-hint: "[最初の Milestone（目標）の名前]"
disable-model-invocation: true
metadata:
  version: "0.8.0"
---

# リポジトリへの導入・更新

`${CLAUDE_PLUGIN_ROOT}/skills/setup/assets/` の内容を、現在のリポジトリに入れる。最初の Milestone（目標）の名前は `$ARGUMENTS`。空なら、最初の目標（例:「設計を完了させる」）と期限をユーザーに聞く。決まらなければ Milestone は作らない（あとで `plan` の実行時に作れる）。

## 1. 事前確認（変更しない）
1. `git rev-parse --show-toplevel` でリポジトリ直下に移動する。
2. `gh auth status` と `gh repo view --json nameWithOwner,defaultBranchRef` で、GitHub に接続できることと、デフォルトブランチを確認する。
3. 作業ツリーに未コミットの変更がないことを確認する（`git status --porcelain`）。あれば止めてユーザーに伝える。
4. 既に `.testfirst-waterfall.json` がある場合は **§6 更新モード** に進む。
5. テストの実行コマンド（`test_command`）、レビューの方式（`review`）、使うエージェント（`agents`）を決める（§2、§2b、§2c）。
6. 次の内容をユーザーに一覧で示し、**実行してよいか確認する**。
   - GitHub に作るもの：ラベル13種、Milestone、導入用の Issue、`develop` ブランチ（なければ）
   - リポジトリに追加するファイル（§4 の表）
   - `test_command`、`review`、`agents` の値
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

## 3. GitHub 側の準備（承認後）
1. ラベルを作る（`skills/workflow/references/github-ops.md` の「ラベル」）。
2. 目標が決まっていれば Milestone を作る（既にあれば使う）。説明には `skills/plan/assets/milestone-template.md` を入れ、目的・対象の工程・スコープ・完了条件をユーザーに聞いて埋める（分からなければ空欄のままでよい。`plan` の実行時に聞く）。期限があれば `due_on` に入れる。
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
3. 次のファイルを置く。既に同名のファイルがある場合は上書きせず、ユーザーに差分を見せて判断を仰ぐ。

| コピー元（assets/） | コピー先 |
|---|---|
| `DEVELOPMENT_RULES.md` | `DEVELOPMENT_RULES.md` |
| `testfirst-waterfall.json` | `.testfirst-waterfall.json`（`test_command` を §2 で決めた値にする） |
| `scripts/gen_tasks.py` | `scripts/gen_tasks.py` |
| `scripts/tests/test_gen_tasks.py` | `scripts/tests/test_gen_tasks.py` |
| `scripts/check_pr_link.py` | `scripts/check_pr_link.py` |
| `scripts/tests/test_check_pr_link.py` | `scripts/tests/test_check_pr_link.py` |
| `.github/workflows/link-check.yml` | `.github/workflows/link-check.yml` |
| `.github/workflows/sync-tasks.yml` | `.github/workflows/sync-tasks.yml` |
| `.github/workflows/guard-generated-docs.yml` | `.github/workflows/guard-generated-docs.yml` |
| `.github/workflows/test.yml` | `.github/workflows/test.yml`（`setup: begin`〜`end` と `Run tests` を §2 の結果で書き換える） |
| `.github/ISSUE_TEMPLATE/*.md` | `.github/ISSUE_TEMPLATE/` |
| `claude-md-section.md` | `CLAUDE.md` の末尾に追記（`testfirst-waterfall:begin` の印が既にあれば置き換え） |
| `gitignore-section.txt` | `.gitignore` の末尾に追記（既にある行は足さない。ファイルがなければ作る） |
| **Codex 用**（`agents` に `codex` があるとき）`codex/.codex/hooks.json` と `codex/.codex/hooks/` | `.codex/hooks.json`、`.codex/hooks/`（フック一式） |
| **Codex 用** `codex/.agents/skills/` | `.agents/skills/`（`testfirst-*` のスキル） |
| **Codex 用** `codex/agents-md-section.md` | `AGENTS.md` の末尾に追記（`testfirst-waterfall:begin` の印が既にあれば置き換え） |

4. `docs/requirements/`、`docs/design/basic/`、`docs/design/detail/`、`tests/acceptance/`、`tests/integration/`、`tests/unit/` を、`.gitkeep` を置いて作る。既存のテスト配置があれば、その構成を優先し、`DEVELOPMENT_RULES.md` のディレクトリ節を合わせて直す。
5. キャッシュを作らない設定で、TASK.md 生成スクリプトのテストと `test_command` を実行し、通ることを確認する。
   ```bash
   PYTHONDONTWRITEBYTECODE=1 python3 -m pytest -q -p no:cacheprovider scripts/tests
   ```

## 5. コミットと PR
`git add -A` は使わず、追加・変更したファイルだけを指定する。
```bash
git add DEVELOPMENT_RULES.md .testfirst-waterfall.json .gitignore CLAUDE.md scripts/gen_tasks.py scripts/tests/test_gen_tasks.py \
  scripts/check_pr_link.py scripts/tests/test_check_pr_link.py \
  .github/workflows/sync-tasks.yml .github/workflows/guard-generated-docs.yml .github/workflows/test.yml \
  .github/workflows/link-check.yml .github/ISSUE_TEMPLATE \
  docs/requirements docs/design tests/acceptance tests/integration tests/unit
# Codex 用も入れた場合は、さらに: git add .codex/hooks.json .codex/hooks .agents/skills AGENTS.md
git status --porcelain     # 上の一覧以外のファイル（__pycache__ など）がステージされていないことを確認する
git commit -m "chore(<タスクID>): testfirst-waterfall を導入"
git push -u origin HEAD
gh pr create --base develop --title "chore(<タスクID>): testfirst-waterfall を導入" --body "Closes #<番号>"
gh pr checks --watch       # 追加した Test ワークフローが Green になることを確認する
```

最後にユーザーへ伝えること：
- PR のリンクと CI の結果。マージは人が行う（merge commit で）。
- マージ後に GitHub の画面で行う設定：
  - Settings → Actions → General → Workflow permissions を「Read and write permissions」にする（TASK.md の同期が push できない場合）
  - main / develop のブランチ保護：PR を必須にする、force push を禁止する、必須のステータスチェックに `test`・`tooling`・`link` を入れる（main 向けの PR で CI が走らなかった場合もマージできなくなり、気づける。`link` は PR と Issue と目標の紐付けの検査）。レビューの Approve は必須にしない（`achieve` の自律実行では AI がマージし、レビューは目標の完了後にまとめて行うため）。無料プランの private リポジトリではブランチ保護を使えないので、必須チェックの代わりに `achieve` がマージ前に CI と分け直しを確かめる
  - マージ後に head ブランチを自動で削除する設定（使い終わった feature ブランチが残らない）。ユーザーの承認を得て `gh api -X PATCH "repos/{owner}/{repo}" -F delete_branch_on_merge=true` で有効にする
- Codex 用を入れた場合：Codex でこのリポジトリを開き、プロジェクトを信頼済みにしてから `/hooks` でフックを確認し、信頼済みにする（信頼するまでフックは動かない。フックを変えると再確認が必要）。スキルは `$testfirst-start` のように呼ぶ。
- TASK.md と依存関係の図（`docs/DEPENDENCIES.md`）はマージ後に自動で初回生成される（手動実行は不要）。数分後に `git fetch -q origin develop && git show origin/develop:docs/TASK.md` で確認できる。
- デフォルトブランチを `develop` にしなかった場合は、ワークフローを `main` にも入れる必要がある。

## 6. 更新モード（導入済みのリポジトリ）
1. `.testfirst-waterfall.json` と、§4 の表の各ファイルを、assets の最新版と比べる。
2. 差分の一覧をユーザーに示す。特に次を確認する。
   - `test_command` がなければ §2 で決めて追加する。
   - `review` がなければ §2b で決めて追加する。
   - `task_id_style` がなければ（旧方式 `R1-0012` / `BL-0012` で運用中）、新方式 `number`（`T-0012`、Milestone を目標として自由に使える）への切り替えを提案する。切り替える場合は `task_id_style: "number"` と、`task_id_pattern: "(?:T|R\\d+|BL)-\\d{4}"` にする。過去のコミットやブランチの旧IDはそのまま有効で、TASK.md の表示だけが `T-` に変わる、と説明する。
   - `effort_days` がなければ追加する（`plan` の期限チェック用）。
   - `generated_files` に `docs/DEPENDENCIES.md` がなければ追加する（依存関係の図。フックが編集を止める対象）。`scripts/gen_tasks.py`・`scripts/tests/test_gen_tasks.py`・`guard-generated-docs.yml` も最新版に置き換える。
   - ラベル `blocked-by-upstream`・`maintenance`・`review-batch`・`review-deferred` がなければ作る。
   - `scripts/check_pr_link.py`・`scripts/tests/test_check_pr_link.py`・`.github/workflows/link-check.yml` がなければ追加し、ブランチ保護の必須チェックに `link` を加えるよう案内する。
   - `stale_days`・`forecast_days` がなければ追加する（TASK.md の「止まっている作業」と「完了見込み」）。
   - `achieve_order`（既定 `"tree"`）と `confirm_req_assumptions`（既定 `false`）がなければ追加する。
   - ラベル `ops`・`decision` がなければ作り、Issue テンプレート `ops.md`・`decision.md` を追加する。
   - §2 の4（言語の版を手元と CI でそろえる）を確かめ、違えば合わせる案を出す。
   - `delete_branch_on_merge` が無効なら、有効にする案を出す（`gh api "repos/{owner}/{repo}" --jq .delete_branch_on_merge`）。
   - `agents` がなければ §2c で決めて追加する。`codex` を含むなら、Codex 用のファイル（`.codex/hooks.json`、`.codex/hooks/`、`.agents/skills/testfirst-*`、AGENTS.md の節）を assets の最新版に合わせる。
   - `.github/workflows/test.yml` がなければ追加する。あれば、`setup: begin`〜`end` と `Run tests` の中身（言語の準備とテストのコマンド）は残したまま、それ以外（実行のきっかけ、`no-pending` の条件など）を最新版に合わせる。
   - `.github/workflows/sync-tasks.yml` が assets と違えば、最新版に置き換える（自動実行のきっかけが増えている場合がある）。
   - `.gitignore` に `gitignore-section.txt` の行が揃っているか。
   - `DEVELOPMENT_RULES.md` をリポジトリ側で書き換えている場合は、上書きせず差分を見せる。
3. 承認を得たら、Issue（`testfirst-waterfall の更新`、ラベル `phase:bd` と `maintenance`）を起票し、§4〜§5 と同じ流れで feature ブランチ → PR にする。ラベル・Milestone・develop の作成は、無いものだけ行う。
