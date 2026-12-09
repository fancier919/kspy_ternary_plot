# ternary_chart

変換済みの `%` 単位 `(X, Y)` 座標を正三角形内にプロットし、画像として保存するためのモジュールです。

## ファイル構成

- `ternary_plot.py`: 図の作成・SVG配置・画像保存を行う本体
- `server.py`: 常駐型ローカル HTTP サーバー
- `client.py`: サーバー自動起動・描画リクエスト用クライアント（`matplotlib` 非依存）
- `gallery.py`: 複数グラフを並べて閲覧する PySide6 ギャラリーウィンドウ（行列マトリクス配置対応）
- `config_editor.py`: ライブプレビュー付きの `config.json` 設定編集 GUI アプリ
- `config.json`: マーカー、フォント、線幅、色、余白、サーバーポートなどの設定ファイル
- `__init__.py`: 公開関数のエクスポート（描画本体は遅延 import）
- `pyproject.toml`: `pip install` 用のパッケージ定義
- `sample.py`: 2連正三角形の動作確認用サンプルスクリプト
- `sample_gallery.py`: ギャラリーウィンドウの動作確認用サンプル（単体/2連・マトリクス/グリッド対応）
- `CONFIG.md`: `config.json` の全設定項目リファレンス
- `EXCEL_PASTE.md`: `pywin32` で Excel に貼り付ける手順

## インストール（別環境へ持ち込む場合）

Gist 等でファイルを持ち込んだ場合は、以下のフォルダ構成に配置してから `pip install -e .` を実行します。

```text
ternary-chart/              # 任意の親フォルダ名
├── pyproject.toml
├── README.md               # 任意
└── ternary_chart/
    ├── __init__.py
    ├── ternary_plot.py
    ├── server.py
    ├── client.py
    └── config.json
```

親フォルダ（`pyproject.toml` がある階層）でインストールを実行します。

```powershell
# 開発・編集しながら使う場合（ソースの変更が即反映）
pip install -e .

# 既存環境に matplotlib / numpy が既に入っており依存関係を触りたくない場合
pip install --no-deps -e .
```

インストール後は、どのディレクトリからでも `from ternary_chart import ...` で呼び出せます。

## 依存パッケージ

- `matplotlib`
- `numpy`
- `PySide6`（または `cairosvg`）: `add_svg_image` を使う場合のみ必要

## 座標系

正三角形の3頂点を以下の `%` 座標として扱います。

- 左下（A）: `(0.0, 0.0)`
- 右下（B）: `(100.0, 0.0)`
- 上（C）: `(50.0, 50 * sqrt(3))`（約 `86.6025`）

3成分 `(a, b, c)`（合計100%）から変換する場合の式は以下の通りです。

```python
x = b + 0.5 * c
y = c * (math.sqrt(3) / 2.0)
```

## 基本的な使い方

画面表示を行わず画像保存のみ行う場合は、`matplotlib.use("Agg")` を先に指定すると GUI バックエンドの初期化を省けます。

```python
import matplotlib
matplotlib.use("Agg")

from ternary_chart import add_svg_image, create_ternary_chart, save_ternary_chart

serieses = {
    "Series 1": {"X": [30.0, 40.0], "Y": [17.32, 17.32]},
    "Series 2": {"X": [70.0, 65.0], "Y": [17.32, 25.98]},
}

info = {
    "text": "Information\nSample: Test-01\nUnit: %",
    "fontsize": 10,
    "color": "#0F2B3C",
}

fig, ax = create_ternary_chart(
    serieses,
    info,
    vertices=("A", "B", "C"),
    vertex_descriptions={
        "A": "Component 1",
        "B": "Component 2",
        "C": "Component 3",
    },
)

# 任意の位置に SVG を配置（ファイルパスまたは SVG 文字列）
add_svg_image(
    ax,
    "path/to/icon.svg",
    position=(0.03, 0.72),
    width=0.20,
    coords="axes",
    anchor=(0.0, 1.0),
)

save_ternary_chart(fig, "output.png")
```

## 公開関数

### `create_ternary_chart(serieses, info=None, *, vertices=("A", "B", "C"), vertex_descriptions=None, legend_groups=None, svg_images=None, config_path=None, config=None)`

`(Figure, Axes)` を作成して返します。

- `serieses`: `dict[str, dict[str, list[float]]]`
  - キーが系列名、値が `{"X": [...], "Y": [...]}`。`config.json` の `series_styles` に定義した数まで対応。
- `info`: `dict[str, str | float] | None`
  - 左上テキストボックスの内容。`"text"` のほか、任意で `"fontsize"`, `"color"`, `"fontfamily"` を指定可能。
- `vertices`: `tuple[str, str, str]`
  - `(左下, 右下, 上)` の頂点ラベル文字列。
