#!/usr/bin/env python
# -*- coding: us-ascii -*-
# vim:ts=4:sw=4:softtabstop=4:smarttab:expandtab
#
# anywsgi.py - Use any available WSGI server
# Copyright (C) 2024  Chris Clark
"""Quick and dirty WSGI runner

TODO Jython - modjy
TODO Jython - https://github.com/jythontools/fireside
TODO Gunicorn 'Green Unicorn
"""

try:
    # Python 3.8 and later
    # py3
    from html import escape as escape_html
except ImportError:
    # py2
    from cgi import escape as escape_html

import logging
import os
import platform
import ssl
import sys
import wsgiref
from wsgiref.simple_server import make_server

try:
    import bjoern  # https://pypi.org/project/bjoern/
    """NOTE appears to be missing a bunch of stuff, from environ:

        environ.get('CONTENT_TYPE'))
        environ.get('QUERY_STRING'))

    (Automatic) Response headers missing Date, bjoern does NOT include this by default, where as wsgiref does
    """
except ImportError:
    bjoern = None

try:
    import cheroot  # CherryPy Server https://cheroot.cherrypy.dev/en/latest/pkg/cheroot.wsgi/  - pip install cheroot
    import cheroot.wsgi
    from cheroot.ssl.builtin import BuiltinSSLAdapter as cheroot_BuiltinSSLAdapter
except ImportError:
    cheroot = None

try:
    import cherrypy
except ImportError:
    cherrypy = None

try:
    import meinheld  # https://github.com/mopemope/meinheld
except ImportError:
    meinheld = None

try:
    import waitress   # https://github.com/Pylons/waitress
except ImportError:
    waitress  = None

try:
    import werkzeug  # https://github.com/pallets/werkzeug/
    import werkzeug.serving
except ImportError:
    werkzeug = None


log = logging.getLogger(__name__)
logging.basicConfig()
log.setLevel(level=logging.INFO)
log.setLevel(level=logging.DEBUG)


# Canonical server names, in the built-in preference order. First importable
# one wins. Keep in sync with the selection chain in select_server() below.
KNOWN_SERVERS = ('waitress', 'werkzeug', 'cheroot', 'cherrypy', 'bjoern',
                 'meinheld', 'wsgiref')

# Which servers are actually importable, keyed by canonical name. Values
# are the module objects imported at the top of this file (None when that
# import failed). 'wsgiref' is stdlib and always importable. Keep the keys
# in sync with KNOWN_SERVERS.
SERVER_IMPORTS = {
    'waitress': waitress,
    'werkzeug': werkzeug,
    'cheroot': cheroot,
    'cherrypy': cherrypy,
    'bjoern': bjoern,
    'meinheld': meinheld,
    'wsgiref': wsgiref,
}

DEFAULT_SERVER_PORT = 8080
DEFAULT_LISTEN_ADDRESS = '127.0.0.1'

def force_bool(in_bool):
    """Force string value into a Python boolean value
    Everything is True with the exception of; false, off, and 0"""
    value = str(in_bool).lower()
    if value in ('false', 'off', '0'):
        return False
    else:
        return True

def to_bytes(in_str):
    # could choose to only encode for Python 3+
    return in_str.encode('utf-8')

def not_found(environ, start_response):
    """serves 404s."""
    #start_response('404 NOT FOUND', [('Content-Type', 'text/plain')])
    #return ['Not Found']
    start_response('404 NOT FOUND', [('Content-Type', 'text/html')])
    return [to_bytes('''<!DOCTYPE HTML PUBLIC "-//IETF//DTD HTML 2.0//EN">
<html><head>
<title>404 Not Found</title>
</head><body>
<h1>Not Found</h1>
<p>The requested URL /??????? was not found on this server.</p>
</body></html>''')]


def cutoff(s, n=100):
    if len(s) > n: return s[:n]+ '.. cut ..'
    return s


