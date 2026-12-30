"""Python SDK client for a running SarfWazn server."""
import json
import urllib.request

from .request import (MAX_BATCH_MONTHS, finite_number,
                      parse_constraints, parse_needs, whole_number)


class SarfWaznClient:
    def __init__(self, base_url="http://127.0.0.1:8766", token=None):
        self.base_url = base_url.rstrip("/")
        self.token = token

    def _call(self, method, path, body=None):
        req = urllib.request.Request(
            self.base_url + path, method=method,
            data=json.dumps(body).encode() if body is not None else None,
            headers={"Content-Type": "application/json",
                     **({"Authorization": f"Bearer {self.token}"} if self.token else {})})
        with urllib.request.urlopen(req, timeout=30) as resp:
            return json.loads(resp.read())

    def health(self):
        return self._call("GET", "/health")

    def plan(self, corridor, needs=None, lam=0.005, max_batch=3,
             constraints=None, cap=None):
        # 0.4.0: validate before sending; needs=[] is refused, never
        # silently replaced by the default year (pre-0.4.0 `or`).
        body = {
            "corridor": corridor,
            "needs": parse_needs(needs) if needs is not None else [200.0] * 12,
            "lam": finite_number("lam", lam, minimum=0.0),
            "max_batch": whole_number("max_batch", max_batch, minimum=1,
                                      maximum=MAX_BATCH_MONTHS),
            "constraints": constraints or {},
            "cap": (None if cap is None else
                    finite_number("cap", cap, minimum=0.0,
                                  exclusive_minimum=True)),
        }
        parse_constraints(body["constraints"])  # refuse typos client-side
        return self._call("POST", "/api/plan", body)

    def sdg(self, amount=200.0):
        return self._call("POST", "/api/sdg", {
            "amount": finite_number("amount", amount, minimum=0.0,
                                    exclusive_minimum=True)})

    def corridors(self, amount=200.0):
        return self._call("POST", "/api/corridors", {
            "amount": finite_number("amount", amount, minimum=0.0,
                                    exclusive_minimum=True)})
