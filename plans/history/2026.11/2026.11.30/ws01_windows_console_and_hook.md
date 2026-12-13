# WS01: checks on a cp1252 console, and the pre-commit hook on Windows

**Status: Closed 2026-11-30.** Verified by an agent on the owner's PC, 2026-11-30. (1) `chcp 1252` console, PYTHONUTF8 and PYTHONIOENCODING unset: `build.py check` printed the heading symbol and exited 0. (2) Git for Windows with `core.hooksPath` = `d:\src\saropa_translate\.githooks`: staging the fake key from `test_precommit_secret.py` gave "Commit blocked: 1 key-shaped string(s) staged" and no commit; ordinary commits pass the same hook daily.

Plan: `plans/history/2026.12/2026.12.13/ws01_foundation.md` (task 3 LOCAL-VERIFY, task 6 LOCAL-VERIFY).

## 1. Checks on an old-code-page console

**Why:** the checks used to crash with `UnicodeEncodeError` on a cp1252 console when printing "▶".
The fix reconfigures stdout to UTF-8; the cloud could only simulate that console.

```bat
set PYTHONUTF8=
chcp 1252
py -3 scripts\build.py check
echo exit code %ERRORLEVEL%
```

**Pass:** no traceback, `exit code 0`. A stray character where the "▶" heading symbol was is fine.

## 2. Pre-commit hook under Git for Windows

**Why:** `.githooks/pre-commit` runs `scripts/.shared/hooks/secret_guard.py --staged` and the
spelling and changelog gates through `sh`; it was only run on Linux.

```bat
git config core.hooksPath .githooks
git checkout -b hook-test
py -3 -c "open('hook_test.txt','w').write('key = sk-ant-' + 'Fake0Key1For2Hook3Test4Only5')"
git add hook_test.txt
git commit -m "test: hook"
```

**Pass:** the commit is blocked with a secret message (the value is the fake key from
`scripts/.shared/tests/test_precommit_secret.py`). Then clean up:

```bat
git restore --staged hook_test.txt
del hook_test.txt
git checkout main
git branch -D hook-test
```

A normal commit of a harmless file on a test branch should pass the hook.

## Record

Paste both outputs in the project chat.
