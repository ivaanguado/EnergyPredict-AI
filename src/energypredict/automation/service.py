import argparse
import logging
import time

from energypredict.automation.service_lock import (
    acquire_service_lock,
    ServiceAlreadyRunningError,
)

from energypredict.automation.scheduler import (
    run_automatic_cycle,
)

from energypredict.storage.service_repository import (
    mark_service_started,
    mark_cycle_started,
    mark_cycle_success,
    mark_cycle_error,
    update_heartbeat,
    mark_service_stopped,
)

from energypredict.exporting.powerbi_exporter import (
    export_powerbi_data,
)

DEFAULT_INTERVAL = 300
HEARTBEAT_INTERVAL = 15

logger = logging.getLogger("energypredict.service")


def configure_logging():
    logging.basicConfig(
        level=logging.INFO,
        format=(
            "%(asctime)s | "
            "%(levelname)s | "
            "%(message)s"
        ),
        datefmt="%Y-%m-%d %H:%M:%S",
    )


def execute_cycle():
    start_time = time.monotonic()

    logger.info("Iniciando ciclo automático.")

    results = run_automatic_cycle()

    evaluation = results["evaluation"]
    generation = results["generation"]

    elapsed = time.monotonic() - start_time

    logger.info(
        "Registros históricos almacenados: %s",
        results["history_saved"],
    )

    logger.info(
        "Observaciones procesadas: %s",
        evaluation["observations_saved"],
    )

    logger.info(
        "Predicciones evaluadas: %s",
        evaluation["predictions_evaluated"],
    )

    logger.info(
        "Nuevas predicciones: %s",
        generation["saved_predictions"],
    )

    logger.info(
        "Duplicados evitados: %s",
        generation["skipped_predictions"],
    )

    logger.info(
        "Ciclo completado en %.2f segundos.",
        elapsed,
    )

    return results, elapsed

def export_powerbi_snapshot():
    """Actualiza los archivos destinados a Power BI."""

    try:

        results = export_powerbi_data()

        logger.info(
            "Exportación Power BI completada."
        )

        for name, information in results["files"].items():

            logger.info(
                "Power BI | %s.csv | %s registros",
                name,
                information["rows"],
            )

        return True

    except Exception as error:

        logger.warning(
            "No se pudo completar la exportación Power BI: %s",
            type(error).__name__,
        )

        logger.warning(
            "El servicio autónomo continuará funcionando."
        )

        return False

def wait_with_heartbeat(wait_seconds):
    """Espera manteniendo actualizada la señal de actividad."""

    deadline = time.monotonic() + wait_seconds

    while True:
        remaining = deadline - time.monotonic()

        if remaining <= 0:
            break

        time.sleep(
            min(HEARTBEAT_INTERVAL, remaining)
        )

        update_heartbeat()


def run_service(interval=DEFAULT_INTERVAL, once=False):
    if interval <= 0:
        raise ValueError(
            "El intervalo debe ser mayor que cero."
        )

    logger.info("=" * 50)
    logger.info("ENERGYPREDICT AI - SERVICIO AUTÓNOMO")
    logger.info("=" * 50)

    logger.info(
        "Intervalo de actualización: %s segundos.",
        interval,
    )

    logger.info(
        "Intervalo de heartbeat: %s segundos.",
        HEARTBEAT_INTERVAL,
    )

    cycle_number = 0
    service_started = False

    try:
        mark_service_started(interval)
        service_started = True

        logger.info(
            "Estado inicial registrado en SQLite."
        )

        while True:
            cycle_number += 1
            cycle_start = time.monotonic()

            logger.info(
                "Ejecutando ciclo número %s.",
                cycle_number,
            )

            try:
                mark_cycle_started()

                results, duration = execute_cycle()

                mark_cycle_success(
                    results=results,
                    duration_seconds=duration,
                )

                logger.info(
                    "Resultados del ciclo guardados."
                )

                export_powerbi_snapshot()

            except Exception as error:
                logger.error(
                    "Error durante el ciclo: %s",
                    type(error).__name__,
                )

                mark_cycle_error(error)

                if once:
                    return 1

                logger.warning(
                    "El servicio continuará "
                    "en el siguiente ciclo."
                )

            if once:
                return 0

            elapsed = time.monotonic() - cycle_start

            wait_time = max(
                0,
                interval - elapsed,
            )

            logger.info(
                "Próximo ciclo en %.1f segundos.",
                wait_time,
            )

            wait_with_heartbeat(wait_time)

    except KeyboardInterrupt:
        logger.info(
            "Interrupción solicitada por el usuario."
        )

        return 0

    except Exception as error:
        logger.error(
            "Error crítico del servicio: %s",
            type(error).__name__,
        )

        return 1

    finally:
        if service_started:
            try:
                mark_service_stopped()

                logger.info(
                    "Estado de detención registrado."
                )
                
                export_powerbi_snapshot()

            except Exception as error:
                logger.error(
                    "No se pudo registrar la detención: %s",
                    type(error).__name__,
                )

        logger.info("Servicio finalizado.")


def main():
    parser = argparse.ArgumentParser(
        description=(
            "Servicio autónomo de EnergyPredict AI."
        )
    )

    parser.add_argument(
        "--interval",
        type=int,
        default=DEFAULT_INTERVAL,
        help="Intervalo entre ciclos en segundos.",
    )

    parser.add_argument(
        "--once",
        action="store_true",
        help="Ejecutar un único ciclo y finalizar.",
    )

    args = parser.parse_args()

    if args.interval <= 0:
        parser.error(
            "El intervalo debe ser mayor que cero."
        )

    configure_logging()

    try:
        with acquire_service_lock():
            logger.info(
                "Bloqueo exclusivo adquirido."
            )

            return run_service(
                interval=args.interval,
                once=args.once,
            )

    except ServiceAlreadyRunningError:
        logger.error(
            "Ya existe una instancia activa "
            "del servicio autónomo."
        )

        logger.error(
            "No se iniciará una segunda instancia."
        )

        return 1


if __name__ == "__main__":
    raise SystemExit(main())