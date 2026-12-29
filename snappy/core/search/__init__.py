"""Application search services independent of Qt."""

from .history import SearchSnapshot as SearchSnapshot
from .query import InvalidRegexError as InvalidRegexError
from .query import restore_query as restore_query
from .reports import SearchOutcome as SearchOutcome
