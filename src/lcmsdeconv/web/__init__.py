"""The browser front end's Python side: a session that reads a run, processes it as
``lcmsdeconv process`` does and hands back plain data (:mod:`lcmsdeconv.web.api`), and the
result bundle the page shows and saves (:mod:`lcmsdeconv.web.bundle`).

Nothing here changes what ``lcmsdeconv process`` computes or writes: the session calls the same
functions in the same order, and the bundle carries the native files' text as written.
"""

from .api import Session, WebError, error_info  # noqa: F401
from .bundle import SCHEMA, build_bundle  # noqa: F401
