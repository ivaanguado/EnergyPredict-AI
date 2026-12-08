"""Build the v1.1 Power BI project (PBIP + PBIR + TMDL).

Inputs:
  * the original report (``powerbi/EnergyPredict_AI.pbix``): its PBIR definition is read
    straight from the archive (the PBIX itself is never modified);
  * the semantic model of that PBIX exported to a TMDL folder
    (``python scripts/powerbi/pbi_desktop.py export-tmdl <dir>`` while it is open in
    Power BI Desktop);
  * ``powerbi/EnergyPredict_Theme.json``.

Usage (from the repository root, PYTHONPATH=src):
  python scripts/powerbi/build_pbip.py --tmdl <exported_tmdl_dir> [--active-page N]

The output folder is regenerated from scratch.
"""

import argparse
import hashlib
import json
import re
import shutil
import tempfile
import uuid
import zipfile
from pathlib import Path

from energypredict.paths import PROJECT_ROOT

NAME = "EnergyPredict_AI"
# Neutral, portable default: each user sets ProjectRoot in Power BI Desktop
# (see docs/powerbi-project.md). Never write a personal path here.
PROJECT_ROOT_DEFAULT = r"C:\EnergyPredict-AI"
MW_MEASURES = [
    "MAE",
    "RMSE",
    "Sesgo medio",
    "Error absoluto maximo",
    "Demanda media",
    "Demanda maxima",
    "Demanda minima",
    "Ultima demanda observada",
    "Demanda media laboral",
    "Demanda media fin de semana",
]
REPO = PROJECT_ROOT
PBIX = REPO / "powerbi" / f"{NAME}.pbix"
THEME = REPO / "powerbi" / "EnergyPredict_Theme.json"
OUT = REPO / "powerbi" / "EnergyPredict_AI_v1.1"
SM = OUT / f"{NAME}.SemanticModel"
RP = OUT / f"{NAME}.Report"
# Set by main()
TMDL_DIR: Path
REPORT_SRC: Path
ACTIVE_PAGE = 0

C = {
    "bg": "#0A0E16",
    "surface": "#111723",
    "surface2": "#161E2D",
    "border": "#222B3B",
    "text": "#E7EBF2",
    "muted": "#8A94A6",
    "subtle": "#5D677A",
    "accent": "#3DDC97",
    "observed": "#8AB4FF",
    "recursive": "#8AB4FF",
    "direct": "#3DDC97",
    "hybrid": "#C08CFF",
    "warning": "#F5B94A",
    "danger": "#F47174",
}
METHOD_COLORS = {
    "Recursivo": C["recursive"],
    "Directo": C["direct"],
    "Híbrido": C["hybrid"],
    "Persistencia diaria": C["subtle"],
    "Persistencia semanal": C["muted"],
}
OLD_TO_NEW = {
    "#151F2B": C["surface"],
    "#F0F5F8": C["text"],
    "#91A0AF": C["muted"],
    "#263341": C["border"],
    "#B4F75A": C["accent"],
    "#193245": C["surface2"],
    "#41848B": "#2A8F6A",
    "#58A6FF": C["observed"],
    "#A78BFA": C["hybrid"],
    "#0B1118": C["bg"],
}


def nid(*parts):
    return hashlib.sha1("|".join(parts).encode()).hexdigest()[:20]


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    if not isinstance(data, str):
        data = json.dumps(data, indent=2, ensure_ascii=False)
    path.write_text(data, encoding="utf-8", newline="\n")


