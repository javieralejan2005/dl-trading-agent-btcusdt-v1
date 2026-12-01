from datetime import UTC, datetime

from app.servicio import proxima_ejecucion


def test_ejecucion_diaria_tras_cierre_utc_con_margen() -> None:
    assert proxima_ejecucion(datetime(2026, 12, 1, 0, 2, tzinfo=UTC), 5) == datetime(
        2026, 12, 1, 0, 5, tzinfo=UTC
    )
    assert proxima_ejecucion(datetime(2026, 12, 1, 0, 5, tzinfo=UTC), 5) == datetime(
        2026, 12, 2, 0, 5, tzinfo=UTC
    )
    assert proxima_ejecucion(datetime(2026, 12, 1, 13, 0, tzinfo=UTC), 30) == datetime(
        2026, 12, 2, 0, 30, tzinfo=UTC
    )
