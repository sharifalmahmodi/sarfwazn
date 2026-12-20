"""Python SDK client for a running SarfWazn server."""
import json
import urllib.request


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
        return self._call("POST", "/api/plan", {
            "corridor": corridor, "needs": needs or [200.0] * 12,
            "lam": lam, "max_batch": max_batch,
            "constraints": constraints or {}, "cap": cap})

    def sdg(self, amount=200.0):
        return self._call("POST", "/api/sdg", {"amount": amount})

    def corridors(self, amount=200.0):
        return self._call("POST", "/api/corridors", {"amount": amount})
