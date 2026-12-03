# Excel への貼り付け手順（pywin32）

`ternary_chart`（`pip install -e .` 済み）と `pywin32` を使って、Excel の指定ブック・指定シート・指定 Range にグラフ（SVG / PNG）を貼り付ける手順です。

## 前提

- `ternary_chart` がインストール済みであること（`pip install -e .` 等）
- `pywin32` がインストール済みであること（`pip install pywin32`）
- SVG をそのまま貼る場合は Excel 2019 / Microsoft 365 以降

## 仕組み

Excel の `Shapes.AddPicture` はファイルパスのみ受け取る仕様のため、`tempfile.TemporaryDirectory()` に一時ファイル（`.svg` または `.png`）を出力して埋め込み貼り付けし、`with` ブロック終了時に一時ファイルを自動削除します。

`render_via_server` を使うと、初回のみバックグラウンドで常駐サーバーが自動起動し、2回目以降は常駐サーバー経由で高速に描画されます。

## 最短コード（開いているブックへ貼り付け）

```python
import tempfile
from pathlib import Path

import win32com.client
from ternary_chart import render_via_server

# 1. データ準備（%変換済みの X, Y）
serieses = {
    "Series 1": {"X": [30.0, 40.0], "Y": [17.32, 17.32]},
    "Series 2": {"X": [70.0, 65.0], "Y": [17.32, 25.98]},
}
info = {"text": "Sample: Test-01\nUnit: %", "fontsize": 10, "color": "#0F2B3C"}

# 2. 常駐サーバー経由で一時 SVG 出力 → Excel の指定 Range に貼り付け
with tempfile.TemporaryDirectory() as tmpdir:
    svg_path = Path(tmpdir) / "chart.svg"
    render_via_server(
        serieses,
        info,
        output_path=svg_path,
        vertices=("A", "B", "C"),
        vertex_descriptions={
            "A": "Component 1",
            "B": "Component 2",
            "C": "Component 3",
        },
    )

    excel = win32com.client.GetActiveObject("Excel.Application")
    wb = excel.Workbooks("book.xlsx")
    ws = wb.Worksheets("Sheet1")
    rng = ws.Range("B2:G20")

    shape = ws.Shapes.AddPicture(
        Filename=str(svg_path),
        LinkToFile=False,
        SaveWithDocument=True,
        Left=rng.Left,
        Top=rng.Top,
        Width=-1,
        Height=-1,
    )
    shape.LockAspectRatio = True
    shape.Width *= min(rng.Width / shape.Width, rng.Height / shape.Height)
    shape.Placement = 2
```

## よく使うアレンジ

### 1. ブックをファイルパスから開いて保存する場合

`GetActiveObject` の部分を以下に差し替えます。

```python
excel = win32com.client.Dispatch("Excel.Application")
wb = excel.Workbooks.Open(r"C:\path\to\book.xlsx")
# ... 貼り付け処理 ...
wb.Save()
```

### 2. 再実行時に既存の画像を差し替える場合

貼り付け時に `shape.Name` を付けておき、貼り付け前に同名の Shape を削除します。

```python
shape_name = "ternary_chart_1"
for shp in list(ws.Shapes):
    if shp.Name == shape_name:
        shp.Delete()

# AddPicture 後に名前を付与
shape.Name = shape_name
```

### 3. PNG で貼る場合（Excel 上での SVG 表示崩れ回避）

出力拡張子を `.png` にし、`dpi` を指定するだけです。

```python
img_path = Path(tmpdir) / "chart.png"
render_via_server(serieses, info, output_path=img_path, dpi=300)
```

### 4. `shape.Placement` の値

| 値 | 挙動 |
| :--- | :--- |
| `1` | セルに合わせて移動し、サイズも変更する |
| `2` | セルに合わせて移動するが、サイズは変更しない（グラフ向け） |
| `3` | セルに合わせて移動もサイズ変更もしない |
