# Contacts: translation records shown as deleted

Status: only needed if your Contacts folder shows the files below as deleted.

Cause: before the fix, any check by the extension moved Contacts' `.saropa-translate` folder (18 files: config, levels, parked texts, provenance) into `.saropa/translate`. Contacts' `.gitignore` hides that folder, so git listed the 18 files as deleted. The files were moved, not lost. The fix stops the move.

## Steps (on your PC, in a terminal in the Contacts folder)

1. Install the updated extension first, so the move does not happen again.
2. Check whether you are affected:

```
git status --short .saropa-translate
```

   No output: you are not affected. Stop here.
   Lines starting with `D`: continue.
3. Put the committed files back:

```
git restore .saropa-translate
```

4. Run step 2 again. Success: no output.
5. The moved copy in `.saropa/translate` may hold newer records from a run after the move. If a run happened after the move, tell Claude before deleting that folder, so the newer records can be merged.

- [ ] Done
