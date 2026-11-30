import os
import sqlite3

from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory

import pandas as pd

from energypredict.storage.database import (
    DATABASE_PATH,
    PROJECT_ROOT,
)


EXPORT_DIR = (
    PROJECT_ROOT / "data" / "exports" / "powerbi"
)


EXPORT_QUERIES = {
    "predictions": """
        SELECT *
        FROM predictions
        ORDER BY generated_at_utc ASC, id ASC
    """,

    "observations": """
        SELECT *
        FROM observations
        ORDER BY datetime_utc ASC
    """,

    "recent_history": """
        SELECT *
        FROM recent_history
        ORDER BY datetime_utc ASC
    """,

    "service_status": """
        SELECT *
        FROM service_status
        ORDER BY id ASC
    """,
}


def read_export_data():
    """Recupera los datos de SQLite en modo solo lectura."""

    if not DATABASE_PATH.exists():
        raise FileNotFoundError(
            "No se encuentra la base de datos de EnergyPredict."
        )

    database_uri = (
        DATABASE_PATH.resolve().as_uri() + "?mode=ro"
    )

    connection = sqlite3.connect(
        database_uri,
        uri=True,
        timeout=30,
    )

    datasets = {}

    try:

        # Mantener una lectura coherente de todas las tablas
        connection.execute("BEGIN")

        for name, query in EXPORT_QUERIES.items():

            datasets[name] = pd.read_sql_query(
                query,
                connection,
            )

        connection.commit()

        return datasets

    finally:
        connection.close()


def export_powerbi_data(output_dir=None):
    """Exporta los conjuntos de datos para Power BI."""

    if output_dir is None:
        output_dir = EXPORT_DIR

    output_dir = Path(output_dir)

    output_dir.mkdir(
        parents=True,
        exist_ok=True,
    )

    datasets = read_export_data()

    exported_files = {}

    # Preparar todos los archivos antes de reemplazarlos
    with TemporaryDirectory(
        prefix=".powerbi_",
        dir=output_dir,
    ) as temporary_dir:

        temporary_dir = Path(temporary_dir)

        for name, data in datasets.items():

            filename = f"{name}.csv"

            temporary_path = (
                temporary_dir / filename
            )

            data.to_csv(
                temporary_path,
                index=False,
                encoding="utf-8-sig",
                sep=",",
                decimal=".",
                na_rep="",
            )

        # Reemplazar los archivos definitivos
        for name, data in datasets.items():

            filename = f"{name}.csv"

            final_path = output_dir / filename

            os.replace(
                temporary_dir / filename,
                final_path,
            )

            exported_files[name] = {
                "path": str(final_path),
                "rows": len(data),
                "columns": len(data.columns),
            }

    return {
        "exported_at_utc": datetime.now(
            timezone.utc
        ).isoformat(),
        "output_directory": str(output_dir),
        "files": exported_files,
    }


def main():

    print("=" * 60)
    print("ENERGYPREDICT AI - EXPORTADOR POWER BI")
    print("=" * 60)

    results = export_powerbi_data()

    print(
        "\nExportación completada correctamente."
    )

    print(
        f"\nDirectorio: {results['output_directory']}"
    )

    print(
        f"Fecha UTC: {results['exported_at_utc']}"
    )

    print("\nArchivos generados:")
    print("-" * 60)

    for name, information in results["files"].items():

        print(f"\n{name}.csv")

        print(
            f"  Registros: {information['rows']}"
        )

        print(
            f"  Columnas: {information['columns']}"
        )

    print("\n" + "=" * 60)


if __name__ == "__main__":
    main()