- `vertex_descriptions`: `dict[str, str] | tuple[str, str, str] | None`
  - 凡例の上に表示する頂点の説明。辞書（例: `{"A": "Component 1", ...}`）または 3 要素タプルで指定。
  - 幅に応じて凡例と端を自動揃えします（凡例の方が広ければ左端揃え、頂点説明の方が広ければ右端揃え）。
- `legend_groups`: `Sequence[Sequence[str]] | Mapping[str, Sequence[str]] | None`
  - 凡例を独立した複数ボックスに分けたい場合に指定（例: `[["Series 1", "Series 2"], ["Series 3"]]` またはタイトル付き辞書 `{"Group A": [...], "Group B": [...]}`）。2つ目の位置は `config.json` の `legend2` で調整可能（既定は1つ目の直下に自動配置）。
- `svg_images`: `list[dict] | None`
  - `add_svg_image(ax, **item)` に渡す引数の辞書リスト。
- `config_path`: `str | Path | None`
  - 別パスの JSON 設定ファイルを使う場合に指定。省略時は `ternary_chart/config.json`。
- `config`: `dict | None`
  - 読み込んだ `config.json`（ユーザー設定含む）をベースに、指定した要素だけ上書きする辞書。

### `create_double_ternary_chart(serieses_abc, serieses_cda=None, info=None, *, vertices=("A", "B", "C", "D"), vertex_descriptions=None, legend_groups=None, gap_pct=None, svg_images=None, config_path=None, config=None)`

右側 `ABC`（上向き正三角形）と左側 `CDA`（逆さ正三角形）を横並びにした2連正三角形の `(Figure, Axes)` を作成します。

- `serieses_abc`: 右側 `ABC` 用の系列辞書。`AB` 方向が `X`、`AB` から `C` への距離が `Y`（`A=(0, 0)`, `B=(100, 0)`, `C=(50, 50*sqrt(3))`）。
- `serieses_cda`: 左側 `CDA` 用の系列辞書。`ABC` と同じ標準の変換式で `(C, D, A)` の順に変換した座標（`CD` 方向が `X`、`CD` から `A` への距離が `Y`、`X ∈ [0, 100]`）をそのまま渡せます。描画時に自動で180°回転＋左シフト（`X -> 50 - X - gap_pct`, `Y -> 50*sqrt(3) - Y`）されます。
  - `serieses_abc` と `serieses_cda` で同じ系列名を使うと、同一マーカーで描かれ凡例には1回だけ表示されます。
- `info`: 左下テキストボックスの内容（`create_ternary_chart` と同じ形式）。
- `vertices`: `(A, B, C, D)` の4頂点ラベル文字列。
- `vertex_descriptions`: 凡例の上に表示する4頂点の説明（辞書または4要素タプル）。
- `legend_groups`: 凡例を独立した複数ボックスに分ける指定（リスト形式またはタイトル付き辞書形式。`create_ternary_chart` と同じ）。
- `gap_pct`: 両三角形の AC 辺の水平間隔（AB=100 に対する %）。省略時は `config.json` の `double_ternary.gap_pct`（既定 `5.0`）。
- 6辺それぞれの目盛線・ラベルの表示切替は `config.json` の `double_ternary.ticks.show_edge_marks` / `show_edge_labels` で設定できます（詳細は [CONFIG.md](CONFIG.md)）。

```python
from ternary_chart import create_double_ternary_chart, save_ternary_chart

fig, ax = create_double_ternary_chart(
    serieses_abc={"Series 1": {"X": [40.0], "Y": [17.32]}},
    serieses_cda={"Series 1": {"X": [55.0], "Y": [43.30]}},
    info={"text": "Sample: Test-01", "fontsize": 10, "color": "#0F2B3C"},
    vertices=("A", "B", "C", "D"),
    vertex_descriptions={
        "A": "Component 1",
        "B": "Component 2",
        "C": "Component 3",
        "D": "Component 4",
    },
    gap_pct=5.0,
)
save_ternary_chart(fig, "double_output.png")
```

### `add_svg_image(ax, svg, position, *, width=None, height=None, coords="axes", anchor=(0.5, 0.5), alpha=1.0, zorder=8, render_width=512)`

任意の `Axes` 上に SVG 画像を配置します。

- `svg`: `.svg` ファイルパス（`str` / `Path`）または `<svg ...>` の文字列。
- `position`: `(x, y)` の配置座標。
- `coords`: `"axes"`（図全体を `0.0〜1.0` とした比率座標）または `"data"`（`%` データ座標）。
- `width` / `height`: 表示サイズ。片方のみ指定すると SVG のアスペクト比を維持します。
- `anchor`: 画像内の基準点（`(0.0, 0.0)`=左下、`(0.0, 1.0)`=左上、`(0.5, 0.5)`=中央、`(1.0, 1.0)`=右上）。
- `render_width`: ラスタライズ時の横ピクセル数（デフォルト `512`）。

