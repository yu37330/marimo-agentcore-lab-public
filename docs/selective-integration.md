# Selective integration — analysis threads, progress, visual exploration

既存の Factory AI Studio を維持し、外部OSSのプラットフォーム全体を移植しない。

## Data Threads (implemented, local UI)

- Data Formulator の分析系譜UXを参考に、既存の ProjectDetail.runs の親IDから読み取り専用グラフを描画する。新しい系譜DB、AI、外部APIは不要。
- MIT の React Flow (@xyflow/react 12.12.1) は表示を開いた場合のみロード。ノード選択は既存の履歴選択と同じ操作。分岐実行は既存の明示ボタンとサーバー側の同一データ検証を使用する。元の履歴・ブックマーク一覧は保持する。
- 欠落親、自己参照、データハッシュ不一致、循環は推測で接続せず警告。300件を超える場合は既存一覧にフォールバック。
- 対象は成功した保存済みRun。共同分析の個別HITL Notebookの系譜表示、未完了/失敗仮説のグラフ統合は別段階。グラフから削除・親の書き換え・新しいデータの取得は行わない。
- Windows ローカル環境: 既存 pytest 159件、新規 node:test 3件、Vite build、ChromiumによるUIの選択・分岐リクエスト（合成API fixture）を検証。React Flowの選択通知と制御状態の競合を初回ブラウザ検証で検出し、ノードクリックを単一の選択経路にした後に再検証。API fixtureのブラウザ検証は実AWS/LLM/Studio生成検証ではない。

```sh
cd frontend
npm ci
node --test tests/threadGraph.test.js
npm run build
cd ..
# playwright と Chromium を導入済みの環境のみ
python scripts/smoke_threads_browser.py
```

## Analysis progress (next)

Sparkyのイベント配信・再接続の考え方だけを参考にする。既存AgentCore/Claude SDKを維持し、LangGraph/認証基盤/Knowledge Baseを移植しない。まず既存Run実行の実際の進捗イベントを配信し、完了済み記録と対応付ける。未観測のモデル内部処理を進捗として表示しない。永続ジョブ/再接続の実装前には切断時の状態と再実行禁止を明記する。

## Visual exploration (next)

Graphic Walker のReactコンポーネントだけを候補とし、marimo Studio/Lensは保持する。まず明示操作で許可された合成スナップショットの読み取り専用探索を検証。実データ・任意SQL・全データのブラウザ送信・新規永続化・自動実行は別の設計・権限レビューが必要。依存サイズとライセンスを確認し、既存ビューの初期ロードには含めない。

## Upstream references

- https://github.com/microsoft/data-formulator — Data Threads concept
- https://reactflow.dev/learn — React Flow component API
- https://github.com/aws-samples/sample-ai-assistant-on-agentcore — streaming reference
- https://github.com/Kanaries/graphic-walker — React visualization component

本プロジェクトは独自実装。参照リポジトリを丸ごとコピーしない。既存の合成データ・ローカル限定のセキュリティ制約を変更しない。
