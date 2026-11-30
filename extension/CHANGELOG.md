# Saropa Translate extension changes

## Unreleased

- Ready for the VS Code Marketplace and Open VSX: a README for users (features, requirements,
  getting started, settings), a current description, categories and keywords, and links to the
  source and issue tracker. Developer notes moved to `DEVELOPMENT.md`, which is not packaged.
- Added four screenshots to the README (Audit overview, Problems, Translate running, Setup), taken
  from test data.
- Fixed Audit > Overview saying "1 safe fixes written" when one fix went in and others were refused.
- Fixed Audit > Overview and Run > Translate offering buttons that were then refused for a project
  whose changes are not approved yet. Both now show Allow Changes in the headline (it asks inline
  first) and leave out the buttons that would write the project until it is allowed. Previews, links,
  exports and removing bad saved translations stay. A project the tool never changes says so.
- Added Read Model Licenses to Setup > Engines, shown once a model is downloaded. It reads the files
  on this PC and says how many models were recorded and how many need a person to read the license.

- Changed Test Drive Speed on Setup > Settings to check the folders first and ask before it writes,
  naming the test file size, the number of folders and any folder it skips. It now also says when a
  test file may be left behind.

- Fixed translate.json and the "Open finding" agent tool opening the wrong line for some texts (an
  ARB text named first in a description, a nested name used twice, a name written with escapes). The
  line now comes from the project check; without one, the file opens at the top and says so, and a
  language file that does not exist yet is reported as such.

- Fixed extensions that ship only `package.nls.json` showing no missing languages. Overview now lists
  the manifest when the settings leave it out, with an Add to Settings button, and Translate creates
  the missing `package.nls.<language>.json` files; its confirm bar says how many new files are made.

- Fixed Overview's project settings notes reporting comments, printed hints, country data files, generated
  and minified files as problems (thousands of false locale-list notes on large apps), and missing some
  real ones: an Ollama start or model download through a variable, untranslated VS Code message text
  written on the line after its call, and checks run through another script.

- Fixed Audit > Problems listing texts the code may still read among the unused texts. They now have
  their own group, "Maybe still used", after "Unused texts". Each row shows a "Maybe used" badge, says
  why in plain words (a name the app builds while it runs, the name still in the code, or a check that
  found too little to trust) and what to do next, and links to the place to check when there is one.
  These rows never offer Remove, and the unused group's count and the Unused chip leave them out.
  Results from an older tool version have no reason, so their rows show the built-name reason.

- Fixed projects with only English never showing their unused texts. Overview's Only English card now
  counts them, names the texts that may still be read apart, and has Show Unused Texts; Problems lists
  them instead of the "Only English so far" card. With no other language there is no Remove button:
  each row opens the text in the English file to delete it by hand.

- Fixed Overview showing no project settings notes for a project with no translation files, only
  English, or a file that does not load. The notes now appear under those cards and under the failure
  card, with the worst note's color, border and icon and what to do next.
- Added a store rating request: a notification after the 2nd successful run, with Rate on Marketplace,
  Rate on Open VSX, Not now and Don’t ask again. Not now, or closing it, brings it back 10 successful
  runs later; the other three end it for good. Failed and stopped runs, automatic checks and the backup preview a screen reads by itself do
  not count.

## 0.1.0

First private build: audit reports, read only.

- Dashboard and findings pages built from the newest audit of a saropa_translate checkout.
- The checkout is chosen with a folder picker; an unset or wrong folder is reported.
- No translation commands: no job control, setup fix, notifications or live dashboard.
