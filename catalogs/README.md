# Factory AI Studio Reference & Design Catalog

2026-12-19 に公開資料を再確認した設計資産。既存のPoCコードや公式Starterを置き換えない。カタログは読み取り専用の選択・設計支援であり、プラグイン登録や実行許可ではない。

| カタログ | 役割 | 件数 |
| --- | --- | ---: |
| [references](references/index.json) | 外部作例・企業事例・教材 | 33 |
| [analysis](analysis/index.json) | 既存分析と今後の候補 | 17 |
| [visualization](visualization/index.json) | 可視化・操作パターン | 16 |
| [templates](templates/index.json) | 画面構成案と既存Notebook参照 | 14 |
| [skills](skills/index.json) | 公式・独自の手順参照 | 15 |

## 選び方

1. 課題と利用可能なデータ（粒度・キー・単位・期間・権限）を明らかにする。
2. Reference Catalogの優先度S/Aを中心に参考にできる部分を探す。優先度は製造用途への適合性に関する設計上の評価であり、性能の順位ではない。
3. Analysis/Visualization Catalogで適用条件・制約を確認し、既存の検証済み部品を優先する。
4. Template/Skill Catalogで画面構成と公式・独自手順を選ぶ。候補は設計案として扱う。
5. 実行する場合は別途ライセンス、依存バージョン、データ契約、権限、セキュリティ、live/Preparedの対応を検証する。
6. 検証済み成果物のみ既存Template Libraryへ登録し、実行には対象版の明示的な承認が必要。

## 代表的な参照ルート

| 目的 | 参考事例 | 分析 | 可視化 | テンプレート |
| --- | --- | --- | --- | --- |
| なぜ工程が遅延したか | ref-exasol-process, ref-case-dnb | ana-process-mining, ana-lag | viz-process-graph | tpl-process |
| 設備異常の深掘り | ref-studio-occupancy, ref-case-dnb, ref-pyrca | ana-shortfall, ana-pca, ana-causal | viz-linked-brush, viz-multivariate | tpl-investigation |
| 品番構成の影響 | ref-gallery-simpson | ana-quality | viz-quality-trend | tpl-quality |
| 改善条件の評価 | ref-studio-optimization, ref-case-mikmak | ana-simulation, ana-optimizer-review | viz-scenario-controls | tpl-experiment |
| AI分析の品質レビュー | ref-case-acto, ref-studio-occupancy | ana-benchmark | viz-human-review, viz-threshold-review | tpl-benchmark |

## 生産計画・スケジューリング

[Production Planning & Scheduling設計ガイド](planning.md) で7種類の画面パターン、必要データ、計画・実績・予測の区別、制約検証と承認の境界を整理。

## ローカル検索

```bash
uv run --no-sync python -m scripts.reference_catalog validate
uv run --no-sync python -m scripts.reference_catalog search --query "遅延" --catalog all
uv run --no-sync python -m scripts.reference_catalog search --query "異常検知" --catalog visualization
uv run --no-sync python -m scripts.reference_catalog show ref-studio-occupancy
uv run --no-sync python -m scripts.reference_catalog search --query "生産計画" --catalog all --limit 100
uv run --no-sync python -m scripts.reference_catalog search --query "ガントチャート" --catalog references
```

全件をプロンプトに入れる必要はない。必要なIDだけshowで取得する。検索は単純な文字列一致であり、LLM・ベクトル検索・ネットワークは使わない。

## 状態と境界

- reference_only: 公開資料の説明や掲載リンクを確認。外部コードの実行・互換性未検証。確認範囲は各source_scope。
- proposal: 今後の設計候補。未実装。
- local_synthetic_tested / local_mock / experimental: 既存PoCの検証実績・モック・実験。実環境検証は別途必要。
- local_guidance / official_guidance: 手順の参照。Claude実行時の自動ロードを示さない。
- 全件execution_allowed=false。実行可否は既存の型付きカタログ・承認機構が独立して判断する。
- リポジトリのライセンス表記は記録するが、個別コード・データ・素材・依存の再利用許可を保証しない。コード・画像・データを転載していない。
- 取得不能な2件は references/pending.json に保留。通常検索・推薦対象外。リンク先は将来変わるため、採用前に一次情報を再確認する。
- 現行Claude SDKの設定は変更していない。カタログの自動選択・実行連携、外部ライブラリ導入、AWS展開は今回の対象外。

## 参考リスト