# ---------------------------------------------------------------- semantic model
def build_model():
    src = TMDL_DIR
    dst = SM / "definition"
    shutil.copytree(src, dst)
    # Any absolute CSV path (the v1.0 PBIX points at another machine) -> ProjectRoot
    path_re = re.compile(r'"[A-Za-z]:\\[^"]*?\\(data\\exports\\powerbi\\\w+\.csv)"')
    for f in (dst / "tables").glob("*.tmdl"):
        t = f.read_text(encoding="utf-8")
        t2 = path_re.sub(lambda m: 'ProjectRoot & "\\' + m.group(1) + '"', t)
        if t2 != t:
            f.write_text(t2, encoding="utf-8", newline="\n")
    leftovers = [
        f.name
        for f in (dst / "tables").glob("*.tmdl")
        if re.search(r'"[A-Za-z]:\\', f.read_text(encoding="utf-8"))
    ]
    assert not leftovers, leftovers

    root = PROJECT_ROOT_DEFAULT
    write(
        dst / "expressions.tmdl",
        f'expression ProjectRoot = "{root}" meta [IsParameterQuery=true, '
        'Type="Text", IsParameterQueryRequired=true]\n'
        f"\tlineageTag: {uuid.uuid5(uuid.NAMESPACE_URL, 'ProjectRoot')}\n\n"
        "\tannotation PBI_ResultType = Text\n",
    )

    # Predictions: Spanish method labels + sort order
    p = dst / "tables" / "Predictions.tmdl"
    t = p.read_text(encoding="utf-8")
    t = re.sub(
        r"\)\s*\n\s*in\n\s*AddTargetDate",
        lambda _: (
            "),\n\n\t\t\t\t    AddMethodLabel = Table.AddColumn(AddTargetDate, "
            '"method_label", each ' + label_expr("method") + ", type text),\n"
            "\t\t\t\t    AddMethodOrder = Table.AddColumn(AddMethodLabel, "
            '"method_order", each ' + order_expr("method") + ", Int64.Type),\n"
            "\t\t\t\t    AddSourceLabel = Table.AddColumn(AddMethodOrder, "
            '"source_label", each if [source] = "automatic" then "Automática" '
            'else if [source] = "manual" then "Manual" else [source], type '
            "text)\n"
            "\t\t\t\tin\n\t\t\t\t    AddSourceLabel"
        ),
        t,
        count=1,
    )
    assert "AddSourceLabel" in t
    cols = (
        "\tcolumn method_label\n\t\tdataType: string\n\t\tsummarizeBy: none\n"
        "\t\tsourceColumn: "
        "method_label\n\t\tsortByColumn: method_order\n\n"
        "\tcolumn source_label\n\t\tdataType: string\n\t\tsummarizeBy: none\n"
        "\t\tsourceColumn: "
        "source_label\n\n"
        "\tcolumn method_order\n\t\tdataType: int64\n\t\tisHidden\n\t\tformatString: "
        "0\n\t\tsummarizeBy: none\n\t\tsourceColumn: method_order\n\n"
    )
    t = t.replace(
        "\tpartition Predictions = m", cols + "\tpartition Predictions = m", 1
    )
    p.write_text(t, encoding="utf-8", newline="\n")

    # New measures
    m = dst / "tables" / "Medidas.tmdl"
    t = m.read_text(encoding="utf-8")
    new = "".join(measure(*x) for x in MEASURES)
    idx = min(i for i in (t.find("\n\tcolumn "), t.find("\n\tpartition ")) if i > 0)
    t = t[: idx + 1] + new + t[idx + 1 :]
    for name in MW_MEASURES:
        q = re.escape(f"'{name}'" if " " in name else name)
        t, n = re.subn(
            rf"(\tmeasure {q} =.*?\n\t\tformatString: )[^\n]+",
            lambda mm: mm.group(1) + "#,0",
            t,
            count=1,
            flags=re.S,
        )
        assert n == 1, name
    m.write_text(t, encoding="utf-8", newline="\n")

    for tname, spec in BENCH.items():
        write(dst / "tables" / f"{tname}.tmdl", bench_table(tname, spec))

    mt = dst / "model.tmdl"
    t = mt.read_text(encoding="utf-8")
    t = t.replace('"Calendar"]', '"Calendar"' + "".join(f',"{n}"' for n in BENCH) + "]")
    t = t.replace(
        "ref table EstadoPredicciones\n",
        "ref table EstadoPredicciones\n" + "".join(f"ref table {n}\n" for n in BENCH),
    )
    t = (
        t.replace("ref cultureInfo", "ref expression ProjectRoot\n\nref cultureInfo")
        if "ref expression" not in t
        else t
    )
    mt.write_text(t, encoding="utf-8", newline="\n")

    write(
        SM / "definition.pbism",
        {
            "$schema": "https://developer.microsoft.com/json-schemas/fabric/item/semanticModel/definitionProperties/1.0.0/schema.json",
            "version": "4.2",
            "settings": {},
        },
    )
    write(SM / ".platform", platform("SemanticModel"))


def label_expr(col):
    return (
        'Record.FieldOrDefault([recursive = "Recursivo", direct = "Directo", '
        'hybrid = "Híbrido", '
        'persistence_daily = "Persistencia diaria", persistence_weekly = '
        '"Persistencia semanal"], [' + col + "], [" + col + "])"
    )


def order_expr(col):
    return (
        "Record.FieldOrDefault([recursive = 1, direct = 2, hybrid = 3, "
        "persistence_daily "
        "= 4, persistence_weekly = 5], [" + col + "], 9)"
    )


def measure(name, dax, fmt):
    q = f"'{name}'" if re.search(r"[^A-Za-z0-9_]", name) else name
    return (
        f"\tmeasure {q} = {dax}\n\t\tformatString: {fmt}\n\t\tdisplayFolder: v1.1\n\n"
    )


MEASURES = [
    ("Demanda real", "AVERAGE(Predictions[actual_demand_mw])", "#,0"),
    ("Demanda predicha", "AVERAGE(Predictions[predicted_demand_mw])", "#,0"),
    (
        "Prediccion recursiva",
        'CALCULATE([Demanda predicha], Predictions[method] = "recursive")',
        "#,0",
    ),
    (
        "Prediccion directa",
        'CALCULATE([Demanda predicha], Predictions[method] = "direct")',
        "#,0",
    ),
    (
        "Prediccion hibrida",
        'CALCULATE([Demanda predicha], Predictions[method] = "hybrid")',
        "#,0",
    ),
    (
        "Benchmark MAE hibrido",
        'CALCULATE(MAX(BenchmarkOverall[mae_mw]), BenchmarkOverall[method] = "hybrid")',
        "#,0",
    ),
    (
        "Benchmark MAPE hibrido",
        "CALCULATE(MAX(BenchmarkOverall[mape_pct]), BenchmarkOverall[method] "
        '= "hybrid") / 100',
        "0.00%",
    ),
    (
        "Benchmark skill hibrido",
        "CALCULATE(MAX(BenchmarkOverall[skill_vs_persistence_weekly]), "
        "BenchmarkOverall[method] "
        '= "hybrid")',
        "+0.0%;-0.0%",
    ),
    (
        "Benchmark cobertura",
        "CALCULATE(MAX(BenchmarkCoverage[coverage]), BenchmarkCoverage[variant] "
        '= "With gap filling")',
        "0.0%",
    ),
    (
        "Benchmark origenes",
        "CALCULATE(MAX(BenchmarkCoverage[valid]), BenchmarkCoverage[variant] "
        '= "With gap filling")',
        "#,0",
    ),
]

