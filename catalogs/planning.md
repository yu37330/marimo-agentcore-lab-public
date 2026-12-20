# Production Planning & Scheduling — Reference Design

2026-12-19。既存の5分類カタログに登録した設計候補を、生産計画の仕事に沿って使い分ける。実行可能な標準テンプレートの追加や既存ソルバーの変更ではない。

## 1. 目的別の選択

| 目的 | Analysis | Visualization | Template |
| --- | --- | --- | --- |
| 設備別の作業順序と制約を確認 | ana-planning-feasibility | viz-planning-resource-gantt | tpl-planning-resource-gantt |
| 当初計画と実績/予測の遅れを調査 | ana-planning-variance | viz-planning-baseline | tpl-planning-plan-actual |
| 受注・出荷への影響を追跡 | ana-planning-material, ana-planning-variance | viz-planning-order-gantt | tpl-planning-order-tracking |
| 能力超過とボトルネック候補 | ana-planning-capacity | viz-planning-load-heatmap | tpl-planning-capacity |
| 部材不足を調査 | ana-planning-material | viz-planning-inventory | tpl-planning-inventory |
| 修正計画を比較 | ana-planning-feasibility, ana-planning-scenario-risk | viz-planning-scenario | tpl-planning-scenario |
| 不確実性と納期遅延確率 | ana-planning-scenario-risk | viz-planning-delivery-risk | tpl-planning-delivery-risk |

## 2. 参考実装の役割

- frePPLe: 計画担当者のUI、供給経路、設備負荷・在庫の設計参考。Plan EditorはEnterprise/Cloud限定。製品コードや画像は持ち込まない。
- PyJobShop / OR-Tools: 有限能力、工程順序、代替設備、非稼働時間、段取りのモデリング参考。既存のGA・SimPy・最適化サービスを優先し、ソルバー追加は別の検証。
- Plotly Express timeline: 現行PoCと同じ可視化ライブラリのGantt例。まず表示専用で検証する。ガント自体の現行版互換性・Prepared出力・Lensは未検証。
- SVAR React Gantt: 依存関係の表示と編集UIの参考。OSSコアはMIT、組み込みベースライン、クリティカルパス、自動計画、資源管理等はPRO。パッケージ・版・ライセンス・出力方式を確認してから採用。
- Studio/Lens/Pair: 現行公式Skillsとスターターを使用する。通常のフィルターは画面側で処理し、AIによる追加調査と区別する。

## 3. データ契約の候補（未実装）

データ源と粒度の違いを吸収するアダプタを設計する。例として以下のキーを要求するが、既存の測定データをこの契約へ無理に変換しない。

| データ | 粒度 / 主キー候補 | 最低限の項目 |
| --- | --- | --- |
| plan_versions | 計画版ID | 基準版、作成時刻、as_of、入力ハッシュ、計算エンジン版、シナリオ、評価時点 |
| planned_operations | 計画版ID × 工程実行ID | order/lot ID、operation ID、equipment ID、開始・終了、数量・単位、資源必要量、工程順 |
| actual_events | event ID | 工程実行ID、イベント時刻、観測時刻、状態、数量、品質/停止区分 |
| resource_calendars | 資源 × 非重複時間区間 | 開始・終了、容量、稼働/休止理由、中断可否 |
| supply_allocations | 供給割当ID | 受注明細、供給ID、数量・単位、確定状態、必要時刻 |
| inventory_movements | 入出庫ID | 品目・拠点、時刻、符号付き数量・単位、確定状態、出所 |
| demand_lines | 受注明細ID | 品目・数量・単位、納期、優先度 |
| scenario_evaluations | 候補版 × 評価条件ID | 目的値、制約検証、評価対象、計算条件、実行証跡。確率評価の場合は試行数・seed・分布・依存構造・区間推定も保持 |

時刻はタイムゾーンとas_ofを明示。区間は半開区間 [start, end) を基本とし、瞬間イベントと区別する。計画・実績・予測のレイヤーを混ぜず、予測は発行時点を保持する。未完了工程は実績終了時刻を捏造しない。再作業は別の工程実行IDを持たせる。

## 4. 画面構成と検証

上部: 納期対象件数、遅延件数/時間、能力超過、欠品、基準版と候補版。中央: 設備別・オーダー別ガント切替。下部: 選択区間の明細、前後工程、材料・設備制約、差分・調査根拠。

- 設備割当と工程先行関係を確認し、容量1の設備の処理重複を拒否する。バッチ/並列設備は容量と同時処理規則を適用する。段取り・停止・材料不足・凍結済み作業・適格性を別々に確認。
- 計画差は固定基準版との比較。例: 完了差 = 実績または予測完了 − 基準版完了。納期超過 = max(0, 完了 − 納期)。未完了・予測不能は別表示し、対象集合と分母を明記。
- 能力は同じ時間・容量単位で集計。設備別負荷と可用量の区間の重なりを時間バケットに按分し、可用量ゼロを比率0で代替しない。
- 在庫は初期残＋供給−消費を同時刻処理のルールで集計。期間途中の不足と確定/提案供給を区別する。
- 候補比較は同一受注、初期状態、時点、KPI、制約。乱数比較を行う場合は比較目的に応じて共通乱数を設計し、独立試行と区間推定を明示する。分布未検証のリスク数値を実機保証にしない。
- Lensは選択した描画要素の元データID・計画版を特定してから、追加分析や変更要求に結び付ける。座標だけから対象オーダーを推定しない。

## 5. 計画変更の境界

通常閲覧は検証済みのStudio Prepared成果物。変更はlive/別の認可された編集画面で、型付き変更要求（基準版ID、対象工程ID、変更条件、理由）を作成する。計画エンジンで再計算し、制約と値を独立検証した新しい候補版を保存する。人間の承認があって初めて、別途設計された業務更新経路に進める。

既存実績・計画版・承認済みテンプレートを上書きしない。現在のPoCではここまでの計画編集・確率評価は実装していない。外部コード導入、実データ、実LLM、AWS、ERP/MES更新はこのカタログ登録の対象外。