# A relatively simple WSGI application. It's going to print out the
# environment dictionary after being updated by setup_testing_defaults
def simple_app(environ, start_response):
    status = '200 OK'
    headers = [('Content-type', 'text/html; charset=utf-8')]

    start_response(status, headers)

    ret = []
    ret += [('Python %s on %s\n\n' % (sys.version, sys.platform)).encode('utf-8')]
    ret += ['web environ\n'.encode('utf-8')]
    ret += ["<table border='1'>".encode('utf-8')]
    ret += [("<tr><td>%s</td><td>%s</td></tr>\n" % (key, escape_html(cutoff(str(value))))).encode("utf-8")
           for key, value in environ.items()]
    ret += ["</table>".encode('utf-8')]

    ret += ['\n'.encode('utf-8')]
    ret += ['\n'.encode('utf-8')]
    ret += ['os environ\n'.encode('utf-8')]
    ret += ["<table border='1'>".encode('utf-8')]
    ret += [("<tr><td>%s</td><td>%s</td></tr>\n" % (key, escape_html(cutoff(str(value))))).encode("utf-8")
           for key, value in os.environ.items()]
    ret += ["</table>".encode('utf-8')]
    return ret


def parse_prefer(value, source):
    """Parse and validate a prefer list (ordered, comma-separated).

    value: string form ('cheroot, wsgiref') or list/tuple of strings.
    source: label for error messages ('env ANYWSGI_PREFER' or 'prefer=').

    Rules (fail loud everywhere):
      * exact lowercase server names, surrounding whitespace trimmed,
        one rule for both the env and keyword paths
      * blank / whitespace-only / comma-only value = treated as unset
      * unknown name = hard fail listing the known names
    TODO consider warn-and-skip for unknown names instead of hard fail.
    """
    if isinstance(value, str):
        entries = value.split(',')
    elif isinstance(value, (list, tuple)):
        entries = value
        source = '%s %r' % (source, list(value))  # display the raw list
    else:
        raise SystemExit(
            'anywsgi: %s must be a comma-separated string or a list of '
            'server names, not %s' % (source, type(value).__name__))
    prefer = []
    for entry in entries:
        name = entry.strip() if isinstance(entry, str) else entry
        if name == '':
            continue  # tolerate empty entries, e.g. 'cheroot,,wsgiref'
        if name not in KNOWN_SERVERS:
            raise SystemExit(
                'anywsgi: unknown server name %r in %s. Known servers: '
                '%s' % (name, source, ', '.join(KNOWN_SERVERS)))
        if name not in prefer:
            prefer.append(name)  # duplicates tolerated, first occurrence wins
    return prefer


def select_server(prefer=None):
    """Resolve which WSGI server will actually run.

    prefer: optional ordered list of acceptable servers (see parse_prefer).
      The list IS the order - selection never leaves it. A single name is
      a strict pin. Empty/None = the built-in preference order.

    Returns the chosen server name. Exits with an error when none of the
    preferred servers is importable.
    """
    if prefer:
        # Restrict to the caller's list and walk it in their order; never
        # fall back to a server the list does not name.
        for name in prefer:
            if SERVER_IMPORTS.get(name):
                return name
        raise SystemExit(
            'anywsgi: none of the requested servers are installed: %s. '
            'Install one, e.g. pip install %s' % (', '.join(prefer), prefer[0]))
    # Built-in preference order (unchanged behaviour when no override).
    for name in KNOWN_SERVERS:
        if SERVER_IMPORTS.get(name):
            return name
    return 'wsgiref'  # stdlib; unreachable in practice