# column: (type, format, summarize)
N0 = ("double", "#,0", "none")
PCT = ("double", "0.0%", "none")
BENCH = {
    "BenchmarkOverall": {
        "file": "benchmark_overall.csv",
        "label": "method",
        "cols": {
            "method": ("string", None, "none"),
            "n": ("int64", "#,0", "none"),
            "mae_mw": N0,
            "rmse_mw": N0,
            "mape_pct": ("double", "0.00", "none"),
            "bias_mw": N0,
            "skill_vs_persistence_weekly": PCT,
            "skill_vs_persistence_daily": PCT,
        },
    },
    "BenchmarkByHorizon": {
        "file": "benchmark_by_horizon.csv",
        "label": "method",
        "cols": {
            "method": ("string", None, "none"),
            "horizon": ("int64", "0", "none"),
            "n": ("int64", "#,0", "none"),
            "mae_mw": ("double", "#,0", "sum"),
            "rmse_mw": N0,
            "mape_pct": ("double", "0.00", "none"),
            "bias_mw": N0,
            "skill_vs_persistence_weekly": PCT,
            "skill_vs_persistence_daily": PCT,
        },
    },
    "BenchmarkCoverage": {
        "file": "benchmark_coverage.csv",
        "cols": {
            "variant": ("string", None, "none"),
            "candidates": ("int64", "#,0", "none"),
            "valid": ("int64", "#,0", "none"),
            "coverage": PCT,
            "window_gap": ("int64", "#,0", "none"),
            "origin_interpolated": ("int64", "#,0", "none"),
            "target_invalid": ("int64", "#,0", "none"),
        },
    },
    "BenchmarkSignificance": {
        "file": "benchmark_significance.csv",
        "label": "method",
        "label2": "reference",
        "cols": {
            "horizon": ("int64", "0", "none"),
            "method": ("string", None, "none"),
            "reference": ("string", None, "none"),
            "dm_hourly": ("double", "0.00", "none"),
            "p_hourly": ("double", "0.00E+00", "none"),
            "dm_daily": ("double", "0.00", "none"),
            "p_daily": ("double", "0.00E+00", "none"),
            "p_max": ("double", "0.00E+00", "none"),
            "significant": ("boolean", None, "none"),
        },
    },
    "BenchmarkSensitivity": {
        "file": "benchmark_sensitivity.csv",
        "variant": True,
        "cols": {
            "variant": ("string", None, "none"),
            "origins": ("int64", "#,0", "none"),
            "recursive": N0,
            "direct": N0,
            "hybrid": N0,
            "persistence_daily": N0,
            "persistence_weekly": N0,
            "hybrid_skill": PCT,
        },
    },
}
MTYPE = {
    "string": "type text",
    "int64": "Int64.Type",
    "double": "type number",
    "boolean": "type logical",
}


def bench_table(name, spec):
    types = ", ".join(f'{{"{c}", {MTYPE[t[0]]}}}' for c, t in spec["cols"].items())
    steps = [
        "Source = Csv.Document(File.Contents(ProjectRoot & "
        f'"\\reports\\{spec["file"]}"), '
        '[Delimiter = ",", Encoding = 65001, QuoteStyle = QuoteStyle.Csv])',
        "Headers = Table.PromoteHeaders(Source, [PromoteAllScalars = true])",
        f'Typed = Table.TransformColumnTypes(Headers, {{{types}}}, "en-US")',
    ]
    last = "Typed"
    extra = {}
    if "label" in spec:
        steps.append(
            f'Label = Table.AddColumn({last}, "method_label", each '
            f"{label_expr(spec['label'])}, "
            "type text)"
        )
        steps.append(
            'Order = Table.AddColumn(Label, "method_order", each '
            f"{order_expr(spec['label'])}, "
            "Int64.Type)"
        )
        last = "Order"
        extra["method_label"] = ("string", None, "none", "method_order")
        extra["method_order"] = ("int64", "0", "none", None)
    if "label2" in spec:
        steps.append(
            f'RefLabel = Table.AddColumn({last}, "reference_label", each '
            f"{label_expr(spec['label2'])}, type text)"
        )
        steps.append(
            'SigLabel = Table.AddColumn(RefLabel, "significant_label", each '
            'if [significant] then "Sí" else "No", type text)'
        )
        last = "SigLabel"
        extra["significant_label"] = ("string", None, "none", None)
        extra["reference_label"] = ("string", None, "none", None)
    if spec.get("variant"):
        steps.append(
            f'VarLabel = Table.AddColumn({last}, "variant_label", each '
            "Record.FieldOrDefault(["
            '#"With gap filling" = "Con relleno de huecos", #"Without gap '
            'filling" = "Sin relleno de huecos", '
            '#"Origins added by filling" = "Orígenes añadidos por el relleno"], '
            "[variant], [variant]), type text)"
        )
        last = "VarLabel"
        extra["variant_label"] = ("string", None, "none", None)
    out = [f"table {name}", f"\tlineageTag: {uuid.uuid5(uuid.NAMESPACE_URL, name)}", ""]
    allcols = {c: (*t, None) for c, t in spec["cols"].items()} | extra
    for c, (dt, fmt, summ, sortby) in allcols.items():
        out.append(f"\tcolumn {c}")
        out.append(f"\t\tdataType: {dt}")
        if c == "method_order":
            out.append("\t\tisHidden")
        if fmt:
            out.append(f"\t\tformatString: {fmt}")
        out.append(f"\t\tlineageTag: {uuid.uuid5(uuid.NAMESPACE_URL, name + '.' + c)}")
        out.append(f"\t\tsummarizeBy: {summ}")
        out.append(f"\t\tsourceColumn: {c}")
        if sortby:
            out.append(f"\t\tsortByColumn: {sortby}")
        out.append("")
    out.append(f"\tpartition {name} = m")
    out.append("\t\tmode: import")
    out.append("\t\tsource =")
    out.append("\t\t\t\tlet")
    out.append(",\n".join(f"\t\t\t\t    {s}" for s in steps))
    out.append("\t\t\t\tin")
    out.append(f"\t\t\t\t    {last}")
    out.append("")
    out.append("\tannotation PBI_ResultType = Table")
    return "\n".join(out) + "\n"


