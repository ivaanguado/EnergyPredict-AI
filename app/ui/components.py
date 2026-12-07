"""Componentes HTML reutilizables (tarjetas, cabeceras, estados)."""

from html import escape
from pathlib import Path
from urllib.parse import quote

import pandas as pd
import streamlit as st

from app.ui.theme import format_age, format_local

STYLES_PATH = Path(__file__).resolve().parents[1] / "styles" / "main.css"

# Iconos lineales (24x24, trazo) para tarjetas y estados.
_ICON_PATHS = {
    "bolt": '<path d="M13 2 4 14h7l-1 8 9-12h-7l1-8z"/>',
    "trend": '<path d="m3 17 6-6 4 4 8-8"/><path d="M14 7h7v7"/>',
    "cpu": (
        '<rect x="5" y="5" width="14" height="14" rx="2"/>'
        '<path d="M9 9h6v6H9zM9 2v3M15 2v3M9 19v3M15 19v3'
        'M2 9h3M2 15h3M19 9h3M19 15h3"/>'
    ),
    "clock": '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
    "target": (
        '<circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="5"/>'
        '<circle cx="12" cy="12" r="1"/>'
    ),
    "activity": '<path d="M3 12h4l3-8 4 16 3-8h4"/>',
    "database": (
        '<ellipse cx="12" cy="5" rx="8" ry="3"/>'
        '<path d="M4 5v14c0 1.7 3.6 3 8 3s8-1.3 8-3V5"/>'
        '<path d="M4 12c0 1.7 3.6 3 8 3s8-1.3 8-3"/>'
    ),
    "check": '<circle cx="12" cy="12" r="9"/><path d="m8 12 3 3 5-6"/>',
    "alert": '<path d="M12 3 2 21h20L12 3z"/><path d="M12 10v5M12 18h.01"/>',
    "layers": '<path d="m12 3 9 5-9 5-9-5 9-5z"/><path d="m3 13 9 5 9-5"/>',
    "gauge": '<path d="M4 18a8 8 0 1 1 16 0"/><path d="m12 18 4-6"/>',
    "repeat": (
        '<path d="M17 2l4 4-4 4"/><path d="M3 11V9a3 3 0 0 1 3-3h15"/>'
        '<path d="M7 22l-4-4 4-4"/><path d="M21 13v2a3 3 0 0 1-3 3H3"/>'
    ),
}


def icon(name, size=18):
    """Icono como máscara CSS: st.html elimina los <svg> en línea."""

    name = name if name in _ICON_PATHS else "bolt"

    return (
        f'<span class="ep-icon ep-icon-{name}" '
        f'style="width:{size}px;height:{size}px" aria-hidden="true"></span>'
    )


def _icon_css():

    rules = [".ep-icon{display:inline-block;flex:none;background-color:currentColor}"]

    for name, path in _ICON_PATHS.items():
        svg = (
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" '
            'stroke="black" stroke-width="1.8" stroke-linecap="round" '
            f'stroke-linejoin="round">{path}</svg>'
        )
        url = f'url("data:image/svg+xml,{quote(svg)}")'
        rules.append(
            f".ep-icon-{name}{{-webkit-mask:{url} center/contain no-repeat;"
            f"mask:{url} center/contain no-repeat}}"
        )

    return "\n".join(rules)


def inject_css():

    css = STYLES_PATH.read_text(encoding="utf-8")

    st.markdown(f"<style>{css}\n{_icon_css()}</style>", unsafe_allow_html=True)


def pill(label, variant="neutral"):
    """Indicador compacto con punto de estado: ok, warn, error, info, neutral."""

    return (
        f'<span class="ep-pill ep-{variant}">'
        f'<span class="ep-dot"></span>{escape(str(label))}</span>'
    )


def page_header(title, subtitle="", pills=()):

    pills_html = "".join(pill(label, variant) for label, variant in pills)

    st.html(
        '<div class="ep-page-header">'
        f"<div><h1>{escape(title)}</h1>"
        f"<p>{escape(subtitle)}</p></div>"
        f'<div class="ep-pills">{pills_html}</div>'
        "</div>"
    )


def section(title, description=""):

    description_html = f"<p>{escape(description)}</p>" if description else ""

    st.html(f'<div class="ep-section"><h2>{escape(title)}</h2>{description_html}</div>')


