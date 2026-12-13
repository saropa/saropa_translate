/// SHA-256 against the FIPS 180-4 vectors and against Python's hashlib (the hub's `value_hash`).
library;

import 'package:saropa_tm/saropa_tm.dart';
import 'package:test/test.dart';

void main() {
  test('FIPS 180-4 vectors', () {
    expect(textHash(''), 'sha256:e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855');
    expect(textHash('abc'), 'sha256:ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad');
    // Two blocks: the 448-bit message from the standard.
    expect(textHash('abcdbcdecdefdefgefghfghighijhijkijkljklmklmnlmnomnopnopq'),
        'sha256:248d6a61d20638b8e5c026930c3e6039a33ce45964ff2167f6ecedd419db06c1');
    // One million "a": many blocks.
    expect(textHash('a' * 1000000), 'sha256:cdc76e5c9914fb9281a1c7e284d73e67f1809a48a497200e046d39ccc7112cd0');
  });

  test('padding edge lengths 55, 56 and 64 bytes', () {
    // 55 bytes fit one block with the length; 56 and 64 need a second block.
    // Values from Python hashlib.sha256(b"x" * n).hexdigest().
    expect(textHash('x' * 55), 'sha256:d5e285683cd4efc02d021a5c62014694958901005d6f71e89e0989fac77e4072');
    expect(textHash('x' * 56), 'sha256:04c26261370ee7541549d16dee320c723e3fd14671e66a099afe0a377c16888e');
    expect(textHash('x' * 64), 'sha256:7ce100971f64e7001e8fe5a51973ecdfe1ced42befe7ee8d5fd6219506b5393c');
  });

  test('UTF-8 text matches the hub (hub.memory._common.value_hash)', () {
    // Computed by levels.py for the levels.jsonl fixture: value_hash("Abbrechen").
    expect(textHash('Abbrechen'), 'sha256:f7ff1178af202f6ffb67b9572c3fcf88059d030657e6e07447123f4e48c78e50');
    expect(textHash('{count} ausgewählt'),
        'sha256:f28f330203b02fb2ae5ecba31956cbe41f4cfded20d2c3797e629cd314920fd3');
  });

  test('isHash', () {
    expect(isHash(textHash('a')), isTrue);
    expect(isHash('sha256:ABC'), isFalse);
    expect(isHash(null), isFalse);
  });
}
