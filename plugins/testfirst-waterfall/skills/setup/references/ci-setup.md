# Test ワークフローの準備手順（言語別）

`.github/workflows/test.yml` の `# --- setup: begin ---` から `# --- setup: end ---` までを、下のブロックで置き換える。`Run tests` の `run:` は `.testfirst-waterfall.json` の `test_command` にする。インデントは `steps:` の要素（6スペース）に揃える。

`Run changed tests` の `run:` は、上流の PR（変えたのが `docs/` とテストのファイルだけ）で、変わったテストのファイルだけを流すコマンドにする。ファイルは環境変数 `$CHANGED_TESTS` に空白区切りで入る。ファイルを渡せない言語は、`test_command` と同じにする（全テストを流す）。

`Run PR tests` の `run:` は、PR で流すコマンド（重いテストの印 `slow` を除く。`workflow` スキルの `references/phases.md` の「重いテスト」）。印で外せない言語は、`test_command` と同じにする。重いテストは、毎日の定期実行と release / hotfix / main への push の `Run tests` で流れる。

| 言語 | `Run PR tests` の `run:` | `Run changed tests` の `run:` |
|---|---|---|
| Python（pytest） | `python3 -m pytest -q -m "not slow"`（`pyproject.toml` か `pytest.ini` に印 `slow` を登録する） | `python3 -m pytest -q $CHANGED_TESTS` |
| Node（jest / vitest） | `test_command` と同じ（重いテストは別の設定ファイルに分け、`test_command` から外す） | `npm test -- $CHANGED_TESTS` |
| Rust | `cargo test`（重いテストは `#[ignore]`、定期実行の `Run tests` を `cargo test -- --include-ignored` に） | `test_command` と同じ |
| Java・C / C++ | `test_command` と同じ | `test_command` と同じ |

どの言語でも、GitHub のホストの runner と self-hosted の runner の両方で動くように書く（`actions/setup-*` には `if: runner.environment == 'github-hosted'` を付け、self-hosted では runner の機械に入っているものを使う。依存は作業場所の外に置いて使い回す）。

## Python
GitHub のホストの runner では `actions/setup-python`、self-hosted の runner では `uv`（なければ runner の `python3`）を使う。self-hosted では venv を `runner.tool_cache` の下に、依存のファイルのハッシュごとに置いて使い回す（作業場所の中に置くと、checkout の `git clean` で毎回消え、作り直したあとの最初の import が遅い）。
```yaml
      # --- setup: begin ---
      - uses: actions/setup-python@v5
        if: runner.environment == 'github-hosted'
        with:
          python-version: "3.12"
      - name: Install dependencies
        run: |
          # self-hosted の runner では、venv を作業場所の外（runner の tool_cache）に置き、依存のファイルが同じあいだ使い回す
          key=$(cat requirements*.txt pyproject.toml 2>/dev/null | shasum -a 256 | cut -c1-16)
          if [ "$RUNNER_ENVIRONMENT" = self-hosted ]; then
            venv="${RUNNER_TOOL_CACHE:-$HOME/.cache}/testfirst-venv/${GITHUB_REPOSITORY//\//-}-py3.12-$key"
          else
            venv="$RUNNER_TEMP/venv"
          fi
          if [ ! -f "$venv/.ready" ]; then
            rm -rf "$venv"
            if command -v uv >/dev/null; then
              uv venv -q --python 3.12 "$venv"
              uv pip install -q --python "$venv/bin/python" pytest
              if [ -f requirements.txt ]; then uv pip install -q --python "$venv/bin/python" -r requirements.txt; fi
              if [ -f pyproject.toml ]; then uv pip install -q --python "$venv/bin/python" -e . || true; fi
            else
              python3 -m venv "$venv"
              "$venv/bin/python" -m pip install -q --upgrade pip pytest
              if [ -f requirements.txt ]; then "$venv/bin/python" -m pip install -q -r requirements.txt; fi
              if [ -f pyproject.toml ]; then "$venv/bin/python" -m pip install -q -e . || true; fi
            fi
            touch "$venv/.ready"
          fi
          echo "$venv/bin" >> "$GITHUB_PATH"
      # --- setup: end ---
```

## Node（TypeScript / JavaScript）
self-hosted の runner では、runner の機械に入っている Node を使う。
```yaml
      # --- setup: begin ---
      - uses: actions/setup-node@v4
        if: runner.environment == 'github-hosted'
        with:
          node-version: "22"
          cache: npm
      - run: npm ci
      # --- setup: end ---
```

## Rust
GitHub のランナーには Rust が入っているので、準備は不要。
```yaml
      # --- setup: begin ---
      # --- setup: end ---
```

## Java（Gradle / Maven）
```yaml
      # --- setup: begin ---
      - uses: actions/setup-java@v4
        if: runner.environment == 'github-hosted'
        with:
          distribution: temurin
          java-version: "21"
      # --- setup: end ---
```

## C / C++（CMake）
GitHub のランナーには gcc と cmake が入っている。`test_command` は例えば次のようにする。
```
cmake -S . -B build && cmake --build build && ctest --test-dir build --output-on-failure
```
```yaml
      # --- setup: begin ---
      # --- setup: end ---
```

置き換えたあと、YAML として読めることを確認する。
```bash
python3 -c "import yaml,sys; yaml.safe_load(open('.github/workflows/test.yml'))" 2>/dev/null || ruby -ryaml -e "YAML.load_file('.github/workflows/test.yml')"
```
