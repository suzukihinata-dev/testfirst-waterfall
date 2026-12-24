---
name: testfirst-makedecision
description: >
  This skill should be used when the user runs $testfirst-makedecision or asks
  "判断が要るものをまとめて", "人の判断を集めて", "決めることを Issue に書いて", "判断を反映して",
  "コメントで決めたので反映して", or "collect the decisions" in a repository using the test-first
  waterfall method. It collects what needs a human decision (decision Issues, unconfirmed PR
  assumptions in the batch review, Milestone scope overlaps, heavy questions found while working),
  writes one summarized question comment on each corresponding Issue, and, once the answers are
  written in the comments, reflects them into the decision Issue, the blocked and related Issues,
  the Milestone, the batch review and new Issues, so other sessions and agents work from them.
---

<!-- testfirst-waterfall プラグインから自動生成（tools/build_codex_assets.py）。直接編集しない。 -->

# 人の判断を集めて聞き、答えを反映する

引数: ユーザーの依頼文から読み取る。

## 考え方

- **問いと答えは Issue のコメントに残す。ただし、ユーザーには同じ中身をチャットでも見せ、チャットで答えてもらってよい。** チャットの答えは AI が Issue に書き写す（手順5）。ほかのセッション・エージェント・人が、同じ場所で問いと答えと反映を見られるようにする。
- **問いは、その判断に対応する Issue に書く。** 1つの Issue に1件のコメントにまとめ、項目に番号を振る。

  | 判断 | 書く Issue | 種類（`--kind`） |
  |---|---|---|
  | Open な人の判断の Issue（ラベル `decision`） | その Issue | `decision` |
  | まとめレビューの、確認されていない PR の仮定 | その Milestone のまとめレビューの Issue（PR ごとに1項目） | `assumption` |
  | 範囲の重複（どの目標で扱うか） | 重なっている Issue | `overlap` |
  | 見て確かめる確認点（見本・骨組み・実物） | その確認の Issue。見せるものができてから聞くので、候補には出ない（`testfirst-workflow` スキルの `references/checkpoints.md`） | `checkpoint` |
  | 作業中の Issue の中で閉じる問い | その Issue | `other` |
  | 範囲や方針が変わる、下流の多くの前提になる問いで、Issue がないもの | 先に `decision` の Issue を起票し（`$testfirst-new-task`、テンプレート `decision.md`、止まる Issue の blocked by に登録）、その Issue | `decision` |

- **決めるのは人。** AI は選択肢・影響・推奨を書くが、答えを推測で埋めない。返信が「決定」の形でなかったり、読み方が2通りあったりしたら、解釈をユーザーに確かめてから反映する。
- **反映は、結論を前提に動くすべての場所へ。** 判断の Issue だけ閉じて終わりにせず、止まっていた Issue、Milestone、まとめレビュー、作業中の PR に結論を書く（下の「反映先」）。ほかのセッションやエージェントは Issue の本文とコメントを読んで動くので、そこに書けば伝わる。要件定義書・設計書・テストなどの成果物は develop に直接書かず、直す Issue を起票して通常の流れ（`start` → `finish`）で直す。
- **印で記録する。** 問いのコメントには `<!-- testfirst-decision:ask key=… -->`、チャットの答えの記録には `<!-- testfirst-decision:answer key=… -->`、反映の記録には `<!-- testfirst-decision:applied key=… -->` が付く（`decisions.py` が付ける）。反映済みの判断は二度反映しない。人と AI が同じ GitHub アカウントでも見分けられるよう、**問いを書いた Issue に AI がコメントするときは必ず印を付ける**（印のないコメントは人の返信として読まれる）。
- 判定はスクリプトで行う：
  ```bash
  python3 "$(git rev-parse --show-toplevel)/.agents/skills/testfirst-workflow/scripts/decisions.py" collect [--milestone "<Milestone>"]
  ```
  出力：反映を待つ判断、返信はあるが「決定」の行がない判断、答えを待っている判断、まだ聞いていない候補。

## 引数

