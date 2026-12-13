/// `sha256:<hex>` hashes of UTF-8 text, the form of tm/API.md and WS09's `value_hash`.
///
/// Why a local SHA-256: the only hashing package for Dart (`crypto`) would be
/// a new dependency (contributor rule 3.6), and the algorithm is short and
/// checked against the FIPS 180-4 test vectors in test/hashes_test.dart.
library;

import 'dart:convert';
import 'dart:typed_data';

/// The API's prefix for every hash.
const String hashPrefix = 'sha256:';

/// SHA-256 round constants (FIPS 180-4 section 4.2.2).
const List<int> _k = [
  0x428a2f98, 0x71374491, 0xb5c0fbcf, 0xe9b5dba5, 0x3956c25b, 0x59f111f1, 0x923f82a4, 0xab1c5ed5, //
  0xd807aa98, 0x12835b01, 0x243185be, 0x550c7dc3, 0x72be5d74, 0x80deb1fe, 0x9bdc06a7, 0xc19bf174,
  0xe49b69c1, 0xefbe4786, 0x0fc19dc6, 0x240ca1cc, 0x2de92c6f, 0x4a7484aa, 0x5cb0a9dc, 0x76f988da,
  0x983e5152, 0xa831c66d, 0xb00327c8, 0xbf597fc7, 0xc6e00bf3, 0xd5a79147, 0x06ca6351, 0x14292967,
  0x27b70a85, 0x2e1b2138, 0x4d2c6dfc, 0x53380d13, 0x650a7354, 0x766a0abb, 0x81c2c92e, 0x92722c85,
  0xa2bfe8a1, 0xa81a664b, 0xc24b8b70, 0xc76c51a3, 0xd192e819, 0xd6990624, 0xf40e3585, 0x106aa070,
  0x19a4c116, 0x1e376c08, 0x2748774c, 0x34b0bcb5, 0x391c0cb3, 0x4ed8aa4a, 0x5b9cca4f, 0x682e6ff3,
  0x748f82ee, 0x78a5636f, 0x84c87814, 0x8cc70208, 0x90befffa, 0xa4506ceb, 0xbef9a3f7, 0xc67178f2,
];

/// 32-bit mask: Dart integers are 64-bit, SHA-256 works modulo 2^32.
const int _mask = 0xffffffff;

/// Rotate a 32-bit word right by [n] bits.
int _rotr(int x, int n) => ((x >> n) | (x << (32 - n))) & _mask;

/// SHA-256 digest of [data] as 32 bytes.
Uint8List sha256Bytes(List<int> data) {
  // Initial hash values (FIPS 180-4 section 5.3.3).
  final h = <int>[
    0x6a09e667, 0xbb67ae85, 0x3c6ef372, 0xa54ff53a, //
    0x510e527f, 0x9b05688c, 0x1f83d9ab, 0x5be0cd19,
  ];
  // Padding: a 1 bit, zeros, then the bit length as 64-bit big-endian, to a
  // multiple of 64 bytes.
  final bitLength = data.length * 8;
  final padded = BytesBuilder(copy: false)
    ..add(data)
    ..addByte(0x80);
  final zeros = (56 - (data.length + 1) % 64) % 64;
  padded.add(Uint8List(zeros));
  final lengthBytes = ByteData(8)..setUint64(0, bitLength);
  padded.add(lengthBytes.buffer.asUint8List());
  final message = ByteData.sublistView(padded.takeBytes());
  final w = List<int>.filled(64, 0);
  for (var offset = 0; offset < message.lengthInBytes; offset += 64) {
    // Message schedule (section 6.2.2 step 1).
    for (var t = 0; t < 16; t++) {
      w[t] = message.getUint32(offset + t * 4);
    }
    for (var t = 16; t < 64; t++) {
      final s0 = _rotr(w[t - 15], 7) ^ _rotr(w[t - 15], 18) ^ (w[t - 15] >> 3);
      final s1 = _rotr(w[t - 2], 17) ^ _rotr(w[t - 2], 19) ^ (w[t - 2] >> 10);
      w[t] = (w[t - 16] + s0 + w[t - 7] + s1) & _mask;
    }
    var a = h[0], b = h[1], c = h[2], d = h[3], e = h[4], f = h[5], g = h[6], hh = h[7];
    // Compression (step 3).
    for (var t = 0; t < 64; t++) {
      final s1 = _rotr(e, 6) ^ _rotr(e, 11) ^ _rotr(e, 25);
      final ch = (e & f) ^ ((~e & _mask) & g);
      final t1 = (hh + s1 + ch + _k[t] + w[t]) & _mask;
      final s0 = _rotr(a, 2) ^ _rotr(a, 13) ^ _rotr(a, 22);
      final maj = (a & b) ^ (a & c) ^ (b & c);
      final t2 = (s0 + maj) & _mask;
      hh = g;
      g = f;
      f = e;
      e = (d + t1) & _mask;
      d = c;
      c = b;
      b = a;
      a = (t1 + t2) & _mask;
    }
    // Intermediate hash (step 4).
    h[0] = (h[0] + a) & _mask;
    h[1] = (h[1] + b) & _mask;
    h[2] = (h[2] + c) & _mask;
    h[3] = (h[3] + d) & _mask;
    h[4] = (h[4] + e) & _mask;
    h[5] = (h[5] + f) & _mask;
    h[6] = (h[6] + g) & _mask;
    h[7] = (h[7] + hh) & _mask;
  }
  final out = ByteData(32);
  for (var i = 0; i < 8; i++) {
    out.setUint32(i * 4, h[i]);
  }
  return out.buffer.asUint8List();
}

/// Lowercase hex of [bytes].
String _hex(List<int> bytes) => bytes.map((b) => b.toRadixString(16).padLeft(2, '0')).join();

/// `sha256:<64 lowercase hex>` of the UTF-8 bytes of [text].
String textHash(String text) => '$hashPrefix${_hex(sha256Bytes(utf8.encode(text)))}';

/// Whether [value] has the API's hash form (prefix and 64 lowercase hex digits).
bool isHash(Object? value) => value is String && RegExp(r'^sha256:[0-9a-f]{64}$').hasMatch(value);
