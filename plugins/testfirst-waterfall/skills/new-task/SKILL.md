---
name: new-task
description: >
  This skill should be used when the user runs /testfirst-waterfall:new-task or asks to
  "タスクを起票して", "Issue を作って", "Sub-Issue にして", "要件を追加して", or when a new
  piece of work appears during a test-first waterfall task and needs its own Issue.
  It creates a GitHub Issue with the phase label, Milestone and template body, and links
  it as a Sub-Issue of its parent.
argument-hint: "<req|bd|dd|imp|st|maint> <タイトル> [--parent <番号>] [--milestone <Milestone 名>] [--assign <チーム>]"
metadata:
  version: "0.14.0"
---

# タスク（Issue）の起票

引数: `$ARGUMENTS`

## 手順

1. 引数からフェーズ（REQ / BD / DD / IMP / ST）または種類（人の作業 `ops`・人の判断 `decision`）、タイトル、親 Issue、Milestone を読み取る。足りないものは次の順で補う。
   - 人が行う作業（実データの投入、人による調査・確認、外部への依頼）は `ops`、人が決めないと進めない問いは `decision` にする（工程ラベルは付けない。テンプレートは `ops.md`・`decision.md`）。`decision` は、止まる Issue の blocked by に登録する。起票したら、`/testfirst-waterfall:makedecision #<番号>` の手順4で、問い・選択肢・推奨をその Issue のコメントに書いてよい（答えると反映される）。
   - 保守・基盤の作業（CI、開発用のツール、リポジトリの設定。`maint`）は、ラベル `maintenance` と `phase:bd` を付け、親は付けない（`workflow` スキルの `references/phases.md` の「保守・基盤の作業」）。本文は `## 概要`・`## 今の数字`（計測の結果。まだなら「試しで取る」）・`## 目標の指標`・`## 受入基準`（確かめられる数字）と、末尾の `> 規模:`。Milestone は付けなくてよい。
   - フェーズが不明なら、V字の順序で親の1つ下（REQ → BD → DD → IMP）にする。
   - Milestone（目標）は、Issue の工程を「対象の工程」に含む Open な目標から、`/testfirst-waterfall:triage` と同じ規則で決める。
     1. 親の目標が、この工程を対象にしているなら、それ（例：BD の下の DD は、同じ「設計を完了させる」へ）。
     2. そうでなければ、この工程を対象にする目標（例：DD の下の IMP は「実装を完了させる」へ）。複数あれば候補を示して質問する。
     3. 1つもなければ付けずに起票し（Backlog に入る）、目標を作る（`/testfirst-waterfall:new-milestone`）か「対象の工程」に追記するよう伝える。
     - 引数で指定された Milestone が工程に合わないときは、そのまま付けずに確認する。
     - 迷ったら `python3 "${CLAUDE_PLUGIN_ROOT}/skills/workflow/scripts/milestone_scan.py" scan` の「Milestone ごとの所見」で各目標の対象の工程を確かめる。
   - それでも決まらない値はユーザーに質問する（聞き方は `skills/workflow/references/asking.md`）。
   - 旧方式（`task_id_style: milestone`）では、Milestone がタスクIDの一部になるので、着手後に変えない。
2. 同じ内容の Open な Issue がないか検索する（`gh issue list --search "<キーワード> in:title" --state open`）。あれば起票せずにユーザーに示す。
3. `.github/ISSUE_TEMPLATE/<フェーズ>.md` から本文を作り、分かっている欄（親 Issue、設計書のパス、テストリスト）を埋める。**タイトルと本文は `skills/workflow/references/writing.md` に従う**：タイトルは「何を、どうする」を40字くらいまでで（工程名・略号・数値を詰め込まない）、先頭の「概要」は経緯を知らない人に分かる言葉で書き、空の欄と説明用のコメントは消す。本文の末尾の区切り線の下に `> 規模: 小／中／大` を必ず書く（目安：小＝半日、中＝1日、大＝2日。完了見込みに使う）。
4. 起票し、親があれば Sub-Issue として接続する（`skills/workflow/references/github-ops.md` の「Issue」「Sub-Issue」）。
   - **ラベル・Milestone・担当・本文は、`gh issue create` の1回で付ける**（`--label` を工程・`planned`・`blocked-by-upstream`・`team:<チーム>` の分だけ重ね、`--milestone`、担当が決まっていれば `--assignee`、本文は依存の行まで書いてから `--body-file`）。起票のあとにラベルや本文を1つずつ足さない（編集のたびに Issue のイベントが起き、Actions を起動するリポジトリがあるため）。
   - `--assign <チーム>` があれば、先に `team.py validate <チーム>` を通し、ラベル `team:<チーム>` を起票と同じ1回で付ける（Milestone のチームより優先。ラベルがなければ先に `gh label create "team:<チーム>" --force`）。起票したあとで付けるときは `python3 "${CLAUDE_PLUGIN_ROOT}/skills/workflow/scripts/team.py" assign <チーム> --issue <番号>`。
   - 親以外に完了を待つ Issue があれば、本文の末尾に `> 依存: #<番号>` を書いてから起票し、起票のあとで「blocked by」として登録する（同じ文書の「依存（blocked by）」。Sub-Issue と blocked by の登録は、Issue のイベントにならない）。
5. ボードを使っていれば写す：`python3 scripts/sync_project.py sync --if-configured`（まとめて起票するときは最後に1回。失敗しても起票は済んでいるので、エラーを報告して続ける）。
6. 結果を報告する：作った Issue を「タイトル（#番号、URL）」で示し、親と、次にすることを添える。
   - TASK.md と依存関係の図（`docs/DEPENDENCIES.md`）は自動で更新されるので、編集しない。

## 一度に複数作る場合（DD からの IMP 分割など）
- テストリストのまとまりごとに 3〜4 を繰り返す。
- 作る前に、作成する Issue の一覧（タイトル、フェーズ、親）をユーザーに示して確認を取る。
