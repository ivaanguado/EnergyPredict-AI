"""Paleta, formato y estilo de gráficos compartidos por todas las vistas."""

import pandas as pd

SPAIN_TZ = "Europe/Madrid"

COLORS = {
    "bg": "#0a0e16",
    "surface": "#111723",
    "surface_2": "#161e2d",
    "border": "#222b3b",
    "grid": "#1c2433",
    "text": "#e7ebf2",
    "muted": "#8a94a6",
    "subtle": "#5d677a",
    "accent": "#3ddc97",
    "observed": "#8ab4ff",
    "warning": "#f5b94a",
    "danger": "#f47174",
}

METHOD_LABELS = {
    "recursive": "Recursivo",
    "direct": "Directo",
    "hybrid": "Híbrido",
    "persistence_daily": "Persistencia diaria",
    "persistence_weekly": "Persistencia semanal",
}

METHOD_COLORS = {
    "recursive": "#8ab4ff",
    "direct": "#3ddc97",
    "hybrid": "#c08cff",
    "persistence_daily": "#5d677a",
    "persistence_weekly": "#8a94a6",
}

FONT_FAMILY = "Inter, system-ui, -apple-system, Segoe UI, sans-serif"

PLOTLY_CONFIG = {"displayModeBar": False, "responsive": True}


def format_mw(value, decimals=0):
    """Formato español: separador de miles con punto."""

    if value is None or pd.isna(value):
        return "—"

    text = f"{value:,.{decimals}f}"

    return text.replace(",", "X").replace(".", ",").replace("X", ".")


def format_pct(value, decimals=1, signed=False):

    if value is None or pd.isna(value):
        return "—"

    sign = "+" if signed else ""

    return f"{value:{sign}.{decimals}f}".replace(".", ",") + " %"


def to_local(value):
    """Convierte un instante (UTC o naive UTC) a hora peninsular."""

    if value is None or (not isinstance(value, pd.Timestamp) and pd.isna(value)):
        return None

    timestamp = pd.Timestamp(value)

    if timestamp.tzinfo is None:
        timestamp = timestamp.tz_localize("UTC")

    return timestamp.tz_convert(SPAIN_TZ)


def format_local(value, fmt="%d/%m/%Y · %H:%M"):

    timestamp = to_local(value)

    return timestamp.strftime(fmt) if timestamp is not None else "Sin registros"


def format_age(seconds):
    """Antigüedad legible: 45 s, 12 min, 3 h, 2 d."""

    if seconds is None or pd.isna(seconds):
        return "—"

    seconds = max(0, float(seconds))

    if seconds < 60:
        return f"{seconds:.0f} s"

    if seconds < 3600:
        return f"{seconds / 60:.0f} min"

    if seconds < 86400:
        hours, minutes = divmod(int(seconds // 60), 60)
        return f"{hours} h {minutes} min" if minutes else f"{hours} h"

    return f"{seconds / 86400:.0f} d"


def style_figure(fig, height=380, legend=True, y_title=None, x_title=None):
    """Aplica el estilo oscuro común a una figura de Plotly."""

    fig.update_layout(
        template="plotly_dark",
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font=dict(family=FONT_FAMILY, color=COLORS["muted"], size=12),
        height=height,
        separators=",.",
        margin=dict(l=8, r=8, t=36 if legend else 12, b=8),
        showlegend=legend,
        legend=dict(
            orientation="h",
            x=0,
            y=1.02,
            yanchor="bottom",
            bgcolor="rgba(0,0,0,0)",
            font=dict(color=COLORS["text"]),
        ),
        hovermode="x unified",
        hoverlabel=dict(
            bgcolor=COLORS["surface_2"],
            bordercolor=COLORS["border"],
            font=dict(family=FONT_FAMILY, color=COLORS["text"]),
        ),
    )

    fig.update_xaxes(
        title=x_title,
        showgrid=False,
        linecolor=COLORS["border"],
        tickcolor=COLORS["border"],
        zeroline=False,
    )

    fig.update_yaxes(
        title=y_title,
        gridcolor=COLORS["grid"],
        zeroline=False,
        linecolor=COLORS["border"],
        separatethousands=True,
    )

    return fig