def kpi_card(label, value, unit="", caption="", variant="neutral", icon_name="bolt"):
    """Devuelve el HTML de una tarjeta de indicador."""

    unit_html = f'<span class="ep-unit">{escape(str(unit))}</span>' if unit else ""

    return (
        f'<div class="ep-kpi ep-kpi-{variant}">'
        '<div class="ep-kpi-head">'
        f'<span class="ep-kpi-label">{escape(str(label))}</span>'
        f'<span class="ep-kpi-icon">{icon(icon_name)}</span>'
        "</div>"
        f'<div class="ep-kpi-value">{escape(str(value))}{unit_html}</div>'
        f'<div class="ep-kpi-caption">{escape(str(caption))}</div>'
        "</div>"
    )


def kpi_grid(cards, min_width=210):
    """Rejilla responsive: se adapta del escritorio al móvil sin columnas fijas."""

    st.html(
        f'<div class="ep-kpi-grid" style="--ep-min:{min_width}px">'
        + "".join(kpi_card(**card) for card in cards)
        + "</div>"
    )


def info_list(rows):
    """Lista de pares etiqueta/valor dentro de una tarjeta."""

    items = "".join(
        f'<div class="ep-info-row"><span>{escape(str(label))}</span>'
        f"<strong>{escape(str(value))}</strong></div>"
        for label, value in rows
    )

    return f'<div class="ep-info-list">{items}</div>'


def card(title, body_html, icon_name=None):

    icon_html = (
        f'<span class="ep-card-icon">{icon(icon_name, 16)}</span>' if icon_name else ""
    )

    st.html(
        '<div class="ep-card">'
        f'<div class="ep-card-title">{icon_html}{escape(title)}</div>'
        f"{body_html}</div>"
    )


def empty_state(title, text, icon_name="bolt"):

    st.html(
        '<div class="ep-empty">'
        f'<div class="ep-empty-icon">{icon(icon_name, 26)}</div>'
        f'<div class="ep-empty-title">{escape(title)}</div>'
        f'<div class="ep-empty-text">{escape(text)}</div>'
        "</div>"
    )


def data_freshness(history):
    """Disponibilidad de datos reales a partir del histórico cargado.

    ENTSO-E publica la demanda con ~2 h de retraso; por encima de 6 h
    no queda horizonte útil para predecir.
    """

    if history is None or history.empty:
        return {
            "variant": "error",
            "label": "Sin datos de ENTSO-E",
            "delay_hours": None,
            "last_observation": None,
            "records": 0,
            "interpolated": 0,
        }

    last = pd.to_datetime(history["datetime_utc"], utc=True).max()

    now_hour = pd.Timestamp.now(tz="UTC").floor("h")

    delay = int((now_hour - last) / pd.Timedelta(hours=1))

    if delay <= 3:
        variant, label = "ok", f"Datos al día · retraso {delay} h"
    elif delay < 6:
        variant, label = "warn", f"Datos con retraso · {delay} h"
    else:
        variant, label = "error", f"Datos desactualizados · {delay} h"

    interpolated = (
        int(history["contains_interpolation"].sum())
        if "contains_interpolation" in history.columns
        else 0
    )

    return {
        "variant": variant,
        "label": label,
        "delay_hours": delay,
        "last_observation": last,
        "records": len(history),
        "interpolated": interpolated,
    }


SERVICE_STATES = {
    "starting": ("Servicio iniciando", "info"),
    "running": ("Servicio procesando", "info"),
    "waiting": ("Servicio activo", "ok"),
    "error": ("Error en el último ciclo", "error"),
    "stopped": ("Servicio detenido", "neutral"),
    "unresponsive": ("Servicio sin respuesta", "error"),
}


def service_pill_state(status):

    if status is None:
        return "Servicio no inicializado", "neutral"

    return SERVICE_STATES.get(
        status.get("effective_status"),
        ("Estado desconocido", "neutral"),
    )


def freshness_caption(freshness):

    if freshness["last_observation"] is None:
        return "Sin observaciones disponibles"

    age = (pd.Timestamp.now(tz="UTC") - freshness["last_observation"]).total_seconds()

    return (
        "Última observación "
        f"{format_local(freshness['last_observation'], '%d/%m %H:%M')}"
        f" · hace {format_age(age)}"
    )