| 引数 | 意味 |
|---|---|
| なし | 反映（手順3）のあと、収集と書き込み（手順4）。先に答えを反映し、それでも残る判断を聞く |
| `<Milestone>` | その Milestone の Issue だけを見る（`--milestone`） |
| `#<Issue>` | その Issue の判断だけを扱う |
| `--apply` | 反映だけ |
| `--collect` | 収集と書き込みだけ |

## 手順

### 1. 前提を確かめる
- リポジトリ直下に `.testfirst-waterfall.json` があることを確かめる。なければ止めて、Claude Code の `/testfirst-waterfall:setup` を案内する。

### 2. 一覧を読む（読み取りだけ）
```bash
python3 "$(git rev-parse --show-toplevel)/.agents/skills/testfirst-workflow/scripts/decisions.py" collect [--milestone "<Milestone>"] --json
```
- 範囲の重複の判定は Milestone と Issue をすべて読む。重いときや不要なときは `--no-overlaps` を付ける。
- 会話の中で出た判断（`achieve` や `start` が止まった理由、作業中に出た問い）で、一覧にないものも候補に足す（種類 `other`、または `decision` の Issue を起票する）。

### 3. 反映する（「反映を待つ判断」と「返信はあるが『決定』の行がない」）
判断ごとに、次の順で行う。
1. **答えを読む。** 問いのコメント（出力の `url`）と、そのあとの返信を読む。
   - `answered`：「決定」の行を、問いの選択肢に対応させる。「推奨どおり」は、その項目で「（推奨）」を付けた選択肢のこと。条件や理由が付いていれば、それも結論に含める。
   - `closed`（decision の Issue が、結論なしで閉じられた）、`replied`（「決定」の行がない返信）：返信を読んで結論を解釈し、「#N の 1 は A（<根拠の一文>）と読みました」とユーザーに確かめる。確かめられないとき（`achieve` の自律実行の中）は反映せず、報告に回す。
   - `partial`（一部の項目だけ答えがある）：すべての項目に答えがそろうまで反映しない（報告に回す）。ユーザーが、答えた分だけ反映するよう頼んだときは、そうしてよい。
   - 答えが問いの前提を変える（「どちらでもない」「そもそも要らない」）ときは、そのまま反映先を考える。新しい問いが生まれたら、手順4で聞く。
   - **種類が `checkpoint`**（見て確かめる確認点）：下の表ではなく、`testfirst-workflow` スキルの `references/checkpoints.md` の「答えを反映する」に従う。「直す」のときは確認の Issue を閉じず、直してからもう一度聞く。
2. **反映先を決める。**

   | 反映先 | いつ | どうする |
   |---|---|---|
   | 判断の Issue（`decision`） | 種類が `decision` | 本文の「## 結論」に、結論・日付・答えのコメントへのリンクを書き（`gh issue edit <番号> --body-file`）、閉じる（`gh issue close <番号> --reason completed`）。閉じると blocked by が外れ、止まっていた Issue が進む |
   | 止まっていた Issue・関係する Issue | 本文の「決まらないと止まる Issue」、GitHub の blocked by（`gh api repos/{owner}/{repo}/issues/<番号>/dependencies/blocking`）、問いの `issues` | コメントで、結論と、その Issue への影響（何をどう作るか）を書く（先頭に `<!-- testfirst-decision:note from=#<判断の Issue> -->`）。作り方や範囲が変わるなら、本文に節「## 前提となる判断」を作り（あれば足し）、`- #<判断の Issue>: <結論>` を書く。上流待ちの仮 Issue の内容が変わるなら本文とタイトルも直す。要らなくなった Issue は `not planned` で閉じ、新しく要るものは起票する |
   | 範囲の重複の Issue | どの目標で扱うかが決まった | Issue の Milestone を付け替える（`gh issue edit <番号> --milestone "<目標>"`）。今の目標に残すなら付け替えない |
   | Milestone | スコープ・完了条件・期限・対象の工程が変わる | 説明の該当の節を書き換える（`gh api -X PATCH "repos/{owner}/{repo}/milestones/<番号>" -F description=@-`）。完了条件の「→ #番号」は残す。まとめレビューがあれば「範囲の調整」に1行足す |
   | PR の仮定（まとめレビュー） | 仮定のとおりでよい | まとめレビューの反映の記録に書く。チェックは付けない（付けるのは人） |
   | PR の仮定（まとめレビュー） | 直す | 直す Issue を起票する（元の Issue と同じ工程のラベル・Milestone・親。本文に「#<PR> の仮定を、判断 #<まとめレビュー> の <項目番号> のとおりに直す」）。まとめレビューの「範囲の調整」に1行足す |
   | 作業中の PR（Open） | 結論が PR の内容に関わる | PR にコメントで結論と直す点を書き、作者のセッションが直す。チームのときは、作者のメンバーへの修正の依頼として扱う（`achieve` の「チームで進める」） |
   | 成果物（要件定義書・設計書・テスト） | マージ済みの内容が結論と食い違う | 直す Issue を起票する（その工程のラベル、同じ Milestone）。develop に直接書かない |
   | 開発のルール | 結論が「今後は〜する」という、この Issue を越えた方針 | `DEVELOPMENT_RULES.md` のプロジェクトの節、または `CLAUDE.md`・`AGENTS.md` への追記を、`maintenance` の Issue として提案する。ユーザーの承認を得てから起票する |