### `save_ternary_chart(fig, output_path, *, dpi=None, pad_inches=None, transparent=False, close=True)`

作成した `Figure` を画像ファイルとして保存し、保存先の `Path` を返します。

- `dpi`: 出力解像度。省略時は `fig.dpi`。
- `pad_inches`: 外側の余白（インチ）。省略時は `config.json` の `figure.pad_inches`（既定 `0.02`、`0.0` で余白なし）。
- `transparent`: 背景透過の有効化。
- `close`: 保存後に `plt.close(fig)` を呼ぶかどうか（デフォルト `True`）。

### `load_config(config_path=None)`

JSON 設定ファイルを辞書として読み込みます。`config_path` を省略した場合の探索順は以下の通りです。

1. `%USERPROFILE%\.plt_ternary\config.json`（存在する場合）
2. パッケージ同梱の `ternary_chart/config.json`

ユーザー設定やカスタム設定は同梱デフォルトに対して再帰マージされるため、変更したい項目だけ記述した部分的な JSON でも動作します。

### `init_user_config(*, overwrite=False)`

パッケージ同梱のデフォルト `config.json` を `%USERPROFILE%\.plt_ternary\config.json` にコピーしてひな形を作成します（`overwrite=False` の場合、既存ファイルは上書きしません）。

```python
from ternary_chart import init_user_config

print(init_user_config())
```

## `config.json` の主な項目

全キーの型・既定値・調整の目安は [CONFIG.md](CONFIG.md) を参照してください。
また、pywin32 で Excel に貼り付ける手順は [EXCEL_PASTE.md](EXCEL_PASTE.md) を参照してください。

| セクション | 主な設定項目 |
| :--- | :--- |
| `font` | `family`（フォント候補。未インストール名は自動除外） |
| `figure` | `figsize`, `dpi`, `pad_inches`（外側フチ余白）, `facecolor`, `xlim`, `ylim`, `outer_border.enabled` |
| `triangle` | `edge_color`, `edge_linewidth` |
| `grid` | `steps`（既定: 10%刻み）, `color`, `linewidth`, `linestyle`, `alpha` |
| `ticks` | `steps`（既定: 20%刻み）, `show_marks`, `mark_length`, `label_offset`, `fontsize`, `color` |
| `vertices` | `fontsize`, `fontweight`, `color`, `offset_left`, `offset_right`, `offset_top` |
| `info_box` | `x`, `y`, `fontsize`, `color`, `facecolor`, `edgecolor`, `linewidth`, `pad` |
| `vertex_box` | `x`, `y`, `fontsize`, `color`, `frameon`, `gap`（凡例との縦間隔） |
| `legend` | `loc`, `bbox_to_anchor`, `fontsize`, `frameon`, `fancybox`, `edgecolor`, `linewidth`, `handlelength`, `handletextpad` |
| `series_styles` | 各系列の `marker`, `markersize`, `facecolor`, `edgecolor`, `edgewidth`, `alpha`（要素を増やせば系列数上限を拡張可） |
| `double_ternary` | 2連正三角形用の `gap_pct`, `figure`, `ticks.show_edge_marks`, `ticks.show_edge_labels`, `info_box`, `vertex_box`, `legend` |

## 動作確認

リポジトリ直下で以下を実行すると、サンプル画像 `double_preview.png` が生成されます。

```powershell
python sample.py
```

## サーバーモード（常駐型・自動起動対応）

毎回 Python で `matplotlib` / `PySide6` をロードするオーバーヘッドを避けるため、ローカル HTTP サーバー経由で描画できます（標準ライブラリのみで動作）。

### Python からの利用（自動起動あり・推奨）

`render_via_server` を呼ぶと、サーバーが未起動の場合はバックグラウンドで自動起動・待機してから描画します。2回目以降は常駐サーバーへ直接リクエストするため高速です（`client.py` 自体は `matplotlib` を読み込まないため起動も軽量です）。

```python
from ternary_chart import render_via_server, stop_server

# 単体図
saved_path = render_via_server(
    serieses,
    info,
    output_path="output.svg",
    vertices=("A", "B", "C"),
    vertex_descriptions={
        "A": "Component 1",
        "B": "Component 2",
        "C": "Component 3",
    },
    # port は省略時 config.json の server.port (既定 8765) を使用
)

# 2連図（serieses_cda を渡すだけで自動切替）
saved_double = render_via_server(
    serieses_abc,
    info,
    serieses_cda=serieses_cda,
    output_path="double_output.svg",
    vertices=("A", "B", "C", "D"),
    vertex_descriptions={
        "A": "Component 1",
        "B": "Component 2",
        "C": "Component 3",
        "D": "Component 4",
    },
    gap_pct=5.0,
)

# サーバーを終了したい場合
# stop_server()
```

