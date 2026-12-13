-- coding: utf-8 --

# anywsgi-py

quick and dirty use any available WSGI server for running from command line

  * https://pypi.org/project/anywsgi/
  * https://github.com/clach04/anywsgi-py

## Getting Started

### Regular install

    pip install anywsgi

### Without a source code checkout

Picking up the latest version

    pip uninstall anywsgi; python -m pip install --upgrade git+https://github.com/clach04/anywsgi-py.git
    pip install waitress  # optional, recommended. NOTE http only, see HTTPS section

### From a source code checkout

    # pip uninstall anywsgi
    # python -m pip install -r requirements.txt
    # TODO requirements_optional.txt
    python -m pip install -e .
    pip install waitress  # optional, recommended. NOTE http only, see HTTPS section


### Hello World Demo

```python
import os
import sys

import anywsgi
from anywsgi import DEFAULT_LISTEN_ADDRESS, DEFAULT_SERVER_PORT


def application(environ, start_response):
    start_response('200 OK',[('Content-type','text/html')])
    return [b'<html><body>Hello World!</body></html>']  # NOTE Python 3 requires this to be bytes, i.e. an iterator of bytes


print('Python %s on %s' % (sys.version, sys.platform))
listen_address = os.environ.get('LISTEN_ADDRESS', DEFAULT_LISTEN_ADDRESS)
server_port = int(os.environ.get('LISTEN_PORT', DEFAULT_SERVER_PORT))

anywsgi.my_start_server(application, listen_address=listen_address, listen_port=server_port)
```

<details>
<summary>
Hello World Fallback Demo
</summary>

```python
import os
import sys

# Try importing anywsgi, fall back to standard defaults if unavailable
try:
    #raise ImportError  # force failure for debug/testing
    import anywsgi  # from https://github.com/clach04/anywsgi-py
    from anywsgi import DEFAULT_LISTEN_ADDRESS, DEFAULT_SERVER_PORT
except ImportError:
    anywsgi = None
    # Provide standard defaults since anywsgi constants are missing
    DEFAULT_LISTEN_ADDRESS = '127.0.0.1'
    DEFAULT_SERVER_PORT = 8000


def application(environ, start_response):
    start_response('200 OK', [('Content-type', 'text/html')])
    return [b'<html><body>Hello World!</body></html>']  # NOTE Python 3 requires this to be bytes, i.e. an iterator of bytes


print('Python %s on %s' % (sys.version, sys.platform))
listen_address = os.environ.get('LISTEN_ADDRESS', DEFAULT_LISTEN_ADDRESS)
server_port = int(os.environ.get('LISTEN_PORT', DEFAULT_SERVER_PORT))

# Start the server using whichever backend is available
if anywsgi:
    anywsgi.my_start_server(application, listen_address=listen_address, listen_port=server_port)
else:
    from wsgiref.simple_server import make_server

    print("Starting wsgiref HTTP server on http://%s:%d ..." % (listen_address, server_port))
    httpd = make_server(listen_address, server_port, application)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nServer stopped by user.")
```
</details>

## HTTPS

anywsgi's preferred server, waitress, serves plain http only - it has no TLS
support of its own. The normal recommendation is to run anywsgi behind a
reverse proxy (nginx, IIS, Apache, Caddy, ...) that terminates TLS for you.

If you really need direct https "in a pinch", anywsgi supports two TLS
capable options, both tested with certs generated with
[mkcert](https://github.com/filosottile/mkcert) (`localhost.pem` +
`localhost-key.pem`):

  * wsgiref (stdlib fallback) - always available, single code path, fine for
    a quick demo
  * cheroot - `pip install cheroot`, production grade threaded server

TLS is opt-in for both. Environment variables mirror
[dumb_https_server](https://github.com/clach04/dumb_https_server)
(`CERT_FILE` / `KEY_FILE`):

| Variable   | Meaning                                                       |
|------------|---------------------------------------------------------------|
| `CERT_FILE`| TLS only starts when this is set; no default cert path       |
| `KEY_FILE` | Optional; when unset the key is assumed bundled in the cert  |

### wsgiref https example

NOTE anywsgi picks the best *available* server, so to exercise the wsgiref
fallback you must make sure neither waitress nor cheroot is importable
(uninstall them, or use an environment without them).

Force the stdlib fallback, then:

Windows, cmd.exe:

    set CERT_FILE=..\certs\mkcert\localhost.pem
    set KEY_FILE=..\certs\mkcert\localhost-key.pem
    py -3 -m anywsgi

posix shell:

    env CERT_FILE=../certs/mkcert/localhost.pem KEY_FILE=../certs/mkcert/localhost-key.pem python3 -m anywsgi

Then `curl -k https://localhost:8080/` (or open in a browser) should return
the demo page over TLS, and the app's environ will report
`wsgi.url_scheme = 'https'`.

### cheroot https example

    pip install cheroot

    set CERT_FILE=..\certs\mkcert\localhost.pem
    set KEY_FILE=..\certs\mkcert\localhost-key.pem
    py -3 -m anywsgi

Tested with cheroot 11.1.2 (see comment in `anywsgi/__init__.py`; cheroot's
API has a history of drift). If `CERT_FILE` is missing or unreadable,
cheroot's SSL adapter raises at startup.

### Fail fast, fail loud

If `CERT_FILE` is set but the server anywsgi would pick cannot do TLS
(waitress selected while cheroot is merely installed, for example), anywsgi
exits with an error before binding any port. It never silently serves plain
http when https was requested.

### Choosing the server explicitly

By default anywsgi picks the best *available* server from its built-in
preference order (waitress, werkzeug, cheroot, cherrypy, bjoern, meinheld,
wsgiref). Two ways to override that:

  * environment variable `ANYWSGI_PREFER` - a comma-separated ordered list:
    `ANYWSGI_PREFER=cheroot python3 -m anywsgi`
  * keyword argument `prefer=` on `my_start_server()` - a comma-separated
    string or a list of names:
    `anywsgi.my_start_server(app, prefer='cheroot')`

The list IS the preference order: the first named server that is installed
runs, and selection never falls back to a server the list does not name.
A single name is a strict pin. If none of the named servers is importable,
anywsgi exits with an error. Names are matched exactly (lowercase); blank
values are treated as unset. The keyword argument wins over the env var.

Examples:

    ANYWSGI_PREFER=cheroot, wsgiref python3 -m anywsgi
    ANYWSGI_PREFER=wsgiref py -3 -m anywsgi

    anywsgi.my_start_server(application, listen_address=listen_address,
                            listen_port=server_port, prefer=['cheroot'])

The TLS `CERT_FILE` guard above applies to whichever server the prefer list
actually selects - pinning to a non-TLS server while `CERT_FILE` is set still
exits with an error.

When HTTPS is the goal, a common pin is `cheroot` (or `wsgiref`) - see the
HTTPS section above.


### Tested-with notes

  * Python 3.14.7, waitress 3.0.2, cheroot 11.1.2, Windows
  * Commands above run from a source checkout of this repo, serving the
    built-in demo app (`python -m anywsgi`)
  * Future candidates not yet tested with TLS: Gunicorn, CherryPy (both
    already named in `anywsgi/__init__.py`; cherrypy has commented-out SSL
    settings ready in its branch)
