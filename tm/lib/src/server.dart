/// The loopback HTTP transport of tm/API.md (`serve`).
///
/// Rules, each from the API's transport table and the same as the daemon's
/// dashboard server (`scripts/.shared/daemon/server.py`):
///
/// * binds 127.0.0.1 only and refuses to start on any other address;
/// * a new random token per start, sent in `X-Saropa-TM-Token`, compared in
///   constant time, never logged or put in an error;
/// * `Host` must be `127.0.0.1:<port>` or `localhost:<port>` (421 otherwise);
/// * `POST /v1/<call>` only (404 otherwise); no CORS headers ever;
/// * request bodies over 8 MiB are refused (413);
/// * `tm.service.json` is written once listening and removed at a clean stop.
library;

import 'dart:async';
import 'dart:convert';
import 'dart:io';
import 'dart:math';
import 'dart:typed_data';

import 'files.dart';
import 'store.dart';

/// Largest request body the service reads (tm/API.md).
const int maxRequestBytes = 8 * 1024 * 1024;

/// The token header name.
const String tokenHeader = 'X-Saropa-TM-Token';

/// A new per-start token: 32 random bytes from the OS, base64url (43 characters).
String newToken() {
  final random = Random.secure();
  final bytes = List<int>.generate(32, (_) => random.nextInt(256));
  return base64Url.encode(bytes).replaceAll('=', '');
}

/// Whether [a] equals [b], taking the same time wherever they first differ.
bool constantTimeEquals(String a, String b) {
  final x = utf8.encode(a);
  final y = utf8.encode(b);
  // Length is not secret (the token length is fixed and documented).
  var diff = x.length ^ y.length;
  for (var i = 0; i < x.length && i < y.length; i++) {
    diff |= x[i] ^ y[i];
  }
  return diff == 0;
}

/// A running service: the HTTP server, its token and the store it serves.
class TmServer {
  final HttpServer _http;
  final TmStore store;
  final String token;
  final Directory hubDir;
  StreamSubscription<HttpRequest>? _subscription;

  TmServer._(this._http, this.store, this.token, this.hubDir);

  /// The port the OS chose (or the one asked for).
  int get port => _http.port;

  /// Bind 127.0.0.1:[port] (0 lets the OS choose), write `tm.service.json`, serve [store].
  ///
  /// [address] exists so a test can prove a non-loopback address is refused;
  /// the command line never passes it.
  static Future<TmServer> start(TmStore store, {required Directory hubDir, int port = 0,
      InternetAddress? address, String? token}) async {
    final bindTo = address ?? InternetAddress.loopbackIPv4;
    // The token travels in plain HTTP, so the socket must never leave the machine.
    if (!bindTo.isLoopback || bindTo.type != InternetAddressType.IPv4) {
      throw ArgumentError('the translation memory service binds 127.0.0.1 only, not ${bindTo.address}');
    }
    final http = await HttpServer.bind(bindTo, port);
    final server = TmServer._(http, store, token ?? newToken(), hubDir);
    server._subscription = http.listen(server._handle);
    writeServiceFile(hubDir, port: http.port, token: server.token);
    return server;
  }

  /// Stop serving, close the database and remove `tm.service.json` (a clean stop).
  Future<void> stop() async {
    await _subscription?.cancel();
    await _http.close(force: true);
    final file = serviceFile(hubDir);
    if (file.existsSync()) {
      file.deleteSync();
    }
    await store.opened.db?.close();
  }

  /// Answer one request with the API envelope.
  Future<void> _handle(HttpRequest request) async {
    final response = request.response;
    try {
      final (status, body) = await _answer(request);
      response.statusCode = status;
      response.headers.contentType = ContentType.json;
      response.add(utf8.encode(jsonEncode(body)));
    } on Object catch (error) {
      // A bug must not leave the client hanging; the message never holds the token.
      response.statusCode = 500;
      response.headers.contentType = ContentType.json;
      response.add(utf8.encode(jsonEncode(_error('internal', 'internal error: ${error.runtimeType}'))));
    }
    await response.close();
  }

  /// An error envelope.
  static Map<String, Object?> _error(String code, String message) => {
        'ok': false,
        'error': {'code': code, 'message': message},
      };

  /// Status and envelope for [request], in the order of the API's checks.
  Future<(int, Map<String, Object?>)> _answer(HttpRequest request) async {
    final path = request.uri.path;
    if (request.method != 'POST' || !path.startsWith('/v1/') || request.uri.hasQuery) {
      return (404, _error('not_found', 'only POST /v1/<call> is served'));
    }
    final host = request.headers.value(HttpHeaders.hostHeader);
    if (host != '127.0.0.1:$port' && host != 'localhost:$port') {
      return (421, _error('wrong_host', 'host must be the loopback address'));
    }
    final sent = request.headers.value(tokenHeader);
    if (sent == null || !constantTimeEquals(sent, token)) {
      return (401, _error('unauthorized', 'missing or wrong token'));
    }
    // Read with a running limit: a chunked body has no declared length. An
    // oversized body is still drained (up to a cap) so the client, which
    // writes the whole body before reading, gets the 413 instead of a reset.
    final bytes = BytesBuilder(copy: false);
    var received = 0;
    await for (final chunk in request) {
      received += chunk.length;
      if (received <= maxRequestBytes) {
        bytes.add(chunk);
      } else if (received > maxRequestBytes * 4) {
        break;
      }
    }
    if (received > maxRequestBytes) {
      return (413, _error('too_large', 'request body over $maxRequestBytes bytes'));
    }
    final Object? payload;
    try {
      payload = bytes.isEmpty ? <String, Object?>{} : jsonDecode(utf8.decode(bytes.takeBytes()));
    } on FormatException {
      return (400, _error('bad_request', 'body must be a UTF-8 JSON object'));
    }
    if (payload is! Map<String, Object?>) {
      return (400, _error('bad_request', 'body must be a JSON object'));
    }
    try {
      final result = await store.call(path.substring('/v1/'.length), payload);
      return (200, {'ok': true, 'result': result});
    } on TmError catch (error) {
      return (error.status, _error(error.code, error.message));
    }
  }
}
