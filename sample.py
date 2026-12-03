import math
from ternary_chart import create_double_ternary_chart, save_ternary_chart

SQRT3_HALF = math.sqrt(3.0) / 2.0

def abc_to_xy(a, b, c):
    t = a + b + c
    return (100 * b / t + 50 * c / t, 100 * c / t * SQRT3_HALF)

def acd_to_xy(a, c, d):
    t = a + c + d
    return (50 * (c - d) / t, 100 * (c + d) / t * SQRT3_HALF)

serieses_abc = {
    "Series 1": {"X": [abc_to_xy(50, 30, 20)[0]], "Y": [abc_to_xy(50, 30, 20)[1]]},
    "Series 2": {"X": [abc_to_xy(20, 50, 30)[0]], "Y": [abc_to_xy(20, 50, 30)[1]]},
}
serieses_acd = {
    "Series 1": {"X": [acd_to_xy(50, 20, 30)[0]], "Y": [acd_to_xy(50, 20, 30)[1]]},
    "Series 2": {"X": [acd_to_xy(20, 30, 50)[0]], "Y": [acd_to_xy(20, 30, 50)[1]]},
}
info = {"text": "Information\nSample: Test-01\nUnit: %", "fontsize": 10, "color": "#0F2B3C"}

fig, ax = create_double_ternary_chart(
    serieses_abc,
    serieses_acd,
    info,
    vertices=("A", "B", "C", "D"),
    vertex_descriptions={"A": "Component 1", "B": "Component 2", "C": "Component 3", "D": "Component 4"},
)
save_ternary_chart(fig, "double_preview.png")