import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlencode, urlsplit
from urllib.request import ProxyHandler, Request, build_opener


class Problem(Exception):
    def __init__(self, status, code, message, details=None):
        super().__init__(message)
        self.status = status
        self.code = code
        self.details = details

    def response(self):
        body = {'error': self.code, 'message': str(self)}
        if self.details is not None:
            body['details'] = self.details
        return body


def encode(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True,
                      separators=(',', ':'), allow_nan=False)


def _reject_constant(value):
    raise ValueError(f'invalid JSON number {value}')


def decode(value):
    return json.loads(value, parse_constant=_reject_constant)


def fields(value, required=(), optional=()):
    if not isinstance(value, dict):
        raise Problem(400, 'invalid_fields', 'Expected an object')
    missing = set(required) - value.keys()
    extra = value.keys() - set(required) - set(optional)
    if missing or extra:
        raise Problem(400, 'invalid_fields', 'Unexpected request fields',
                      {'missing': sorted(missing), 'extra': sorted(extra)})


def text(value, field):
    if not isinstance(value, str) or not value.strip():
        raise Problem(400, 'invalid_text', f'{field} must be a nonempty string')
    return value


def position(value, field):
    if type(value) is not int or value < 1:
        raise Problem(400, 'invalid_position', f'{field} must be a positive integer')
    return value


def local_url(value):
    try:
        parsed = urlsplit(value)
        port = parsed.port
    except ValueError:
        port = None
    if not port or parsed.scheme != 'http' or parsed.netloc != f'127.0.0.1:{port}' or (
        parsed.path not in ('', '/') or parsed.query or parsed.fragment
    ):
        raise ValueError('Expected a peer URL of the form http://127.0.0.1:PORT')
    return f'http://127.0.0.1:{port}'


def json_call(base, method, path, *, params=None, body=None):
    url = local_url(base) + path
    if params is not None:
        url += '?' + urlencode(params)
    data = None if body is None else encode(body).encode('utf-8')
    request = Request(url, method=method, data=data,
                      headers={'Content-Type': 'application/json; charset=utf-8'})
    opener = build_opener(ProxyHandler({}))
    try:
        with opener.open(request, timeout=5) as response:
            return decode(response.read().decode('utf-8'))
    except HTTPError as error:
        with error:
            try:
                failure = decode(error.read().decode('utf-8'))
                problem = Problem(error.code, failure['error'], failure['message'],
                                  failure.get('details'))
            except (ValueError, KeyError, TypeError, AttributeError):
                problem = Problem(503, 'peer_unavailable', 'Invalid peer error response')
        raise problem from error
    except (URLError, OSError, ValueError) as error:
        raise Problem(503, 'peer_unavailable', 'Peer did not return a JSON response') from error


def make_server(port, route):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            return

        def _input(self, query):
            if self.command == 'GET':
                parsed = parse_qs(query, keep_blank_values=True)
                if any(len(values) != 1 for values in parsed.values()):
                    raise Problem(400, 'invalid_fields', 'Repeated query parameter')
                return {name: values[0] for name, values in parsed.items()}
            if query:
                raise Problem(400, 'invalid_fields', 'POST fields belong in the JSON body')
            try:
                size = int(self.headers.get('Content-Length', '0'))
                if size <= 0:
                    raise ValueError('empty body')
                if size > 1024 * 1024:
                    raise Problem(413, 'body_too_large', 'JSON body exceeds one MiB')
                return decode(self.rfile.read(size).decode('utf-8'))
            except ValueError as error:
                raise Problem(400, 'invalid_json', 'Expected a UTF-8 JSON body') from error

        def _handle_json(self):
            try:
                parsed = urlsplit(self.path)
                data = self._input(parsed.query)
                result = route(self.command, parsed.path, data)
                status = 200
            except Problem as error:
                status, result = error.status, error.response()
            response = encode(result).encode('utf-8')
            self.send_response(status)
            self.send_header('Content-Type', 'application/json; charset=utf-8')
            self.send_header('Content-Length', str(len(response)))
            self.end_headers()
            self.wfile.write(response)

        do_GET = _handle_json
        do_POST = _handle_json

    return ThreadingHTTPServer(('127.0.0.1', port), Handler)
