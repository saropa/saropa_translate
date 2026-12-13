# Owner steps: finish the history rewrite (release tags and your local clone)

Plan: `plans/workstreams/ws19_public_release.md` task 4; record `docs/RELEASE.md` section 4. On
2026-12-13 the owner chose to rewrite history so old commits no longer hold the Windows account name.
`main` on GitHub was rewritten and force-pushed (same files, same 1,317 commits, new commit IDs).
Two steps can only be done from your PC: GitHub refuses tag writes from the cloud session (HTTP 403).

Where to record: tick each box with the date. Move this file to `plans/history/` when both are done.

## 1. Re-sync your local clone first

Your clone still holds the old history. Pushing from it as it is would bring the old commits back.

- [ ] Commit or stash any local work, then in `d:\src\saropa_translate`:
      `git fetch origin --prune` then `git checkout main` then `git reset --hard origin/main`.
      Expected: `git log -1` shows the same commit as `main` on GitHub.
- [ ] Any local branch made before 2026-12-13 18:10 UTC: start it again from the new `origin/main` and
      `git cherry-pick` your own commits; do not merge it (git would join the two histories).

## 2. Move the 17 release tags (approved on the decision card, 2026-12-13)

Each tag is made again on the rewritten commit with its original message. The commit IDs below are
the rewritten commits on the new `main`. Release names and their downloads stay as they are.

- [ ] Run, in the re-synced clone:

```
git fetch origin
git tag -f -a v0.2.5 3ff3660b2f5cbb5aecb720fbabc5c6617069bda6 -m "Release v0.2.5"
git tag -f -a v0.2.6 5f4a839e7c91024d36c1eb642c1cc681a1bffae8 -m "Release v0.2.6"
git tag -f -a v0.3.0 f8c0c3618342c69193a2c805cf4dfce508401c26 -m "Release v0.3.0"
git tag -f -a v0.4.0 391b5db43dc5bc58fb6a37523a8efe1ef727cc9f -m "Release v0.4.0"
git tag -f -a v0.4.1 43716183bc53edcab193769649cde2c01924be55 -m "Release v0.4.1"
git tag -f -a v0.4.2 cc1264a649b955a7d688a956530ad0d36596242a -m "Release v0.4.2"
git tag -f -a v0.4.3 b4874bb26d83ec767deedcfda1dfbec8f3a89d5e -m "Release v0.4.3"
git tag -f -a v0.5.0 00d70243e439ae9ed0263131720a9d97d9e54c47 -m "Release v0.5.0"
git tag -f -a v0.6.0 5bc641bf0bb860890f855d5ef85aa819b610e38d -m "Release v0.6.0"
git tag -f -a v0.6.1 df15f6bd7ec0e740560d49a5de1e4731449161a2 -m "Release v0.6.1"
git tag -f -a v0.6.2 7fe1fce22cf4f0e615e1bc0ef44d86d95679bad2 -m "Release v0.6.2"
git tag -f -a v0.6.3 5997d4cd78b4923685a783871b91427e7c40169a -m "Release v0.6.3"
git tag -f -a v0.6.4 8311a8348d65089c9e61a411a6f2b3d796399461 -m "Release v0.6.4"
git tag -f -a v0.6.5 a65c9944d0ac4791e3a6246a27253d852da4c5b5 -m "Release v0.6.5"
git tag -f -a v0.6.6 16a8e4c041e740c8a9541ce861f433481384d8b7 -m "Release v0.6.6"
git tag -f -a v0.7.0 f7877922799ee8c0b406c7ddd358f1ee8c12eb6b -m "Release v0.7.0"
git tag -f -a v0.8.0 c9574b3ed9168af9ae4761ca3914a5ab776c2440 -m "Release v0.8.0"
git push --force origin --tags
```

- [ ] Expected: `git ls-remote origin "refs/tags/*"` lists 21 tags, and for each of the 17 above
      `git merge-base --is-ancestor <tag> origin/main` exits 0 (the tag is on the new history).
- [ ] Check one release page on GitHub (for example v0.8.0): it still shows its notes and download.

## Left on GitHub after both steps

Old pull request pages keep their original commits (GitHub's own pull request refs cannot be
rewritten by a push). Removing those needs a request to GitHub Support naming the repository and
asking for cached views and pull request refs to be purged; only do this if you want them gone too.
