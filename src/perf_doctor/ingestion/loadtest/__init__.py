"""Load-test result parsers."""

from perf_doctor.ingestion.loadtest.base import LoadTestParser, UnsupportedLoadTestFormatError
from perf_doctor.ingestion.loadtest.k6_json import K6JsonParser
from perf_doctor.ingestion.loadtest.locust_csv import LocustCsvParser

_PARSERS: dict[str, type[LoadTestParser]] = {
    "locust_csv": LocustCsvParser,
    "k6_json": K6JsonParser,
}


def get_parser(format_name: str, *, bucket_seconds: int = 1) -> LoadTestParser:
    """Return a parser instance for the given logical format name.

    ``bucket_seconds`` only affects the raw-point k6 parser; Locust CSV is
    already aggregated by Locust and ignores it.
    """
    try:
        parser_cls = _PARSERS[format_name]
    except KeyError as exc:
        raise UnsupportedLoadTestFormatError(
            f"Unsupported load-test format {format_name!r}. Supported: {sorted(_PARSERS)}"
        ) from exc
    if format_name == "k6_json":
        return K6JsonParser(bucket_seconds=bucket_seconds)
    return parser_cls()


__all__ = ["LoadTestParser", "UnsupportedLoadTestFormatError", "get_parser"]
