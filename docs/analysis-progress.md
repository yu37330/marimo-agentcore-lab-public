# Analysis progress (local prototype)

Sparkyのイベント表示・再接続の設計だけを参考にした独自実装。既存React、FastAPI、AgentCore呼出し、marimo Studioおよび不変Run履歴を保持する。LangGraph、新しいDB、認証基盤、LLMやクラウドの追加依存関係は導入していない。

## 起動と境界

- 合成データ専用。Linux/WSLのローカル単一worker BFFに `FACTORY_PROGRESS=1 AGENT_MODE=demo` を指定して明示的に有効化する。Runtimeもdemoで起動し、両者は同じ `LOCAL_ARTIFACT_ROOT` を使用する。READMEのローカル起動手順に従う。
- 進捗の有効化はBFFの設定であり、AWS構成、Claudeモード、非loopbackクライアントでは無効。外部公開やリバースプロキシ経由での運用を許可するものではない。本番認証・認可は未実装。
- 既存同期のRun APIは変更せず利用できる。進捗機能を無効にした場合は以前と同じUI操作。共同分析のHITL Notebook、Lens、テンプレート、監視には進捗をまだ接続していない。
- 一度に進捗付きジョブ1件まで。単一プロセスの制約であり、異なるジョブIDによる全API横断の重複排除やマルチworker排他ではない。

## API・永続化

- `GET /api/analysis-progress`: 機能の有効化状態。
- `POST /api/projects/{project_id}/analysis-jobs/{job_id}`: UUIDv4を指定して受付（202）。同一ジョブID・同一要求の再送は状態取得のみ。内容が異なる要求は拒否。既存Runの親・入力検証と保存処理を共通利用する。
- `GET /api/projects/{project_id}/analysis-jobs/{job_id}`: 保存済み状態・イベントの取得。
- `GET /api/projects/{project_id}/analysis-jobs/{job_id}/events`: SSE。Last-Event-IDにより既読イベントより後を再送する。空き時間にはheartbeat。GETは分析を起動しない。
- `analysis-jobs/{job_id}/claim.json` に不変要求・実行payload、`events/{seq}.json` に実測イベントを保存する。プロジェクトID照合を行う。既存Runの保存先は変更しない。
- ブラウザはsessionStorageにプロジェクトID・ジョブIDのみを保存し、再読込で状態を取得する。通信エラー時に同期APIへのフォールバックや自動POSTをしない。受付不明時の追跡解除は停止ではない。
- 成功Runの記録がある場合のみ完了を表示。完了イベントの書込みに失敗しても既存の成功Runから状態を確認できる。失敗時は成功履歴に登録しない。
- BFFプロセス再起動で実行中タスクが失われた場合、状態は不明（interrupted）。これは観測時の派生状態で、Runtimeが停止した証明ではない。既存claimから自動再実行・再開しない。後から残った成果物を自動公開しない。

## 実行段階

受付→Runtime呼出し→入力取得・照合→計画確定→計算完了→Studio出力→検証→保存→Runtime応答確認→Run登録。

SSEは実際の境界イベントのみ配信する。パーセント、モデル内部思考、未観測のツール実行を生成しない。失敗・中断状態は明示する。段階イベントのない旧Runtimeでは観測できた段階だけが表示される。

## 検証

Windows環境でPython回帰・追加164件、React Flowテスト3件、Vite build、実Chromiumの既存系譜UI検証を実施。新規ブラウザ検証は分離したloopback BFFとRuntime HTTPサーバー、実計算・保存・SSEを使用し、Studio CLI出力と検証関数のみfixtureに置き換えた。分析途中と完了後の再読込、10イベント、1 POST/claim/Run、JSエラーなしを確認。SSE再送、重複ID、異なるプロジェクト、失敗・中断・完了記録との整合もテストした。

```sh
uv run --no-sync pytest -q
cd frontend
npm ci
node --test tests/threadGraph.test.js
npm run build
cd ..
# Playwright・Chromiumが利用可能なPython環境から
python scripts/smoke_progress_browser.py --backend-python .venv/Scripts/python.exe
python scripts/smoke_threads_browser.py
```

実Studio/実AWS/実LLMの新規進捗経路は未検証。強制中断時のRuntime停止保証、永続ワーカー・マルチworker・認証認可・本番キュー・監査・ストレージ連携は別の設計課題。製造機密データを使用しない。

参考: https://github.com/aws-samples/sample-ai-assistant-on-agentcore
