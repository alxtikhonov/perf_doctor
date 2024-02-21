"""Load-test result parsers."""

from perf_doctor.ingestion.loadtest.base import LoadTestParser, UnsupportedLoadTestFormat
from perf_doctor.ingestion.loadtest.k6_json import K6JsonParser
from perf_doctor.ingestion.loadtest.locust_csv import LocustCsvParser

_PARSERS: dict[str, type[LoadTestParser]] = {
    "locust_csv": LocustCsvParser,
    "k6_json": K6JsonParser,
}


def get_parser(format_name: str) -> LoadTestParser:
    """Return a parser instance for the given logical format name."""
    try:
        parser_cls = _PARSERS[format_name]
    except KeyError as exc:
        raise UnsupportedLoadTestFormat(
            f"Unsupported load-test format {format_name!r}. "
            f"Supported: {sorted(_PARSERS)}"
        ) from exc
    return parser_cls()


__all__ = ["LoadTestParser", "UnsupportedLoadTestFormat", "get_parser"]