3. **反映の計画を示す。** 単独で実行したときは、判断ごとに「結論 → 反映先と変える内容」を一覧で示し、承認を得てから行う。`achieve` の自律実行から行うときは、その Milestone の範囲の中で承認なしに行ってよい（Milestone の指定が範囲の中の変更の許可）。開発のルールの変更と、ほかの Milestone の説明の変更は、ユーザーに回す。
4. **行う。** 計画のとおりに書き換え・起票・付け替えをする。起票は `$testfirst-new-task` の手順に従う。
5. **記録する。** 問いを書いた Issue に、反映した内容を書く（判断ごとに1回）：
   ```bash
   python3 "$(git rev-parse --show-toplevel)/.agents/skills/testfirst-workflow/scripts/decisions.py" applied <Issue番号> --key <key> --body-file <ファイル>
   ```
   本文の形：
   ```markdown
   **判断を反映しました**（YYYY-MM-DD）
   1. <結論>
      - #12 を閉じた（結論を本文に記入）
      - #15・#16 にコメント、#16 の本文の「前提となる判断」に追加
      - Milestone「<名前>」のスコープ（含まない）に「…」を追加
      - 起票：#30（<タイトル>）
   ```
   `key` は一覧の値。decision の Issue に問いを書く前に結論が書かれたものは `<Issue番号>-0`。

### 4. 集めて書き込む（「まだ聞いていない候補」）
1. **材料を読む。** 候補ごとに、Issue の本文とコメント、止まる Issue、関係する成果物（要件定義書・設計書）、PR の本文の仮定と差分、Milestone の説明を読む。
   - 成果物や Milestone の記述から答えが決まるものは、人の判断にしない。`decision` の Issue なら、根拠を添えて「記述から決まるので閉じてよいか」をユーザーに確かめる（承認されたら AI が閉じる）。
   - 同じ問いが複数の Issue にあれば、1つの Issue で聞き、ほかは「#N で聞いている」とだけ書く。
2. **下書きを書く。** 1つの Issue に1件。形と書き方は `../testfirst-workflow/references/asking.md`（「Issue のコメントで聞くとき」の例のとおり）。答える人は、その項目だけを読んで決める。
   - 項目ごとに、選ぶだけで答えられる問い → 状況（1〜3文）→ 選択肢（推奨を A にして「（推奨）」を付ける。選ぶとどうなるか、代わりに何を失うか）→ 推奨の理由 → 決まるまで止まるもの、の順に書く。根拠のリンクは `<details>` にたたむ。
   - Issue・PR・設計書は、番号だけでなく何のことかを書く。材料の文をそのまま貼らず、経緯を知らない人の言葉に直す。
   - 重い順に並べ、1件のコメントは5項目くらいまでにする。あとで簡単に直せる仮定は、1項目にまとめて「このままでよいか」を聞く。
   - 種類ごとの選択肢の既定：PR の仮定は「A（推奨）：このままでよい／B：直す（どう直すか）」、範囲の重複は「<今の目標> で扱う／<ほかの目標> へ移す」（勧めるほうを A にする）。
   - 選択肢は2〜4個。どれにも当たらない答えも書けることは、答え方（スクリプトが付ける）に書いてある。