def platform(kind):
    return {
        "$schema": "https://developer.microsoft.com/json-schemas/fabric/gitIntegration/platformProperties/2.0.0/schema.json",
        "metadata": {"type": kind, "displayName": NAME},
        "config": {
            "version": "2.0",
            "logicalId": str(uuid.uuid5(uuid.NAMESPACE_URL, NAME + kind)),
        },
    }


# ---------------------------------------------------------------- report helpers
def lit(v):
    return {"expr": {"Literal": {"Value": v}}}


def s(text):
    return lit("'" + text.replace("'", "''") + "'")


def color(hexv):
    return {"solid": {"color": s(hexv)}}


def ref(kind, ent, prop, fn=None):
    base = {"Expression": {"SourceRef": {"Entity": ent}}, "Property": prop}
    if kind == "agg":
        return {"Aggregation": {"Expression": {"Column": base}, "Function": fn}}
    return {kind: base}


def proj(field, display=None):
    kind = next(iter(field))
    if kind == "Aggregation":
        b = field["Aggregation"]["Expression"]["Column"]
        fn = {0: "Sum", 1: "Avg", 3: "Min", 4: "Max"}[field["Aggregation"]["Function"]]
        qr, nat = (
            f"{fn}({b['Expression']['SourceRef']['Entity']}.{b['Property']})",
            b["Property"],
        )
    else:
        b = field[kind]
        qr, nat = (
            f"{b['Expression']['SourceRef']['Entity']}.{b['Property']}",
            b["Property"],
        )
    p = {"field": field, "queryRef": qr, "nativeQueryRef": nat}
    if display:
        p["displayName"] = display
    return p


def M(prop, display=None):
    return proj(ref("Measure", "Medidas", prop), display)


def COL(ent, prop, display=None):
    return proj(ref("Column", ent, prop), display)


def SUM(ent, prop, display=None):
    return proj(ref("agg", ent, prop, 0), display)


def series_colors(ent, prop, mapping):
    out = []
    for value, hexv in mapping.items():
        out.append(
            {
                "properties": {"fill": color(hexv)},
                "selector": {
                    "data": [
                        {
                            "scopeId": {
                                "Comparison": {
                                    "ComparisonKind": 0,
                                    "Left": {
                                        "Column": {
                                            "Expression": {
                                                "SourceRef": {"Entity": ent}
                                            },
                                            "Property": prop,
                                        }
                                    },
                                    "Right": {"Literal": {"Value": "'" + value + "'"}},
                                }
                            }
                        }
                    ]
                },
            }
        )
    return out


def measure_colors(mapping):
    return [
        {"properties": {"fill": color(h)}, "selector": {"metadata": f"Medidas.{m}"}}
        for m, h in mapping.items()
    ]


