# 設定ファイルリファレンス（`config.json`）

`ternary_chart` の見た目やサーバー設定は JSON ファイルで管理します。

## 読み込み優先順位とマージ仕様

設定は以下の3階層で順に上書き（ディープマージ）されます。下にあるものほど優先されます。

1. パッケージ同梱の `ternary_chart/config.json`（ベース）
2. `%USERPROFILE%\.plt_ternary\config.json`（存在する場合）または引数 `config_path` で指定した JSON
3. 関数呼び出し時の引数 `config`（辞書）

辞書（オブジェクト）は再帰的にマージされるため、変更したい項目だけ記述した部分的な JSON でも動作します。リスト（`series_styles` や `steps` など）は指定した配列で丸ごと置換されます。

初回のユーザー設定ファイル作成：

```powershell
python -c "from ternary_chart import init_user_config; print(init_user_config())"
```

---

## セクション別リファレンス

### `server`（常駐サーバー・クライアント共通設定）

| キー | 型 | 既定値 | 説明 |
| :--- | :--- | :--- | :--- |
| `host` | `str` | `"127.0.0.1"` | サーバーのバインド先・接続先ホスト |
| `port` | `int` | `8765` | サーバーの待ち受け・接続先ポート番号 |
| `startup_timeout` | `float` | `15.0` | クライアント自動起動時の起動待機タイムアウト（秒） |
| `request_timeout` | `float` | `30.0` | `/render` リクエストのタイムアウト（秒） |
| `preload_qt` | `bool` | `true` | サーバー起動時に `PySide6`（SVG描画用）を事前ロードするか |

---

### `font`（フォント設定）

| キー | 型 | 既定値 | 説明 |
| :--- | :--- | :--- | :--- |
| `family` | `str \| list[str]` | `["BIZ UDGothic", "Meiryo", "sans-serif"]` | 使用するフォントファミリー名（優先順の配列も可）。システムに未インストールの名前は自動で除外される |

---

### `figure`（図全体・余白・外枠）

| キー | 型 | 既定値 | 説明 |
| :--- | :--- | :--- | :--- |
| `figsize` | `[float, float]` | `[6.5, 6.0]` | 図の基準サイズ `[幅, 高さ]`（インチ）。大きくすると文字・マーカーが相対的に小さくなる |
| `dpi` | `int` | `150` | 図の基準解像度（PNG 出力時の既定 DPI） |
| `pad_inches` | `float` | `0.02` | 保存時（`bbox_inches="tight"`）の外側フチ余白（インチ）。`0.0` で余白なし |
| `facecolor` | `str` | `"#FFFFFF"` | 図と Axes の背景色 |
| `xlim` | `[float, float]` | `[-14.0, 114.0]` | X 軸の表示範囲（% 単位）。狭めると三角形の周囲余白が減る |
| `ylim` | `[float, float]` | `[-12.0, 98.0]` | Y 軸の表示範囲（% 単位）。三角形の高さは `0`〜`86.60` |
| `outer_border.enabled` | `bool` | `true` | 図全体を囲む矩形の外枠線を表示するか |
| `outer_border.color` | `str` | `"#0F2B3C"` | 外枠線の色 |
| `outer_border.linewidth` | `float` | `1.2` | 外枠線の太さ（pt） |

---

### `triangle`（正三角形の外辺）

| キー | 型 | 既定値 | 説明 |
| :--- | :--- | :--- | :--- |
| `edge_color` | `str` | `"#0F2B3C"` | 正三角形の辺の色 |
| `edge_linewidth` | `float` | `1.5` | 正三角形の辺の太さ（pt） |

---

### `plot`（プロット点のラスタライズ制御・SVG 出力向け）

| キー | 型 | 既定値 | 説明 |
| :--- | :--- | :--- | :--- |
| `rasterize_mode` | `str` | `"auto"` | `"auto"`（しきい値以上で点のみラスタ化）、`"always"`（常に点のみラスタ化）、`"never"`（常に全ベクター）の3択 |
| `rasterize_threshold` | `int` | `500` | `rasterize_mode` が `"auto"` のとき、全系列の合計点数がこの値以上で点のみラスタ化する |

---

### `grid`（内部グリッド線）

| キー | 型 | 既定値 | 説明 |
| :--- | :--- | :--- | :--- |
| `steps` | `list[int \| float]` | `[10, 20, ..., 90]` | グリッド線を引く % 位置のリスト（3方向共通） |
| `color` | `str` | `"#666666"` | グリッド線の色 |
| `linewidth` | `float` | `0.8` | グリッド線の太さ（pt） |
| `linestyle` | `str` | `"--"` | 線種（`"-"`, `"--"`, `":"`, `"-."` 等） |
| `alpha` | `float` | `0.8` | 不透明度（`0.0`〜`1.0`） |

---

### `ticks`（目盛線と目盛ラベル）