### 手動起動

```powershell
python -m ternary_chart.server
# ポートを上書きする場合
python -m ternary_chart.server --port 9000
# pip install 済みの場合
ternary-chart-server --port 9000
```

`--host` / `--port` 省略時は `config.json`（`%USERPROFILE%\.plt_ternary\config.json` 優先）の `server` 設定を使います。グラフ内への SVG 配置を使わない場合は `--no-preload-qt` を付けると起動が速くなります。

### エンドポイント

- `GET /health`: 稼働確認（`{"status": "ok"}`）
- `POST /render`: JSON を受け取ってグラフを作成
  - `output_path` を指定すると指定パスへ保存し、`{"status": "ok", "output_path": "..."}` を返す
  - `output_path` を省略すると画像バイナリ（`format`: `"png"` または `"svg"`）を直接返す
- `POST /shutdown`: サーバーを安全に終了

### リクエスト例（PowerShell）

```powershell
$body = @{
    serieses = @{
        "Series 1" = @{ X = @(30.0, 40.0); Y = @(17.32, 17.32) }
    }
    info = @{ text = "Sample-01"; fontsize = 10; color = "#0F2B3C" }
    vertices = @("A", "B", "C")
    vertex_descriptions = @{ A = "Component 1"; B = "Component 2"; C = "Component 3" }
    output_path = "C:\temp\chart.svg"
} | ConvertTo-Json -Depth 5

Invoke-RestMethod -Uri "http://127.0.0.1:8765/render" `
    -Method Post -ContentType "application/json; charset=utf-8" -Body $body
```

## ギャラリーウィンドウ（複数グラフの並列・マトリクス閲覧）

`PySide6` 環境では、`ternary_chart.gallery.TernaryGalleryWindow` を使って複数グラフを別ウィンドウに並べて閲覧できます（`row` / `col` を指定すると欠番を空セルとして保持した行列マトリクス配置、省略すると折り返しグリッド配置になります）。

```python
from ternary_chart.gallery import TernaryGalleryWindow

charts = {
    "A-1": {"serieses": serieses_a1, "info": {"text": "A-1"}, "row": "A", "col": "1"},
    "A-3": {"serieses": serieses_a3, "info": {"text": "A-3"}, "row": "A", "col": "3"},
    "B-1": {"serieses": serieses_b1, "info": {"text": "B-1"}, "row": "B", "col": "1"},
    "B-2": {"serieses": serieses_b2, "info": {"text": "B-2"}, "row": "B", "col": "2"},
    "C-3": {"serieses": serieses_c3, "info": {"text": "C-3"}, "row": "C", "col": "3"},
}

# 既存 PySide6 アプリ内（GC で消えないよう参照を保持する）
win = TernaryGalleryWindow(
    charts,
    row_order=["A", "B", "C"],
    col_order=["1", "2", "3"],
    parent=self,
)
self._gallery_windows.append(win)
win.destroyed.connect(
    lambda _=None, w=win: self._gallery_windows.remove(w)
    if w in self._gallery_windows
    else None
)
win.show()
```

- 各グラフの辞書には `create_ternary_chart`（`serieses`）または `create_double_ternary_chart`（`serieses_abc`, `serieses_cda`）の引数をそのまま渡せます。
- マトリクスモードではツールバーから行ラベルの「折り返し / 90°回転」や「空セルを詰める」を切り替えられます。
- 各カードのチェックボックスで複数選択し、一括保存（SVG/PNG）、通常クリップボードコピー（PNG）、起動中の Excel を媒介したベクター SVG クリップボードコピー（ブックの保存済み状態を維持）が可能です。
- ツールバーの「全体を保存 / 全体をコピー」で、ギャラリーの見た目そのままを1枚の PNG 画像として出力・コピーできます。
- カードをクリックするとズーム・パン対応の詳細ウィンドウ（初期表示はウィンドウサイズにフィット、初期サイズは `config.json` の `gallery.detail_window_size` で変更可能）が開きます。
- PySide6 アプリ内では起動時に `matplotlib.use("Agg")` を設定しておくと、バックエンド競合を防げます（動作例は `sample_gallery.py` を参照）。

## 設定エディタ（GUI）

`config.json`（既定の保存先：`%USERPROFILE%\.plt_ternary\config.json`）をライブプレビュー付きで編集する専用アプリを起動できます。

```powershell
python -m ternary_chart.config_editor
# pip install 済みの場合
ternary-chart-config
```


