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
リポジトリ側（ルール文書、ワークフロー、Codex 用のファイル）は、各リポジトリで `/testfirst-waterfall:setup` の更新モードを実行して反映します。

## 版を出す（開発者向け）

- `plugins/testfirst-waterfall/.claude-plugin/plugin.json` の `version` を上げないと、利用者に更新が配られません。
- 版ごとにタグ `v<版>` を付けます。
- テスト: `python3 -m pytest -q plugins/testfirst-waterfall/tests plugins/testfirst-waterfall/skills/setup/assets/scripts/tests`
- 検証: `claude plugin validate .`
