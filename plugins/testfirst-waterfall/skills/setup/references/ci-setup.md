# Test ワークフローの準備手順（言語別）

`.github/workflows/test.yml` の `# --- setup: begin ---` から `# --- setup: end ---` までを、下のブロックで置き換える。`Run tests` の `run:` は `.testfirst-waterfall.json` の `test_command` にする。インデントは `steps:` の要素（6スペース）に揃える。

`Run changed tests` の `run:` は、上流の PR（変えたのが `docs/` とテストのファイルだけ）で、変わったテストのファイルだけを流すコマンドにする。ファイルは環境変数 `$CHANGED_TESTS` に空白区切りで入る。ファイルを渡せない言語は、`test_command` と同じにする（全テストを流す）。

| 言語 | `Run changed tests` の `run:` |
|---|---|
| Python（pytest） | `python3 -m pytest -q $CHANGED_TESTS` |
| Node（jest / vitest） | `npm test -- $CHANGED_TESTS` |
| Rust・Java・C / C++ | `test_command` と同じ |

## Python
```yaml
      # --- setup: begin ---
      - uses: actions/setup-python@v5
        with:
          python-version: "3.12"
      - name: Install dependencies
        run: |
          python3 -m pip install --upgrade pip pytest
          if [ -f requirements.txt ]; then python3 -m pip install -r requirements.txt; fi
          if [ -f pyproject.toml ]; then python3 -m pip install -e . || true; fi
      # --- setup: end ---
```

## Node（TypeScript / JavaScript）
```yaml
      # --- setup: begin ---
      - uses: actions/setup-node@v4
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
