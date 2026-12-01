/*
 * The language of the tool's messages in every child (settings UI plan 4.6 item 2, gap G8): VS Code's
 * display language goes to SAROPA_TRANSLATE_LOCALE unless the PC already names one. The tool's own
 * choice (B1) still wins inside Python (resolve order: setting, then this variable, then the OS).
 */
import * as assert from "node:assert/strict";
import { describe, it } from "node:test";

import { LOCALE_ENV, OWNER_GO_ENV, childEnvFor, withDisplayLanguage } from "../../src/pageGate";

describe("display language for child processes", () => {
  it("passes VS Code's language when the PC names none", () => {
    assert.equal(withDisplayLanguage({ PATH: "p" }, "de")[LOCALE_ENV], "de");
    assert.equal(withDisplayLanguage({ PATH: "p" }, " pt-br ")[LOCALE_ENV], "pt-br");
  });

  it("keeps the user's own PC value, in any case of the name", () => {
    assert.equal(withDisplayLanguage({ [LOCALE_ENV]: "fr" }, "de")[LOCALE_ENV], "fr");
    const mixed = withDisplayLanguage({ saropa_translate_locale: "fr" }, "de");
    assert.equal(mixed[LOCALE_ENV], undefined);
    assert.equal(mixed.saropa_translate_locale, "fr");
  });

  it("an empty PC value or no language from the host", () => {
    assert.equal(withDisplayLanguage({ [LOCALE_ENV]: "" }, "de")[LOCALE_ENV], "de");
    assert.deepEqual(withDisplayLanguage({ PATH: "p" }, ""), { PATH: "p" });
    assert.deepEqual(withDisplayLanguage({ PATH: "p" }, undefined), { PATH: "p" });
  });

  it("returns a copy and never changes the host's environment", () => {
    const base = { PATH: "p" };
    withDisplayLanguage(base, "de");
    assert.deepEqual(base, { PATH: "p" });
  });

  it("survives the child environment, which still drops the owner go-ahead", () => {
    const env = childEnvFor(withDisplayLanguage({ [OWNER_GO_ENV]: "run-it" }, "ja"), false, false);
    assert.equal(env[LOCALE_ENV], "ja");
    assert.equal(env[OWNER_GO_ENV], undefined);
  });
});
