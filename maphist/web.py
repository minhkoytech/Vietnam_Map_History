"""HTTP GET with retries, standard library only."""

import time
import urllib.error
import urllib.request

RETRY_STATUS = {429, 500, 502, 503, 504}
USER_AGENT = "osm-history-pipeline/0.1"


class StatusError(RuntimeError):
    """The server answered, with an error status that retrying will not change."""

    def __init__(self, url: str, status: int, detail: str) -> None:
        super().__init__(f"GET {url} failed: {status} {detail}")
        self.status = status


def get(url: str, attempts: int = 6, wait: float = 2.0) -> bytes:
    """Return the body of `url`. Retry what may pass on its own, fail at once on the rest.

    The waits add up to 62 seconds.
    """
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    for attempt in range(1, attempts + 1):
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                return response.read()
        except urllib.error.HTTPError as error:
            if error.code not in RETRY_STATUS or attempt == attempts:
                detail = error.read()[:300].decode("utf-8", "replace")
                raise StatusError(url, error.code, detail) from error
        except (urllib.error.URLError, TimeoutError, ConnectionError) as error:
            if attempt == attempts:
                raise RuntimeError(f"GET {url} failed: {error}") from error
        time.sleep(wait * 2 ** (attempt - 1))
    raise AssertionError("unreachable")
