"""Bounded, same-origin safeguards for the local-only development server."""
import collections
import json
import math
import threading
import time
from http.server import ThreadingHTTPServer
from urllib.request import HTTPRedirectHandler

CSP = "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def strict_json(data):
    def pairs(values):
        result = {}
        for key, value in values:
            if key in result:
                raise ValueError("Duplicate JSON keys")
            result[key] = value
        return result
    def constant(_):
        raise ValueError("Non-finite JSON number")
    result = json.loads(data, object_pairs_hook=pairs, parse_constant=constant)
    def check(value, depth=0):
        if depth > 20: raise ValueError("JSON nesting too deep")
        if isinstance(value, dict):
            for item in value.values(): check(item, depth+1)
        elif isinstance(value, list):
            for item in value: check(item, depth+1)
        elif isinstance(value,float) and not math.isfinite(value):
            raise ValueError("Non-finite JSON number")
    check(result)
    return result


class LocalServer(ThreadingHTTPServer):
    """One local operator; at most 16 handler threads and 120 mutations/minute."""
    daemon_threads = True
    request_queue_size = 16

    def __init__(self, *args, **kwargs):
        self.slots = threading.BoundedSemaphore(16)
        self.rate_lock = threading.Lock()
        self.rates = {"write": collections.deque(), "read": collections.deque()}
        super().__init__(*args, **kwargs)

    def admit(self, write):
        now = time.monotonic()
        with self.rate_lock:
            queue = self.rates["write" if write else "read"]
            while queue and queue[0] < now-60: queue.popleft()
            if len(queue) >= (120 if write else 600): return False
            queue.append(now)
            return True

    def process_request(self, request, client_address):
        if not self.slots.acquire(blocking=False):
            try: request.sendall(b"HTTP/1.0 503 Service Unavailable\r\nConnection: close\r\nRetry-After: 2\r\nContent-Length: 0\r\n\r\n")
            finally: self.shutdown_request(request)
            return
        try: super().process_request(request, client_address)
        except BaseException:
            self.slots.release()
            raise

    def process_request_thread(self, request, client_address):
        try: super().process_request_thread(request, client_address)
        finally: self.slots.release()
