# Need to narrow where the error is: file lookups

## Resolution

The hub now reports Flutter plural overlaps (`icu.selector_overlap`) with file, text ID and line. Run over `D:\src\contacts\lib\l10n` (read only) it found `app_bn.arb:25072` `actionConfirmDeleteContactAvatars` and `app_bn.arb:25073` `actionConfirmDeleteContactConnections`, within 510 messages in bn, fa, fil, fr and hi; none in `app_en.arb`. The hub itself had required `one` beside `=1`; it no longer does for ARB. The contacts files were not changed.

## Original log

```json
[
  {
    "line": 406,
    "timestamp": "2026-12-03T15:08:56.371Z",
    "level": "warning",
    "category": "stderr",
    "tag": "app_bn.arb",
    "source": "debug",
    "text": "[app_bn.arb:actionConfirmDeleteContactAvatars] ICU Syntax Warning: The plural part specified below is overridden by a later plural part."
  },
  {
    "line": 407,
    "timestamp": "2026-12-03T15:08:56.372Z",
    "level": "info",
    "category": "stderr",
    "source": "debug",
    "text": "    {count, plural, =1{সম্পর্কিত প্রোফাইল ছবিটি মুছে ফেলতে চান কি?} =2{দুটি কন্টাক্ট অ্যাভাটার মুছে ফেলবেন কি?} one{সবগুলো কন্টাক্ট অ্যাভাটার মুছে ফেলতে চান কি? {count}} other{সব {count} কন্টাক্ট অ্যাভাটার মুছে ফেলতে চান?}}"
  },
  {
    "line": 408,
    "timestamp": "2026-12-03T15:08:56.373Z",
    "level": "info",
    "category": "stderr",
    "source": "debug",
    "text": "                    ^"
  },
  {
    "line": 409,
    "timestamp": "2026-12-03T15:08:56.373Z",
    "level": "warning",
    "category": "stderr",
    "tag": "app_bn.arb",
    "source": "debug",
    "text": "[app_bn.arb:actionConfirmDeleteContactConnections] ICU Syntax Warning: The plural part specified below is overridden by a later plural part."
  },
  {
    "line": 410,
    "timestamp": "2026-12-03T15:08:56.374Z",
    "level": "info",
    "category": "stderr",
    "source": "debug",
    "text": "    {count, plural, =1{আপনি কি নিশ্চিত যে আপনি ১টি সংযোগ রেকর্ড মুছে ফেলতে চান?} =2{আপনি কি নিশ্চিত যে আপনি ২টি সংযোগ রেকর্ড মুছে ফেলতে চান?} one{আপনি কি নিশ্চিত যে আপনি সর্বমোট {count} সংযোগ রেকর্ড মুছে ফেলতে চান?} other{আপনি কি নিশ্চিত যে আপনি সর্বমোট {count} সংযোগ রেকর্ড মুছে ফেলতে চান?}}"
  },
  {
    "line": 411,
    "timestamp": "2026-12-03T15:08:56.374Z",
    "level": "info",
    "category": "stderr",
    "source": "debug",
    "text": "                    ^"
  }
]
```
