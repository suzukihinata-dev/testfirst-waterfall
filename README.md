# testfirst-tools marketplace

テストファースト・ウォーターフォール開発用の Claude Code プラグイン（`testfirst-waterfall`）を配るマーケットプレイスです。
プラグインの本体は `plugins/testfirst-waterfall/` にあります（説明はその中の README.md）。

## 入れる（PC ごとに1回）

このリポジトリは private なので、先に git の認証を PC に保存しておきます。

```bash
gh auth login
gh auth setup-git
```

マーケットプレイスを登録して、プラグインを入れます。

```bash
claude plugin marketplace add suzukihinata-dev/testfirst-waterfall
claude plugin install testfirst-waterfall@testfirst-tools
```

以前に zip から入れていた場合は、同じ名前のマーケットプレイスを先に外します（プラグインも一緒に外れます）。

```bash
claude plugin marketplace remove testfirst-tools
```

## 更新する

```bash
claude plugin marketplace update testfirst-tools
claude plugin update testfirst-waterfall@testfirst-tools
```

Claude Code の中では `/reload-plugins` を実行します。`/plugin` の Marketplaces でこのマーケットプレイスの自動更新を有効にすると、この手順はいりません。
リポジトリ側（ルール文書、ワークフロー、Codex 用のファイル）は、各リポジトリで `/testfirst-waterfall:setup` の更新モードを実行して反映します。setup はこの GitHub のリポジトリの最新の `v*` タグを正本として取り込みます（インストール済みのプラグインのフォルダからはコピーしません）。プラグインが正本より古いと止まるので、先にプラグインを更新してください。

## 版を出す（開発者向け）

- `plugins/testfirst-waterfall/.claude-plugin/plugin.json` の `version` を上げないと、利用者に更新が配られません。
- 版ごとにタグ `v<版>` を付けて push します。**タグを push した時点で、各リポジトリの setup がその版を取り込むようになります**（setup の正本は最新の `v*` タグ）。タグは `main` にマージしたあとのコミットに付け、`plugin.json` の `version` と同じ版にします（違うと setup が警告します）。
- テスト: `python3 -m pytest -q plugins/testfirst-waterfall/tests plugins/testfirst-waterfall/skills/setup/assets/scripts/tests`
- 検証: `claude plugin validate .`