- **Building Occupancy** — [参照先](https://marimo-team.github.io/marimo-studio/examples/occupancy)（S、official_studio）
- **Rio 2016 Athletes** — [参照先](https://marimo-team.github.io/marimo-studio/examples/)（A、official_studio）
- **Earthquake Watch** — [参照先](https://marimo-team.github.io/marimo-studio/examples/earthquakes)（A、official_studio）
- **Quadratic programs** — [参照先](https://marimo-team.github.io/marimo-studio/what-is-studio)（S、official_studio）
- **Altair Reactive Plots** — [参照先](https://github.com/marimo-team/gallery-examples/blob/main/notebooks/library/altair-demo.py)（S、official_gallery）
- **Fashion MNIST Parallel Coordinates** — [参照先](https://github.com/marimo-team/gallery-examples/blob/main/notebooks/wigglystuff/fashion-mnist-parallel-coords.py)（A、official_gallery）
- **Visualizing Embeddings** — [参照先](https://github.com/marimo-team/gallery-examples/blob/main/notebooks/algorithms/visualizing-embeddings.py)（A、official_gallery）
- **Nested Clusters with EVoC** — [参照先](https://github.com/koaning/notebooks/blob/main/evoc-fashion.py)（B、official_gallery）
- **Signal Decomposition** — [参照先](https://github.com/marimo-team/gallery-examples/blob/main/notebooks/education/signal_decomposition.py)（A、official_gallery）
- **Simpson's Paradox with PyMC** — [参照先](https://github.com/marimo-team/gallery-examples/blob/main/notebooks/analysis/simpsons-paradox.py)（S、official_gallery）
- **Portfolio Calculator** — [参照先](https://github.com/marimo-team/gallery-examples/blob/main/notebooks/dashboard/portfolio.py)（A、official_gallery）
- **Evolutionary Strategies** — [参照先](https://github.com/marimo-team/gallery-examples/blob/main/notebooks/algorithms/evolutionary-strategies.py)（B、official_gallery）
- **EdgeDraw** — [参照先](https://github.com/marimo-team/gallery-examples/blob/main/notebooks/wigglystuff/edgedraw.py)（A、official_gallery）
- **ODE Solver** — [参照先](https://github.com/marimo-team/gallery-examples/blob/main/notebooks/math/ode-solver.py)（B、official_gallery）
- **SQL Interpolation** — [参照先](https://github.com/marimo-team/gallery-examples/blob/main/notebooks/sql/interpolate.py)（A、official_gallery）
- **Exasol Process Mining Demonstrator** — [参照先](https://github.com/exasol-labs/exasol-labs-ai-process-mining)（S、public_implementation）
- **DNB Cyber Defense Center** — [参照先](https://marimo.io/blog/case-study-dnb)（S、case_study）
- **Vodacom Operational Intelligence** — [参照先](https://marimo.io/blog/case-study-vodacom)（S、case_study）
- **MIKMAK Experiment Review** — [参照先](https://molab.marimo.io/blog/case-study-hackathons)（S、case_study）
- **Acto Result Review / Task Studio** — [参照先](https://molab.marimo.io/blog/case-study-acto)（S、case_study）
- **Yohou Time Series Examples** — [参照先](https://yohou.readthedocs.io/en/latest/pages/examples/)（A、public_examples）
- **Salesforce PyRCA** — [参照先](https://github.com/salesforce/PyRCA)（S、public_library）
- **DoWhy Root Cause, Anomaly, and Distribution Change** — [参照先](https://p-shekhar.github.io/notebooks/tutorials/dowhy/13_root_cause_anomaly_and_distribution_change.html)（A、public_tutorial）

### Production Planning & Scheduling references

- **frePPLe Production Plan Editor** — [参照先](https://frepple.com/docs/current/user-interface/plan-analysis/plan-editor.html)（S、official_documentation）
- **frePPLe Demand Gantt** — [参照先](https://frepple.com/docs/current/user-interface/plan-analysis/demand-gantt-report.html)（S、official_documentation）
- **frePPLe Resource Report** — [参照先](https://frepple.com/docs/current/user-interface/plan-analysis/resource-report.html)（S、official_documentation）
- **frePPLe Inventory Report** — [参照先](https://frepple.com/docs/current/user-interface/plan-analysis/inventory-report.html)（S、official_documentation）
- **PyJobShop Flexible Job Shop** — [参照先](https://pyjobshop.org/stable/examples/flexible_job_shop.html)（S、public_examples）
- **PyJobShop Resource Breaks** — [参照先](https://pyjobshop.org/stable/examples/breaks.html)（A、public_examples）
- **PyJobShop Quick Examples / Setup** — [参照先](https://pyjobshop.org/stable/examples/quick_examples.html)（A、public_examples）
- **Google OR-Tools Job Shop** — [参照先](https://developers.google.com/optimization/scheduling/job_shop?hl=en)（S、public_tutorial）
- **Plotly Express Timeline** — [参照先](https://plotly.com/python/gantt/)（S、public_tutorial）
- **SVAR React Gantt** — [参照先](https://docs.svar.dev/react/gantt/overview/)（A、official_documentation）
