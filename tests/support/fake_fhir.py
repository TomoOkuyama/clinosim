"""A FHIR server in memory for the loader tests: it keeps what transaction Bundles PUT and DELETE."""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Any


class MemoryFhir:
    """Stores resources by ``Type/id``.

    ``refuse_after`` (when set) is the number of further Bundles that are accepted; every later one is refused and
    changes nothing, as a server that goes down in the middle of a load.
    """

    def __init__(self) -> None:
        self.store: dict[str, str] = {}
        self.refuse_after: int | None = None
        self.bundles = 0
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def _answer(self, status: int, payload: Any) -> None:
                data = json.dumps(payload).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/fhir+json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_POST(self) -> None:  # noqa: N802
                bundle = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                if outer.refuse_after is not None:
                    if outer.refuse_after <= 0:
                        return self._answer(500, {"resourceType": "OperationOutcome", "issue": []})
                    outer.refuse_after -= 1
                outer.bundles += 1
                self._answer(200, outer.apply(bundle))

            def do_DELETE(self) -> None:  # noqa: N802
                outer.store.pop(self.path.removeprefix("/fhir/"), None)
                self._answer(200, {})

            def log_message(self, *a: Any) -> None:
                pass

        self.httpd = HTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.httpd.server_address[1]}/fhir"

    def apply(self, bundle: dict[str, Any]) -> dict[str, Any]:
        """Apply the entries of a transaction Bundle and return its response Bundle."""
        for entry in bundle["entry"]:
            url = entry["request"]["url"]
            if entry["request"]["method"] == "PUT":
                resource = dict(entry["resource"])
                resource.get("meta", {}).pop("lastUpdated", None)
                self.store[url] = json.dumps(resource, sort_keys=True, ensure_ascii=False)
            else:
                self.store.pop(url, None)
        answers = [{"response": {"status": "200 OK"}} for _ in bundle["entry"]]
        return {"resourceType": "Bundle", "type": "transaction-response", "entry": answers}

    def __enter__(self) -> MemoryFhir:
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        return self

    def __exit__(self, *a: Any) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()