3. **示して承認を得る。** 単独で実行したときは、書き込む Issue と下書きをまとめて示し、直してほしい点を聞いてから書く。`achieve` の自律実行から行うときは、示さずに書いてよい。
4. **書く。** 印と答え方はスクリプトが付ける：
   ```bash
   python3 "$(git rev-parse --show-toplevel)/.agents/skills/testfirst-workflow/scripts/decisions.py" ask <Issue番号> --kind <decision|assumption|overlap|checkpoint|other> --items <項目数> [--prs 12,15] [--issues 15,16] --body-file <ファイル>
   ```
   - `--prs`：仮定を聞く PR（まとめレビューのとき。聞いた PR は次から候補に出ない）。
   - `--issues`：止まる・関係する Issue（反映するときの手がかり）。
   - 形が足りない（選択肢が1つ、推奨がない、項目の数が違うなど）と、書き込まずに直す点を出す。直して書き直す。
   - `--items` は項目の数と合わせる（すべての項目に答えがそろうと「反映を待つ判断」に出る）。

### 5. 報告する
- 反映した判断：結論と反映先（閉じた Issue、コメントした Issue、付け替え、起票、Milestone の変更）。
- 確かめが要る判断：`replied`・`closed` の解釈と、`partial` の残りの項目。
- **決めてほしいこと**：新しく聞いた判断と、答えを待っている判断を、報告の最後にまとめて書く。問い・状況・選択肢と結果・推奨・止まるものを、**Issue を開かなくても決められるように**書く（`testfirst-workflow` スキルの `references/asking.md` の「チャットの報告で答えを頼むとき」）。「#N を見て `決定: A` とコメントしてください」とだけ書かない。選択肢の画面を出せる道具（AskUserQuestion など）があれば使う。
- **チャットで答えを受けたら**、その場で Issue に書き写し、手順3で反映する（再実行を頼まない）：
  ```bash
  python3 "$(git rev-parse --show-toplevel)/.agents/skills/testfirst-workflow/scripts/decisions.py" answer <Issue番号> --key <key> --body-file <ファイル>
  ```
  本文は `決定: A（<選んだ内容>）`、項目が複数なら `決定 1: A（…）` の行と、ユーザーが付けた条件や理由。ユーザーが言っていないことを足さない。どの問いへの、どの選択肢かがはっきりしないときは、書き写す前に確かめる。

## ほかのスキルとのつながり

- `achieve`：手順1と、Issue を1件終えるごとの読み直しで、この Milestone に「反映を待つ判断」があれば、先に手順3で反映する（`collect --milestone`）。止まる前と報告の前に手順4で聞く。
- `start`：着手する Issue の本文の「前提となる判断」と、コメントの判断の記録（`testfirst-decision`）を読んで、その結論に従う。`decision` の Issue には着手せず、このスキルを案内する。
- チームで進めるとき：反映と書き込みはリーダーが行う（Milestone の説明・付け替え・まとめレビューはリーダーだけが書き換えるため）。作業のメンバーは、重い判断を `decision` の Issue にしてリーダーに知らせる。

## 守ること

- 答えを推測で決めない。解釈に迷う返信は、ユーザーに確かめるまで反映しない。
- まとめレビューのチェックとクローズは、ユーザーの承認なしに行わない（承認されたら AI が行う。`testfirst-workflow` スキルの `references/review.md`）。
- 成果物（要件定義書・設計書・テスト・コード）を develop に直接書き換えない。直す Issue を起票する。
- 開発のルールの変更は、ユーザーの承認を得てから起票する。
- 問いを書いた Issue に、印のないコメントを AI が書かない。