| キー | 型 | 既定値 | 説明 |
| :--- | :--- | :--- | :--- |
| `steps` | `list[int \| float]` | `[20, 40, 60, 80]` | 目盛線・ラベルを置く % 位置のリスト |
| `show_marks` | `bool` | `true` | 外側に突き出す目盛線（ひげ）を表示するか |
| `mark_length` | `float` | `2.0` | 目盛線の長さ（% データ単位） |
| `mark_color` | `str` | `"#0F2B3C"` | 目盛線の色 |
| `mark_linewidth` | `float` | `1.0` | 目盛線の太さ（pt） |
| `label_offset` | `float` | `4.2` | 目盛線先端から数値ラベル中心までの距離（% データ単位） |
| `fontsize` | `float` | `10` | 目盛数値のフォントサイズ（pt） |
| `color` | `str` | `"#111111"` | 目盛数値の色 |

---

### `vertices`（頂点ラベル A, B, C[, D]）

| キー | 型 | 既定値 | 説明 |
| :--- | :--- | :--- | :--- |
| `fontsize` | `float` | `13` | 頂点ラベルのフォントサイズ（pt） |
| `fontweight` | `str` | `"normal"` | 文字の太さ（`"normal"`, `"bold"` 等） |
| `color` | `str` | `"#111111"` | 頂点ラベルの色 |
| `offset_left` | `float` | `5.0` | 左側頂点（単体図の A / 2連図の D）の左オフセット（% 単位） |
| `offset_right` | `float` | `5.0` | 右側頂点（B）の右オフセット（% 単位） |
| `offset_top` | `float` | `4.5` | 上側頂点（C）の上オフセット（% 単位） |
| `offset_bottom` | `float` | `4.5` | 下側頂点（2連図の A）の下オフセット（% 単位） |

---

### `info_box`（情報テキストボックス）

| キー | 型 | 既定値 | 説明 |
| :--- | :--- | :--- | :--- |
| `x` | `float` | `0.03` | 配置 X 座標（Axes 比率 `0.0`〜`1.0`） |
| `y` | `float` | `0.96` | 配置 Y 座標（Axes 比率 `0.0`〜`1.0`） |
| `ha` | `str` | `"left"` | 水平基準揃え（`"left"`, `"center"`, `"right"`） |
| `va` | `str` | `"top"` | 垂直基準揃え（`"top"`, `"center"`, `"bottom"`） |
| `fontsize` | `float` | `10` | 既定フォントサイズ（引数 `info["fontsize"]` が優先） |
| `color` | `str` | `"#111111"` | 既定文字色（引数 `info["color"]` が優先） |
| `facecolor` | `str` | `"#FFFFFF"` | ボックス背景色 |
| `edgecolor` | `str` | `"#0F2B3C"` | ボックス枠線色 |
| `linewidth` | `float` | `1.0` | ボックス枠線の太さ（pt） |
| `pad` | `float` | `0.6` | テキスト周囲の内側余白（`boxstyle="square,pad=..."`） |

---

### `vertex_box`（凡例上の頂点説明ボックス）

| キー | 型 | 既定値 | 説明 |
| :--- | :--- | :--- | :--- |
| `x` | `float` | `0.97` | 仮配置 X 座標（Axes 比率。凡例がある場合は幅比較で自動調整される） |
| `y` | `float` | `0.96` | 上端 Y 座標（Axes 比率 `0.0`〜`1.0`） |
| `fontsize` | `float` | `9.5` | フォントサイズ（pt） |
| `color` | `str` | `"#111111"` | 文字色 |
| `frameon` | `bool` | `false` | 枠線を表示するか |
| `facecolor` | `str` | `"#FFFFFF"` | 枠あり時の背景色 |
| `edgecolor` | `str` | `"#0F2B3C"` | 枠あり時の枠線色 |
| `linewidth` | `float` | `1.0` | 枠あり時の枠線太さ（pt） |
| `pad` | `float` | `0.5` | 枠あり時の内側余白 |
| `gap` | `float` | `0.03` | 直下に配置される凡例との縦間隔（Axes 比率） |

---

### `legend`（凡例）

| キー | 型 | 既定値 | 説明 |
| :--- | :--- | :--- | :--- |
| `loc` | `str` | `"upper right"` | 凡例のアンカー位置（matplotlib の `loc` 指定） |
| `bbox_to_anchor` | `[float, float]` | `[0.97, 0.96]` | 基準座標（Axes 比率）。`vertex_descriptions` 指定時は Y 座標のみ自動調整 |
| `fontsize` | `float` | `9.5` | 凡例文字のフォントサイズ（pt） |
| `title` | `str \| null` | `null` | 凡例タイトル（`null` で非表示） |
| `frameon` | `bool` | `true` | 凡例の枠線を表示するか |
| `fancybox` | `bool` | `false` | 枠の角丸（`false` で直角） |
| `facecolor` | `str` | `"#FFFFFF"` | 背景色 |
| `edgecolor` | `str` | `"#0F2B3C"` | 枠線色 |
| `framealpha` | `float` | `1.0` | 背景の不透明度（`0.0`〜`1.0`） |
| `linewidth` | `float` | `1.0` | 枠線の太さ（pt） |
| `borderpad` | `float` | `0.6` | 凡例枠の内側余白（文字サイズ比） |
| `handlelength` | `float` | `0.8` | マーカー領域の幅（文字サイズ比）。小さくすると左余白が詰まる |
| `handletextpad` | `float` | `0.4` | マーカーと系列名の間隔（文字サイズ比） |