class Page:
    def __init__(self, key, title, subtitle):
        self.key, self.title, self.subtitle = key, title, subtitle
        self.id = nid("page", key)
        self.visuals = []
        self.header()

    def add(
        self,
        vtype,
        x,
        y,
        w,
        h,
        query=None,
        objects=None,
        title=None,
        container=None,
        raw=None,
    ):
        z = len(self.visuals) * 1000
        name = nid(self.key, str(len(self.visuals)))
        if raw is not None:
            visual = raw
        else:
            visual = {"visualType": vtype}
            if query:
                visual["query"] = {
                    "queryState": {k: {"projections": v} for k, v in query.items()}
                }
            visual["objects"] = objects or {}
            vco = {
                "title": [
                    {
                        "properties": {
                            "show": lit("true" if title else "false"),
                            **({"text": s(title)} if title else {}),
                        }
                    }
                ]
            }
            vco.update(container or {})
            visual["visualContainerObjects"] = vco
            visual["drillFilterOtherVisuals"] = True
        self.visuals.append(
            {
                "$schema": "https://developer.microsoft.com/json-schemas/fabric/item/report/definition/visualContainer/2.15.0/schema.json",
                "name": name,
                "position": {
                    "x": x,
                    "y": y,
                    "z": z,
                    "height": h,
                    "width": w,
                    "tabOrder": z,
                },
                "visual": visual,
            }
        )

    def text(self, x, y, w, h, runs):
        self.add(
            "textbox",
            x,
            y,
            w,
            h,
            objects={"general": [{"properties": {"paragraphs": [{"textRuns": runs}]}}]},
        )

    def header(self):
        self.text(
            40,
            14,
            560,
            60,
            [
                {
                    "value": "Energy",
                    "textStyle": {
                        "fontWeight": "bold",
                        "fontSize": "22pt",
                        "color": C["text"],
                    },
                },
                {
                    "value": "Predict",
                    "textStyle": {
                        "fontWeight": "bold",
                        "fontSize": "22pt",
                        "color": C["accent"],
                    },
                },
                {
                    "value": " AI",
                    "textStyle": {
                        "fontWeight": "bold",
                        "fontSize": "22pt",
                        "color": C["text"],
                    },
                },
            ],
        )
        self.text(
            40,
            78,
            1000,
            36,
            [
                {
                    "value": self.title.upper() + "   ",
                    "textStyle": {
                        "fontWeight": "bold",
                        "fontSize": "10pt",
                        "color": C["accent"],
                    },
                },
                {
                    "value": self.subtitle,
                    "textStyle": {"fontSize": "10pt", "color": C["muted"]},
                },
            ],
        )

    def card(self, x, y, w, h, p):
        self.add(
            "cardVisual",
            x,
            y,
            w,
            h,
            query={"Data": [p]},
            objects={
                "value": [
                    {
                        "properties": {
                            "fontSize": lit("26D"),
                            "fontColor": color(C["text"]),
                            "labelDisplayUnits": lit("1D"),
                        },
                        "selector": {"id": "default"},
                    }
                ],
                "label": [
                    {
                        "properties": {
                            "fontColor": color(C["muted"]),
                            "fontSize": lit("10D"),
                        },
                        "selector": {"id": "default"},
                    }
                ],
                "cardCalloutArea": [
                    {
                        "properties": {
                            "show": lit("true"),
                            "backgroundFillColor": color(C["surface"]),
                        },
                        "selector": {"id": "default"},
                    }
                ],
                "outline": [
                    {
                        "properties": {"show": lit("false")},
                        "selector": {"id": "default"},
                    }
                ],
                "accentBar": [
                    {
                        "properties": {
                            "show": lit("true"),
                            "color": color(C["accent"]),
                            "width": lit("3D"),
                        },
                        "selector": {"id": "default"},
                    }
                ],
            },
        )

    def cards(self, y, h, projs):
        n, gap = len(projs), 24
        w = (1840 - gap * (n - 1)) / n
        for i, p in enumerate(projs):
            self.card(40 + i * (w + gap), y, w, h, p)

    def slicer(self, x, y, w, h, p, title, mode="Dropdown"):
        p = dict(p, active=True)
        self.add(
            "slicer",
            x,
            y,
            w,
            108,
            query={"Values": [p]},
            title=title,
            container={
                "padding": [
                    {
                        "properties": {
                            k: lit("6D") for k in ("top", "bottom", "left", "right")
                        }
                    }
                ]
            },
            objects={
                "data": [{"properties": {"mode": s(mode)}}],
                "header": [{"properties": {"show": lit("false")}}],
                "items": [
                    {
                        "properties": {
                            "fontColor": color(C["text"]),
                            "background": color(C["surface2"]),
                            "textSize": lit("11D"),
                        }
                    }
                ],
                "date": [
                    {
                        "properties": {
                            "fontColor": color(C["text"]),
                            "background": color(C["surface2"]),
                        }
                    }
                ],
            },
        )

    def line(self, x, y, w, h, cat, ys, title, series=None, colors=None, tooltips=None):
        q = {"Category": [cat], "Y": ys}
        if series:
            q["Series"] = [series]
        if tooltips:
            q["Tooltips"] = tooltips
        self.add(
            "lineChart",
            x,
            y,
            w,
            h,
            query=q,
            title=title,
            objects={
                "lineStyles": [{"properties": {"strokeWidth": lit("2D")}}],
                "legend": [
                    {
                        "properties": {
                            "show": lit("true"),
                            "position": s("Top"),
                            "labelColor": color(C["muted"]),
                        }
                    }
                ],
                "dataPoint": colors or [],
            },
        )

    def bars(
        self,
        vtype,
        x,
        y,
        w,
        h,
        cat,
        ys,
        title,
        series=None,
        colors=None,
        tooltips=None,
        labels=True,
    ):
        q = {"Category": [cat], "Y": ys}
        if series:
            q["Series"] = [series]
        if tooltips:
            q["Tooltips"] = tooltips
        self.add(
            vtype,
            x,
            y,
            w,
            h,
            query=q,
            title=title,
            objects={
                "labels": [
                    {
                        "properties": {
                            "show": lit("true" if labels else "false"),
                            "color": color(C["text"]),
                        }
                    }
                ],
                "legend": [
                    {
                        "properties": {
                            "show": lit("true" if series else "false"),
                            "position": s("Top"),
                        }
                    }
                ],
                "dataPoint": colors or [],
            },
        )

    def table(self, x, y, w, h, values, title):
        self.add(
            "tableEx",
            x,
            y,
            w,
            h,
            query={"Values": values},
            title=title,
            objects={
                "grid": [
                    {
                        "properties": {
                            "gridHorizontalColor": color(C["border"]),
                            "gridVertical": lit("false"),
                            "rowPadding": lit("6D"),
                        }
                    }
                ],
                "columnHeaders": [
                    {
                        "properties": {
                            "fontColor": color(C["muted"]),
                            "backColor": color(C["surface2"]),
                            "bold": lit("true"),
                        }
                    }
                ],
                "values": [
                    {
                        "properties": {
                            "fontColorPrimary": color(C["text"]),
                            "backColorPrimary": color(C["surface"]),
                            "fontColorSecondary": color(C["text"]),
                            "backColorSecondary": color(C["surface2"]),
                        }
                    }
                ],
                "total": [{"properties": {"totals": lit("false")}}],
            },
        )


def recolor(obj):
    txt = json.dumps(obj, ensure_ascii=False)
    for old, new in OLD_TO_NEW.items():
        txt = re.sub(re.escape(old), new, txt, flags=re.I)
    return json.loads(txt)


