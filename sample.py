import math
from ternary_chart import create_double_ternary_chart, save_ternary_chart

SQRT3_HALF = math.sqrt(3.0) / 2.0

def to_xy(v1: float, v2: float, v3: float) -> tuple[float, float]:
    t = v1 + v2 + v3
    return (100 * v2 / t + 50 * v3 / t, 100 * v3 / t * SQRT3_HALF)

serieses_abc = {
    "Series 1": {"X": [to_xy(50, 30, 20)[0]], "Y": [to_xy(50, 30, 20)[1]]},
    "Series 2": {"X": [to_xy(20, 50, 30)[0]], "Y": [to_xy(20, 50, 30)[1]]},
}
# ACD uses the same to_xy(C, D, A) conversion; rotated & shifted inside the function
serieses_acd = {
    "Series 1": {"X": [to_xy(20, 30, 50)[0]], "Y": [to_xy(20, 30, 50)[1]]},
    "Series 2": {"X": [to_xy(30, 50, 20)[0]], "Y": [to_xy(30, 50, 20)[1]]},
}
info: dict[str, str | float] = {
    "text": "Information\nSample: Test-01\nUnit: %",
    "fontsize": 10,
    "color": "#0F2B3C",
}

fig, ax = create_double_ternary_chart(
    serieses_abc,
    serieses_acd,
    info,
    vertices=("A", "B", "C", "D"),
    vertex_descriptions={
        "A": "Component 1",
        "B": "Component 2",
        "C": "Component 3",
        "D": "Component 4",
    },
)
save_ternary_chart(fig, "double_preview.png")