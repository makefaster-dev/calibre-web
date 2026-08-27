# -*- coding: utf-8 -*-

#  This file is part of the Calibre-Web (https://github.com/janeczku/calibre-web)
#    Copyright (C) 2026 OzzieIsaacs
#
#  This program is free software: you can redistribute it and/or modify
#  it under the terms of the GNU General Public License as published by
#  the Free Software Foundation, either version 3 of the License, or
#  (at your option) any later version.
#
#  This program is distributed in the hope that it will be useful,
#  but WITHOUT ANY WARRANTY; without even the implied warranty of
#  MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
#  GNU General Public License for more details.
#
#  You should have received a copy of the GNU General Public License
#  along with this program. If not, see <http://www.gnu.org/licenses/>.

"""Transparent gzip compression for text responses.

Static assets (css/js/fonts already excluded by mimetype where pointless) are
compressed once at maximum level and reused from an in-memory cache, which is
equivalent to serving pre-generated gzip siblings. Dynamic responses (HTML,
JSON, XML feeds) are compressed per request at a moderate level.
"""

import gzip

from flask import request

# Mimetypes worth compressing. Binary formats (images, epub/zip, audio) are
# already compressed and are deliberately absent.
COMPRESSIBLE_MIMETYPES = frozenset([
    'text/html',
    'text/css',
    'text/plain',
    'text/xml',
    'text/javascript',
    'application/javascript',
    'application/json',
    'application/xml',
    'application/atom+xml',
    'application/xhtml+xml',
    'application/opensearchdescription+xml',
    'image/svg+xml',
])

MIN_SIZE = 500              # tiny payloads gain nothing
MAX_SIZE = 4 * 1024 * 1024  # don't buffer huge downloads in memory
STATIC_CACHE_MAX_ENTRIES = 256

# (path, etag) -> gzipped bytes for immutable-ish static files
_static_cache = {}


def _client_accepts_gzip():
    return 'gzip' in request.headers.get('Accept-Encoding', '').lower()


def _compress_static(response):
    key = (request.path, response.headers.get('ETag', ''))
    data = _static_cache.get(key)
    if data is None:
        data = gzip.compress(response.get_data(), compresslevel=9)
        if len(_static_cache) >= STATIC_CACHE_MAX_ENTRIES:
            _static_cache.clear()
        _static_cache[key] = data
    return data


def init_compression(app):
    @app.after_request
    def _gzip_response(response):
        if (response.status_code != 200
                or response.headers.get('Content-Encoding')
                or response.mimetype not in COMPRESSIBLE_MIMETYPES
                or 'Range' in request.headers
                or request.method == 'HEAD'
                or not _client_accepts_gzip()):
            return response
        length = response.content_length
        if length is not None and (length < MIN_SIZE or length > MAX_SIZE):
            return response

        static_file = response.direct_passthrough
        if static_file:
            # send_file responses stream from disk; buffer them so they can
            # be compressed (all in-repo static text assets are small).
            response.direct_passthrough = False

        data = _compress_static(response) if static_file \
            else gzip.compress(response.get_data(), compresslevel=6)
        if length is not None and len(data) >= length:
            return response

        response.set_data(data)
        response.headers['Content-Encoding'] = 'gzip'
        response.headers['Content-Length'] = len(data)
        vary = response.headers.get('Vary', '')
        if 'accept-encoding' not in vary.lower():
            response.headers['Vary'] = (vary + ', ' if vary else '') + 'Accept-Encoding'
        etag, weak = response.get_etag()
        if etag and not weak:
            response.set_etag(etag + '-gzip')
        return response

    return app
