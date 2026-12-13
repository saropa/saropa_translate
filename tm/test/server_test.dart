/// The loopback HTTP transport (tm/API.md "Transport"), over real sockets on 127.0.0.1.
library;

import 'dart:convert';
import 'dart:io';

import 'package:saropa_tm/saropa_tm.dart';
import 'package:test/test.dart';

import 'helpers.dart';

void main() {
  late Directory hub;
  late TmServer server;
  late HttpClient client;

  setUp(() async {
    hub = tempHub();
    server = await TmServer.start(TmStore(await openTm(database: dbFile(hub), hubDir: hub)), hubDir: hub);
    client = HttpClient();
    addTearDown(() async {
      client.close(force: true);
      await server.stop();
    });
  });

  /// Send one request; returns status and decoded envelope.
  Future<(int, Map<String, Object?>)> send(String path, Object? body,
      {String method = 'POST', String? token, String? host, List<int>? raw}) async {
    final request = await client.open(method, '127.0.0.1', server.port, path);
    request.headers.host = '127.0.0.1';
    request.headers.port = server.port;
    if (host != null) {
      request.headers.set(HttpHeaders.hostHeader, host);
    }
    final sentToken = token ?? server.token;
    if (sentToken.isNotEmpty) {
      request.headers.set(tokenHeader, sentToken);
    }
    // A GET carries no body (the Dart client refuses one).
    if (method == 'POST') {
      request.add(raw ?? utf8.encode(jsonEncode(body)));
    }
    final response = await request.close();
    final text = await utf8.decodeStream(response);
    // No CORS header is ever sent (tm/API.md "Browser").
    expect(response.headers.value('access-control-allow-origin'), isNull);
    // The token never appears in an answer.
    expect(text, isNot(contains(server.token)));
    return (response.statusCode, jsonDecode(text) as Map<String, Object?>);
  }

  test('tm.service.json names the port and a long token; stop removes it', () async {
    final data = jsonDecode(serviceFile(hub).readAsStringSync()) as Map<String, Object?>;
    expect(data['schema'], serviceSchema);
    expect(data['api'], apiVersion);
    expect(data['port'], server.port);
    expect(data['token'], server.token);
    expect(server.token.length, greaterThanOrEqualTo(32));
    expect(data['pid'], pid);
    await server.stop();
    expect(serviceFile(hub).existsSync(), isFalse);
    // tearDown stops again; a second stop must be harmless.
  });

  test('every start has a new token', () {
    expect(newToken(), isNot(newToken()));
  });

  test('health and a put-lookup round trip', () async {
    final (status, health) = await send('/v1/health', {});
    expect(status, 200);
    expect((health['result']! as Map)['database_state'], 'ready');
    final (putStatus, put) = await send('/v1/put', putRequest());
    expect([putStatus, put['ok'], (put['result']! as Map)['id']], [200, true, 't1']);
    final (_, lookup) = await send('/v1/lookup', {
      'source_sha256': textHash('{count} selected'), 'context_key': 'default', 'locale': 'de',
      'project': 'demo_app', 'share': 'exact',
    });
    expect(((lookup['result']! as Map)['hit']! as Map)['value'], '{count} ausgewählt');
  });

  test('API errors keep their code and status', () async {
    final (status, body) = await send('/v1/put', putRequest(status: 'bad'));
    expect(status, 400);
    expect(body, {'ok': false, 'error': {'code': 'bad_status', 'message': 'put cannot write status bad'}});
    expect((await send('/v1/mark_bad', {'id': 't9', 'reason': 'r', 'actor': 'owner'})).$1, 404);
  });

  test('a missing or wrong token is 401', () async {
    expect((await send('/v1/health', {}, token: '')).$2['error'], containsPair('code', 'unauthorized'));
    final (status, _) = await send('/v1/health', {}, token: 'x' * 43);
    expect(status, 401);
  });

  test('a foreign Host is 421 (DNS rebinding)', () async {
    final (status, body) = await send('/v1/health', {}, host: 'evil.example:${server.port}');
    expect(status, 421);
    expect((body['error']! as Map)['code'], 'wrong_host');
    expect((await send('/v1/health', {}, host: 'localhost:${server.port}')).$1, 200);
    expect((await send('/v1/health', {}, host: '127.0.0.1:1')).$1, 421);
  });

  test('only POST /v1/<call>', () async {
    expect((await send('/v1/health', {}, method: 'GET')).$1, 404);
    expect((await send('/health', {})).$1, 404);
    expect((await send('/v1/health?x=1', {})).$1, 404);
    expect((await send('/v1/nothing', {})).$1, 404);
  });

  test('bodies that are not JSON objects are 400; over 8 MiB is 413', () async {
    expect((await send('/v1/lookup', null, raw: utf8.encode('{nope'))).$1, 400);
    expect((await send('/v1/lookup', [1, 2])).$1, 400);
    expect((await send('/v1/lookup', null, raw: List<int>.filled(maxRequestBytes + 1, 0x20))).$1, 413);
  });

  test('refuses to bind anything but 127.0.0.1', () async {
    final other = tempHub();
    final store = TmStore(await openTm(database: dbFile(other), hubDir: other));
    addTearDown(() async => store.opened.db?.close());
    for (final address in [InternetAddress.anyIPv4, InternetAddress.loopbackIPv6]) {
      await expectLater(TmServer.start(store, hubDir: other, address: address), throwsArgumentError);
    }
    expect(serviceFile(other).existsSync(), isFalse);
  });

  test('constantTimeEquals', () {
    expect(constantTimeEquals('abc', 'abc'), isTrue);
    expect(constantTimeEquals('abc', 'abd'), isFalse);
    expect(constantTimeEquals('abc', 'abcd'), isFalse);
    expect(constantTimeEquals('', ''), isTrue);
  });
}
