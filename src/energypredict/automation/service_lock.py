from contextlib import contextmanager

from filelock import FileLock, Timeout

from energypredict.storage.database import DATABASE_DIR


LOCK_PATH = DATABASE_DIR / "energypredict_service.lock"


class ServiceAlreadyRunningError(RuntimeError):
    """Indica que otra instancia mantiene el bloqueo."""


@contextmanager
def acquire_service_lock():
    """Adquiere un bloqueo exclusivo para el servicio."""

    DATABASE_DIR.mkdir(
        parents=True,
        exist_ok=True,
    )

    lock = FileLock(
        str(LOCK_PATH),
        timeout=0,
    )

    try:
        lock.acquire()

    except Timeout:
        raise ServiceAlreadyRunningError(
            "Ya existe una instancia activa "
            "del servicio autónomo."
        ) from None

    try:
        yield

    finally:
        lock.release()


if __name__ == "__main__":
    try:
        with acquire_service_lock():
            print("Bloqueo adquirido correctamente.")
            print(f"Ubicación: {LOCK_PATH}")

    except ServiceAlreadyRunningError as error:
        print(error)
        raise SystemExit(1)

    print("Bloqueo liberado correctamente.")