"""Shared exception types (FROZEN - part of the integration contract, v1)."""


class SearchEngineError(Exception):
    """Base class for every project-specific error."""


class IndexNotFoundError(SearchEngineError):
    """Index directory or one of its required files is missing."""


class FormatVersionError(SearchEngineError):
    """On-disk index_version / tokenizer_version does not match the code."""


class DatasetParseError(SearchEngineError):
    """Input XML is malformed or missing required attributes."""


class InvalidQueryError(SearchEngineError):
    """Query is empty / contains no indexable tokens (API -> HTTP 422)."""


class DocumentNotFoundError(SearchEngineError):
    """Requested doc_id does not exist (API -> HTTP 404)."""