---

### `legend2`（2つ目の凡例ボックス設定・`legend_groups` 使用時）

`legend_groups` で凡例を 2 つ以上に分けたときの、2 つ目以降の凡例ボックス用設定です。未指定項目は `legend` の設定をそのまま継承します。

| キー | 型 | 既定値 | 説明 |
| :--- | :--- | :--- | :--- |
| `loc` | `str` | `"upper right"` | 2つ目の凡例のアンカー位置 |
| `bbox_to_anchor` | `[float, float] \| null` | `null` | `null` の場合は 1 つ目の凡例の直下に自動配置。`[x, y]` 指定で任意の位置に配置可能 |
| `gap` | `float` | `0.03` | `bbox_to_anchor` が `null` のときの、1 つ目の凡例との縦間隔（Axes 比率） |

---

### `gallery`（ギャラリーウィンドウ設定）

| キー | 型 | 既定値 | 説明 |
| :--- | :--- | :--- | :--- |
| `detail_window_size` | `[int, int]` | `[900, 740]` | カードクリック時に開く詳細ウィンドウの初期サイズ `[幅, 高さ]`（px） |
| `detail_dpi` | `int` | `240` | 詳細ウィンドウ表示・単体 PNG コピー時の描画解像度（DPI） |

---

### `series_styles`（系列ごとのマーカースタイル配列）

プロットした系列の順番（1番目、2番目、…）に対応するオブジェクト配列です。要素を増やせば何系列でも描画できます。

| キー | 型 | 例 | 説明 |
| :--- | :--- | :--- | :--- |
| `marker` | `str` | `"o"`, `"s"`, `"^"`, `"D"`, `"v"` | matplotlib のマーカー文字 |
| `markersize` | `float` | `6.5` | マーカーサイズ（pt） |
| `facecolor` | `str` | `"#1F77B4"` | 塗りつぶし色（`"none"` で白抜き） |
| `edgecolor` | `str` | `"#1F77B4"` | マーカー枠線色 |
| `edgewidth` | `float` | `1.0` | マーカー枠線の太さ（pt） |
| `alpha` | `float` | `0.9` | 不透明度（`0.0`〜`1.0`） |

---

### `double_ternary`（2連正三角形 `create_double_ternary_chart` 専用の上書き設定）

`create_double_ternary_chart` 呼び出し時のみ、共通セクション（`figure`, `vertices`, `ticks`, `info_box`, `vertex_box`, `legend`）の上に以下の設定が追加マージされます。

| キー | 型 | 既定値 | 説明 |
| :--- | :--- | :--- | :--- |
| `gap_pct` | `float` | `5.0` | 両三角形の AC 辺の水平間隔（AB=100 に対する %）。引数 `gap_pct` が優先 |
| `figure.figsize` | `[float, float]` | `[9.5, 5.8]` | 2連図用の基準サイズ（インチ） |
| `figure.xlim` | `[float, float]` | `[-68.0, 114.0]` | 2連図用の X 範囲 |
| `figure.ylim` | `[float, float]` | `[-12.0, 98.0]` | 2連図用の Y 範囲 |
| `vertices.offset_*` | `float` | `4.5` / `5.0` | 4頂点（A=下, B=右, C=上, D=左）のオフセット |
| `ticks.show_edge_marks` | `dict[str, bool]` | `ab,bc,ca,cd,da: true`, `ac: false` | 6辺それぞれの目盛線（ひげ）の表示 ON/OFF |
| `ticks.show_edge_labels` | `dict[str, bool]` | `ab,bc,cd,da: true`, `ca,ac: false` | 6辺それぞれの目盛数値ラベルの表示 ON/OFF |
| `info_box` | `dict` | `x=0.02, y=0.04, ha="left", va="bottom"` | 左下配置用の情報ボックス座標・揃え |
| `vertex_box` | `dict` | `x=0.98, y=0.96` | 右上配置用の頂点説明座標 |
| `legend` | `dict` | `bbox_to_anchor=[0.98, 0.96]` | 右上配置用の凡例基準座標 |

#### 6辺のキー対応

- 右側 `ABC`：`ab`（底辺・B値）、`bc`（右辺・C値）、`ca`（内側左辺・A値）
- 左側 `ACD`：`cd`（上辺・D値）、`da`（左辺・A値）、`ac`（内側右辺・C値）

---

## 部分上書きの例

`%USERPROFILE%\.plt_ternary\config.json` や引数 `config` には、変更したい項目だけ書けます。

```json
{
  "figure": {
    "pad_inches": 0.0,
    "xlim": [-9.0, 109.0],
    "ylim": [-9.0, 96.0],
    "outer_border": {
      "enabled": false
    }
  },
  "double_ternary": {
    "gap_pct": 8.0,
    "ticks": {
      "show_edge_marks": { "ca": false, "ac": false },
      "show_edge_labels": { "ca": false, "ac": false }
    }
  }
}
```