def my_start_server(callable_app, listen_address=DEFAULT_LISTEN_ADDRESS, listen_port=DEFAULT_SERVER_PORT,
                    prefer=None):
    if listen_address == '':
        listen_address = '0.0.0.0'
    if listen_address == '0.0.0.0':
        local_ip = '127.0.0.1'
    else:
        local_ip = listen_address
    log.info('open : http://%s:%d', 'localhost', listen_port)
    log.info('open : http://%s:%d', local_ip, listen_port)
    log.info('open : http://%s:%d', platform.node(), listen_port)

    # TLS is opt-in: no cert env var set means plain http, matching the
    # contract documented in the README HTTPS section. Env vars mirror
    # dumb_https_server.py - CERT_FILE and optional KEY_FILE (when KEY_FILE
    # is unset the private key is assumed bundled in CERT_FILE). Unlike
    # dumb_https_server.py there is NO default cert path.
    cert_file = os.environ.get('CERT_FILE')
    key_file = os.environ.get('KEY_FILE')  # Optional if key is bundled in cert_file

    # Explicit server selection: prefer= keyword wins over the env var.
    # Env is read at call time so tests (and wrappers) can set it freely.
    if prefer is not None:
        env_prefer = None
        prefer_source = 'prefer= keyword'
    else:
        env_prefer = os.environ.get('ANYWSGI_PREFER')
        prefer = parse_prefer(env_prefer, 'env ANYWSGI_PREFER')
        prefer_source = "env ANYWSGI_PREFER='%s'" % env_prefer
    prefer = parse_prefer(prefer, prefer_source)
    server = select_server(prefer)
    if prefer:
        log.info("Using prefer list %s from %s", ','.join(prefer), prefer_source)

    if cert_file:
        # The guard must judge the server that ACTUALLY runs - the one
        # select_server() just resolved (built-in order, or the first
        # preferred one installed). (Real bug: waitress + cheroot both
        # installed -> waitress runs, but a naive "cheroot exists" check
        # passed the guard and waitress silently served plain http.)
        selected = server
        # Only cheroot and the wsgiref fallback honour CERT_FILE/KEY_FILE.
        # Anything else ignores TLS entirely and would serve PLAIN http
        # while the operator believes they have https. That is worse than
        # crashing: hard fail instead of a false sense of security.
        if selected not in ('cheroot', 'wsgiref'):
            raise SystemExit(
                'CERT_FILE is set but the selected WSGI server (%s) does '
                'not support TLS. Install cheroot (pip install cheroot) '
                'AND remove/uninstall the server shadowing it (waitress, '
                'werkzeug, cherrypy, bjoern, meinheld), or unset '
                'CERT_FILE. Refusing to start a plain http server when '
                'https was requested.' % selected
            )

    # Try servers in preference order: the resolved server first (explicit
    # prefer list or built-in order), then the remaining known servers as
    # a defensive fallback (select_server() already guarantees the first
    # branch matches when an explicit list is in play).
    if server == 'waitress':
        #log.info('Using: waitress%s', waitress.__version__)  # fails for waitress      3.0.0
        log.info('Using: waitress')
        waitress.serve(callable_app, host=listen_address, port=listen_port)
    elif server == 'werkzeug':
        import importlib.metadata
        #log.info('Using: werkzeug %s', werkzeug.__version__)
        log.info('Using: werkzeug %s', importlib.metadata.version("werkzeug"))
        #werkzeug.serving.run_simple(listen_address, listen_port, callable_app, use_debugger=True, use_reloader=True)
        werkzeug.serving.run_simple(listen_address, listen_port, callable_app, use_debugger=False, use_reloader=False)
    elif server == 'cheroot':
        # HTTPS testing done with cheroot 11.1.2. NOTE cheroot's API has a
        # history of drift - if this branch stops working, check the pinned
        # version above against the one installed before blaming this code.
        # py2 cheroot support not considered here, py3 focus (revisit later).
        log.info('Using: cheroot %s', cheroot.__version__)
        server = cheroot.wsgi.Server((listen_address, listen_port), callable_app)  # '' untested for address
        # cert_file/key_file read once at the top of my_start_server(); if
        # CERT_FILE is missing/unreadable cheroot's SSL adapter will raise.
        if cert_file:
            log.info('doing SSL, cert_file=%r key_file=%r', cert_file, key_file)
            # mkcert hostname  # see https://github.com/filosottile/mkcert

            # Configure the SSL Adapter with your certificate and private key paths
            # tested signature: BuiltinSSLAdapter(certificate, private_key, certificate_chain=None, ...)
            server.ssl_adapter = cheroot_BuiltinSSLAdapter(
                certificate=cert_file,
                private_key=key_file,  # None is accepted, key assumed bundled
                #certificate_chain='/path/to/chain.pem'  # Optional
            )
        server.start()
    elif server == 'cherrypy':
        log.info('Using: cherrypy %s', cherrypy.__version__)
        # tested with cherrypy-18.8.0 and cheroot-9.0.0
        # Mount the application
        cherrypy.tree.graft(callable_app, "/")

        # Unsubscribe the default server
        cherrypy.server.unsubscribe()

        # Instantiate a new server object
        server = cherrypy._cpserver.Server()

        # Configure the server object
        server.socket_host = listen_address
        server.socket_port = listen_port
        #server.thread_pool = 30

        # For SSL Support
        # server.ssl_module            = 'pyopenssl'
        # server.ssl_certificate       = 'ssl/certificate.crt'
        # server.ssl_private_key       = 'ssl/private.key'
        # server.ssl_certificate_chain = 'ssl/bundle.crt'

        # Subscribe this server
        server.subscribe()

        # Start the server engine (Option 1 *and* 2)
        cherrypy.engine.start()
        cherrypy.engine.block()
    elif server == 'bjoern':
        log.info('Using: bjoern %r', bjoern._bjoern.version)
        if listen_address == '0.0.0.0':
            listen_address = ''
        bjoern.run(callable_app, listen_address, listen_port)  # TODO REVIEW should this be; callable_app()
    elif server == 'meinheld':
        # Untested, Segmentation fault when serving a file :-(
        meinheld.server.listen(('0.0.0.0', listen_port))  # does not accept ''
        meinheld.server.run(simple_app)
    else:
        log.info('Using: wsgiref.simple_server %s (threaded)', wsgiref.simple_server.__version__)        # TODO should listen_address = '' when listen_address was set to 0.0.0.0?

        # Single-threaded wsgiref blocks all requests while one handler runs,
        # which breaks SSE clients (the long-lived event stream starves
        # concurrent POSTs). Thread per connection instead; py2/3 compatible.
        try:
            import socketserver  # py3
        except ImportError:
            import SocketServer as socketserver  # py2
        import wsgiref.simple_server as wsgiref_simple_server

        class ThreadingWSGIServer(socketserver.ThreadingMixIn, wsgiref_simple_server.WSGIServer):
            daemon_threads = True  # SSE handlers may outlive Ctrl-C; do not block exit

        # cert_file/key_file read once at the top of my_start_server().

        class ThreadedWSGIHandler(wsgiref_simple_server.WSGIRequestHandler):
            # keep stderr quieter; wsgiref logs each request line
            def log_message(self, format, *args):
                log.debug('%s %s', self.address_string(), format % args)

            # A TLS-wrapped socket does not change what wsgiref puts in the
            # WSGI environ, so apps would keep seeing wsgi.url_scheme='http'.
            # Force the correct scheme whenever TLS is on. Applies on py2
            # and py3 alike (same override as dumb_https_server's approach).
            def get_environ(self):
                env = wsgiref_simple_server.WSGIRequestHandler.get_environ(self)
                if cert_file:
                    env['wsgi.url_scheme'] = 'https'
                    env['HTTPS'] = 'on'
                return env

        httpd = wsgiref_simple_server.make_server(listen_address, listen_port, callable_app,
                                                  server_class=ThreadingWSGIServer,
                                                  handler_class=ThreadedWSGIHandler)
        if cert_file:
            # Wrap the listening socket after make_server() bound it, same
            # order of operations as dumb_https_server.py. Modern path first:
            # ssl.SSLContext(PROTOCOL_TLS_SERVER) on py3.7+; legacy
            # ssl.wrap_socket() for older pythons (removed in py3.12+).
            if hasattr(ssl, 'PROTOCOL_TLS_SERVER'):
                context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
                context.load_cert_chain(certfile=cert_file, keyfile=key_file)
                httpd.socket = context.wrap_socket(httpd.socket, server_side=True)
            else:
                wrap_kwargs = {'certfile': cert_file, 'server_side': True}
                if key_file:
                    wrap_kwargs['keyfile'] = key_file
                httpd.socket = ssl.wrap_socket(httpd.socket, **wrap_kwargs)
            log.info('doing SSL, cert_file=%r key_file=%r', cert_file, key_file)
        httpd.serve_forever()


def main(argv=None):
    print('Python %s on %s' % (sys.version, sys.platform))
    listen_address = os.environ.get('LISTEN_ADDRESS', DEFAULT_LISTEN_ADDRESS)
    server_port = int(os.environ.get('PORT', DEFAULT_SERVER_PORT))
    always_return_404 = force_bool(os.environ.get('ALWAYS_RETURN_404', False))

    print("always_return_404 = %r" % always_return_404)
    log.info('Starting server: %r', (listen_address, server_port))
    log.info('Open: http://%s:%d', listen_address, server_port)
    if always_return_404:
        wsgi_demo_app = not_found
    else:
        wsgi_demo_app = simple_app
    my_start_server(wsgi_demo_app, listen_address=listen_address, listen_port=server_port)

if __name__ == "__main__":
    sys.exit(main())