# ---------------------------------------------------------------- pages
def build_pages(orig):
    pages = []
    W, X = 1840, 40
    m_colors = lambda ent: series_colors(ent, "method_label", METHOD_COLORS)  # noqa: E731

    p = Page(
        "prediccion",
        "Predicción",
        "Demanda eléctrica horaria de España · ENTSO-E · predicción a 6 h",
    )
    p.slicer(1400, 24, 480, 88, COL("Calendar", "date"), "Periodo", "Between")
    p.cards(
        132,
        120,
        [
            M("Ultima demanda observada", "Última demanda observada (MW)"),
            M("Predicciones totales"),
            M("Predicciones evaluadas"),
            M("MAPE", "MAPE (%)"),
            M("Calidad del historico", "Calidad del histórico"),
        ],
    )
    p.line(
        X,
        276,
        W,
        460,
        COL("Observations", "datetime_utc", "Hora (UTC)"),
        [M("Demanda media", "Demanda observada (MW)")],
        "Demanda horaria observada (MW, UTC)",
        colors=measure_colors({"Demanda media": C["observed"]}),
    )
    p.bars(
        "clusteredBarChart",
        X,
        760,
        908,
        296,
        COL("Predictions", "method_label", "Estrategia"),
        [M("MAPE", "MAPE (%)")],
        "MAPE por estrategia (%)",
        colors=m_colors("Predictions"),
        tooltips=[M("Predicciones evaluadas")],
    )
    p.add(
        "donutChart",
        972,
        760,
        908,
        296,
        query={
            "Category": [COL("Predictions", "source_label", "Origen")],
            "Y": [M("Predicciones totales")],
        },
        title="Predicciones por origen",
        objects={
            "legend": [
                {"properties": {"show": lit("true"), "position": s("RightCenter")}}
            ],
            "labels": [{"properties": {"color": color(C["text"])}}],
        },
    )
    pages.append(p)

    p = Page(
        "comparativa",
        "Comparativa",
        "Demanda real frente a las tres estrategias de predicción",
    )
    p.slicer(
        1100,
        24,
        300,
        88,
        COL("Predictions", "horizon_hours", "Horizonte (h)"),
        "Horizonte (h)",
    )
    p.slicer(1420, 24, 460, 88, COL("Calendar", "date"), "Periodo", "Between")
    p.line(
        X,
        132,
        W,
        448,
        COL("Predictions", "target_datetime_utc", "Hora objetivo (UTC)"),
        [
            M("Demanda real", "Real"),
            M("Prediccion recursiva", "Recursivo"),
            M("Prediccion directa", "Directo"),
            M("Prediccion hibrida", "Híbrido"),
        ],
        "Demanda real vs predicciones (MW, UTC)",
        colors=measure_colors(
            {
                "Demanda real": C["text"],
                "Prediccion recursiva": C["recursive"],
                "Prediccion directa": C["direct"],
                "Prediccion hibrida": C["hybrid"],
            }
        ),
    )
    p.bars(
        "clusteredColumnChart",
        X,
        604,
        908,
        452,
        COL("Predictions", "horizon_hours", "Horizonte (h)"),
        [M("MAE", "MAE (MW)")],
        "MAE por horizonte y estrategia (MW)",
        series=COL("Predictions", "method_label", "Estrategia"),
        colors=m_colors("Predictions"),
        labels=False,
    )
    p.add(
        "pivotTable",
        972,
        604,
        908,
        452,
        title="MAPE por estrategia y horizonte (%)",
        query={
            "Rows": [COL("Predictions", "method_label", "Estrategia")],
            "Columns": [COL("Predictions", "horizon_hours", "Horizonte (h)")],
            "Values": [M("MAPE", "MAPE (%)")],
        },
        objects={
            "columnHeaders": [
                {
                    "properties": {
                        "fontColor": color(C["muted"]),
                        "backColor": color(C["surface2"]),
                    }
                }
            ],
            "rowHeaders": [
                {
                    "properties": {
                        "fontColor": color(C["text"]),
                        "backColor": color(C["surface"]),
                    }
                }
            ],
            "values": [
                {
                    "properties": {
                        "fontColorPrimary": color(C["text"]),
                        "backColorPrimary": color(C["surface"]),
                        "fontColorSecondary": color(C["text"]),
                        "backColorSecondary": color(C["surface2"]),
                    }
                }
            ],
            "grid": [
                {
                    "properties": {
                        "gridHorizontalColor": color(C["border"]),
                        "rowPadding": lit("8D"),
                    }
                }
            ],
        },
    )
    pages.append(p)

    p = Page(
        "rendimiento",
        "Rendimiento",
        "Errores de las predicciones evaluadas con la demanda real",
    )
    p.slicer(
        920, 24, 300, 88, COL("Predictions", "method_label", "Estrategia"), "Estrategia"
    )
    p.slicer(
        1240,
        24,
        300,
        88,
        COL("Predictions", "horizon_hours", "Horizonte (h)"),
        "Horizonte (h)",
    )
    p.slicer(1560, 24, 320, 88, COL("Predictions", "source_label", "Origen"), "Origen")
    p.cards(
        132,
        120,
        [
            M("MAE", "MAE (MW)"),
            M("RMSE", "RMSE (MW)"),
            M("MAPE", "MAPE (%)"),
            M("Sesgo medio", "Sesgo medio (MW)"),
            M("Predicciones evaluadas"),
        ],
    )
    p.bars(
        "clusteredColumnChart",
        X,
        276,
        908,
        408,
        COL("Predictions", "method_label", "Estrategia"),
        [M("MAE", "MAE (MW)")],
        "MAE por estrategia (MW)",
        colors=m_colors("Predictions"),
        tooltips=[M("RMSE", "RMSE (MW)"), M("Predicciones evaluadas")],
    )
    p.line(
        972,
        276,
        908,
        408,
        COL("Predictions", "horizon_hours", "Horizonte (h)"),
        [M("MAPE", "MAPE (%)")],
        "MAPE por horizonte (%)",
        series=COL("Predictions", "method_label", "Estrategia"),
        colors=m_colors("Predictions"),
        tooltips=[M("Predicciones evaluadas")],
    )
    p.table(
        X,
        708,
        W,
        348,
        [
            COL("Predictions", "method_label", "Estrategia"),
            M("Predicciones evaluadas"),
            M("MAE", "MAE (MW)"),
            M("RMSE", "RMSE (MW)"),
            M("MAPE", "MAPE (%)"),
            M("Sesgo medio", "Sesgo medio (MW)"),
            M("Error absoluto maximo", "Error absoluto máximo (MW)"),
        ],
        "Resumen por estrategia",
    )
    pages.append(p)

    p = Page(
        "benchmark",
        "Benchmark",
        "Evaluación fuera de muestra 2025 · rolling-origin sin fuga de datos "
        "· horizontes 1-6 h",
    )
    p.cards(
        132,
        120,
        [
            M("Benchmark MAE hibrido", "MAE híbrido (MW)"),
            M("Benchmark skill hibrido", "Mejora vs persistencia semanal"),
            M("Benchmark MAPE hibrido", "MAPE híbrido"),
            M("Benchmark cobertura", "Cobertura de orígenes"),
            M("Benchmark origenes", "Orígenes evaluados"),
        ],
    )
    p.bars(
        "clusteredBarChart",
        X,
        276,
        720,
        408,
        COL("BenchmarkOverall", "method_label", "Método"),
        [SUM("BenchmarkOverall", "mae_mw", "MAE (MW)")],
        "MAE global por método (MW)",
        colors=m_colors("BenchmarkOverall"),
    )
    p.line(
        784,
        276,
        1096,
        408,
        COL("BenchmarkByHorizon", "horizon", "Horizonte (h)"),
        [SUM("BenchmarkByHorizon", "mae_mw", "MAE (MW)")],
        "MAE por horizonte (MW)",
        series=COL("BenchmarkByHorizon", "method_label", "Método"),
        colors=m_colors("BenchmarkByHorizon"),
    )
    p.table(
        X,
        708,
        1100,
        348,
        [
            COL("BenchmarkSignificance", "horizon", "h"),
            COL("BenchmarkSignificance", "method_label", "Método"),
            COL("BenchmarkSignificance", "reference_label", "Referencia"),
            COL("BenchmarkSignificance", "dm_hourly", "DM horario"),
            COL("BenchmarkSignificance", "dm_daily", "DM diario"),
            COL("BenchmarkSignificance", "p_max", "p (máx.)"),
            COL("BenchmarkSignificance", "significant_label", "Significativo"),
        ],
        "Diebold-Mariano · Bartlett 168 h · Bonferroni",
    )
    p.table(
        1164,
        708,
        716,
        348,
        [
            COL("BenchmarkSensitivity", "variant_label", "Variante"),
            COL("BenchmarkSensitivity", "origins", "Orígenes"),
            COL("BenchmarkSensitivity", "hybrid", "Híbrido"),
            COL("BenchmarkSensitivity", "persistence_weekly", "Persist. semanal"),
            COL("BenchmarkSensitivity", "hybrid_skill", "Mejora"),
        ],
        "Sensibilidad al relleno de huecos (MAE, MW)",
    )
    pages.append(p)

    p = Page("demanda", "Demanda", "Patrones de consumo observados")
    p.slicer(1400, 24, 480, 88, COL("Calendar", "date"), "Periodo", "Between")
    p.cards(
        132,
        120,
        [
            M("Demanda media", "Demanda media (MW)"),
            M("Demanda maxima", "Demanda máxima (MW)"),
            M("Demanda minima", "Demanda mínima (MW)"),
            M("Ultima demanda observada", "Última demanda observada (MW)"),
        ],
    )
    p.line(
        X,
        276,
        908,
        388,
        COL("Observations", "observation_hour_utc", "Hora (UTC)"),
        [M("Demanda media", "Demanda media (MW)")],
        "Perfil horario medio (MW, UTC)",
        colors=measure_colors({"Demanda media": C["observed"]}),
    )
    p.line(
        972,
        276,
        908,
        388,
        COL("Observations", "observation_hour_utc", "Hora (UTC)"),
        [
            M("Demanda media laboral", "Laborable"),
            M("Demanda media fin de semana", "Fin de semana"),
        ],
        "Laborables vs fin de semana (MW, UTC)",
        colors=measure_colors(
            {
                "Demanda media laboral": C["observed"],
                "Demanda media fin de semana": C["hybrid"],
            }
        ),
    )
    heat = recolor(orig["pivotTable"])
    heat["visualContainerObjects"] = {
        "title": [
            {
                "properties": {
                    "show": lit("true"),
                    "text": s("Mapa de calor semanal (GW, UTC)"),
                }
            }
        ]
    }
    p.add(None, X, 688, W, 368, raw=heat)
    pages.append(p)

    p = Page("servicio", "Servicio", "Estado del worker de actualización automática")
    p.cards(
        132,
        120,
        [
            M("Estado del servicio"),
            M("Ciclos ejecutados"),
            M("Duracion ultimo ciclo", "Duración último ciclo (s)"),
            M("Calidad del historico", "Calidad del histórico"),
        ],
    )
    p.add(
        "donutChart",
        X,
        276,
        908,
        388,
        query={
            "Category": [COL("RecentHistory", "data_quality", "Calidad")],
            "Y": [M("Registros recientes")],
        },
        title="Calidad del histórico reciente",
        objects={
            "legend": [
                {"properties": {"show": lit("true"), "position": s("RightCenter")}}
            ],
            "labels": [{"properties": {"color": color(C["text"])}}],
            "dataPoint": series_colors(
                "RecentHistory",
                "data_quality",
                {"Real": C["accent"], "Interpolado": C["warning"]},
            ),
        },
    )
    p.bars(
        "clusteredBarChart",
        972,
        276,
        908,
        388,
        COL("EstadoPredicciones", "Estado"),
        [M("Predicciones por estado")],
        "Predicciones por estado",
        colors=[{"properties": {"fill": color(C["observed"])}}],
    )
    w3 = (1840 - 48) / 3
    for i, pr in enumerate(
        [
            M("Ultima ejecucion correcta", "Última ejecución correcta"),
            M("Frecuencia actualizacion", "Frecuencia de actualización (min)"),
            SUM("ServiceStatus", "observations_processed", "Observaciones procesadas"),
            M("Duplicados evitados"),
            M("Predicciones ultimo ciclo", "Predicciones último ciclo"),
            M("Evaluaciones ultimo ciclo", "Evaluaciones último ciclo"),
        ]
    ):
        p.card(X + (i % 3) * (w3 + 24), 688 + (i // 3) * 196, w3, 172, pr)
    pages.append(p)
    return pages


def build_report():
    src = REPORT_SRC
    orig = {}
    for f in (src / "definition" / "pages").glob("*/visuals/*/visual.json"):
        v = json.loads(f.read_text(encoding="utf-8"))
        orig.setdefault(v["visual"]["visualType"], v["visual"])
    d = RP / "definition"
    report = json.loads(
        (src / "definition" / "report.json").read_text(encoding="utf-8")
    )
    report["themeCollection"]["customTheme"]["name"] = "EnergyPredict_Theme.json"
    for pkg in report["resourcePackages"]:
        if pkg["name"] == "RegisteredResources":
            pkg["items"] = [
                {
                    "name": "EnergyPredict_Theme.json",
                    "path": "EnergyPredict_Theme.json",
                    "type": "CustomTheme",
                }
            ]
    write(d / "report.json", report)
    shutil.copy(src / "definition" / "version.json", d / "version.json")
    base = src / "StaticResources" / "SharedResources"
    shutil.copytree(base, RP / "StaticResources" / "SharedResources")
    reg = RP / "StaticResources" / "RegisteredResources"
    reg.mkdir(parents=True, exist_ok=True)
    shutil.copy(THEME, reg / "EnergyPredict_Theme.json")
    pages = build_pages(orig)
    write(
        d / "pages" / "pages.json",
        {
            "$schema": "https://developer.microsoft.com/json-schemas/fabric/item/report/definition/pagesMetadata/1.1.0/schema.json",
            "pageOrder": [p.id for p in pages],
            "activePageName": pages[ACTIVE_PAGE].id,
        },
    )
    for p in pages:
        write(
            d / "pages" / p.id / "page.json",
            {
                "$schema": "https://developer.microsoft.com/json-schemas/fabric/item/report/definition/page/2.1.0/schema.json",
                "name": p.id,
                "displayName": p.title,
                "displayOption": "FitToPage",
                "height": 1080,
                "width": 1920,
            },
        )
        for v in p.visuals:
            write(d / "pages" / p.id / "visuals" / v["name"] / "visual.json", v)
    write(
        RP / "definition.pbir",
        {
            "$schema": "https://developer.microsoft.com/json-schemas/fabric/item/report/definitionProperties/2.0.0/schema.json",
            "version": "4.0",
            "datasetReference": {"byPath": {"path": f"../{NAME}.SemanticModel"}},
        },
    )
    write(RP / ".platform", platform("Report"))
    return pages


def main():
    global TMDL_DIR, REPORT_SRC, ACTIVE_PAGE
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--tmdl", type=Path, required=True, help="exported TMDL folder")
    parser.add_argument("--active-page", type=int, default=0, help="page shown on open")
    args = parser.parse_args()
    TMDL_DIR, ACTIVE_PAGE = args.tmdl.resolve(), args.active_page
    if not (TMDL_DIR / "model.tmdl").exists():
        parser.error(f"{TMDL_DIR} is not a TMDL folder (model.tmdl missing)")
    with tempfile.TemporaryDirectory() as tmp:
        with zipfile.ZipFile(PBIX) as z:
            for name in z.namelist():
                if name.startswith("Report/"):
                    z.extract(name, tmp)
        REPORT_SRC = Path(tmp) / "Report"
        if OUT.exists():
            shutil.rmtree(OUT)
        build_model()
        pages = build_report()
    write(
        OUT / f"{NAME}.pbip",
        {
            "$schema": "https://developer.microsoft.com/json-schemas/fabric/pbip/pbipProperties/1.0.0/schema.json",
            "version": "1.0",
            "artifacts": [{"report": {"path": f"{NAME}.Report"}}],
            "settings": {"enableAutoRecovery": True},
        },
    )
    write(OUT / ".gitignore", "**/.pbi/localSettings.json\n**/.pbi/cache.abf\n")
    print("pages:", ", ".join(f"{p.title} ({len(p.visuals)})" for p in pages))


if __name__ == "__main__":
    main()
