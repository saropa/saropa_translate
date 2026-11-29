"""Shared adapter machinery: request shape, token budget, answer parsing, retry hints.

An adapter owns one model family's prompt format (plan 5.9: "per-model prompt
format, sampling, placeholder modes, output parsing"). Everything that must be
identical across adapters lives here, so a difference between two candidates
in the report comes from the prompt format and the weights, not from one
adapter sending a smaller context or parsing answers differently.
"""
from __future__ import annotations

import hashlib
import json
import math
from collections import Counter
from dataclasses import dataclass, field

from bench import codec

# Plan 5.6: num_ctx is sent on every request, always; default 2048.
DEFAULT_NUM_CTX = 2048
# Plan 3.9 step 2: the retry raises temperature (0.1 to 0.4, per benchmark).
RETRY_TEMPERATURE = 0.3
# Fixed seed so a rerun with the same weights repeats its sampled tokens.
SEED = 42
# keep_alive while a candidate is being run; the runner unloads with 0 after.
RUN_KEEP_ALIVE = "10m"
OUTPUTS = ("plain", "structured")

# JSON schema for structured output (plan 3.6: {"translation": string}).
STRUCTURED_SCHEMA = {
    "type": "object",
    "properties": {"translation": {"type": "string"}},
    "required": ["translation"],
}


def estimate_tokens(text: str) -> int:
    """Rough token count: UTF-8 bytes / 3, at least 1 (an estimate, never measured here)."""
    return max(1, math.ceil(len(text.encode("utf-8")) / 3))


def num_predict_for(source: str) -> int:
    """Plan 5.6: num_predict = 4 x source tokens + 64."""
    return 4 * estimate_tokens(source) + 64


def prompt_hash(body: dict) -> str:
    """SHA-256 over the canonical JSON of the whole request body (model, messages, options, format)."""
    canon = json.dumps(body, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canon.encode("utf-8")).hexdigest()


@dataclass
class BuiltRequest:
    """One Ollama /api/chat body plus what the runner needs to score its answer."""
    body: dict
    encoded: codec.Encoded
    output: str
    est_prompt_tokens: int
    # Warnings the dry run prints, such as a prompt that may not fit num_ctx.
    warnings: list[str] = field(default_factory=list)

    @property
    def hash(self) -> str:
        """Prompt hash shown in the dry run and stored with every result."""
        return prompt_hash(self.body)


class Adapter:
    """Base class; subclasses set ``name``, ``modes``, ``default_mode`` and build messages."""

    name = "base"
    modes: tuple[str, ...] = ()
    default_mode = "raw"
    # Output forms this family can be asked for. A model whose required
    # message format has no room for a JSON instruction narrows this.
    outputs: tuple[str, ...] = OUTPUTS
    # Whether to send "think": false. Only hybrid thinking models accept the
    # field meaningfully; families without a thinking mode leave it out, so
    # the server never sees an option the model does not have.
    send_think = True
    # Locales the model does not support (plan 5.7: Hy-MT2 is excluded for
    # sw). The planner skips them and the dry run says so.
    excluded_locales: frozenset[str] = frozenset()

    def messages(self, row: dict, locale: str, encoded: codec.Encoded, mode: str,
                 output: str, defect_lines: list[str]) -> list[dict]:
        """Chat messages for one request; implemented per model family."""
        raise NotImplementedError

    def encode_mode(self, mode: str) -> str:
        """Codec mode behind an adapter mode ("native" maps to a codec mode per adapter)."""
        return "raw" if mode == "native" else mode

    def build(self, model: str, base_options: dict, row: dict, locale: str, mode: str,
              output: str, num_ctx: int = DEFAULT_NUM_CTX, defect_lines: list[str] | None = None,
              retry: bool = False) -> BuiltRequest:
        """Full request body for *row* in *locale*; deterministic for identical inputs."""
        if mode not in self.modes:
            raise ValueError(f"{self.name} has no mode {mode!r}; it supports {self.modes}")
        if output not in self.outputs:
            raise ValueError(f"{self.name} has no output {output!r}; it supports {self.outputs}")
        # A locale the model does not support is refused, never sent anyway.
        if locale in self.excluded_locales:
            raise ValueError(f"{self.name} does not support locale {locale!r}")
        encoded = codec.encode(row["english"], self.encode_mode(mode))
        if row.get("context") and encoded.mapping:
            # The context must name spans in the form the model sees (plan 3.6:
            # never names that are not in the string), so "{0} is a port"
            # becomes "ZZ0ZZ is a port" in sentinel mode.
            context = row["context"]
            for stand_in, original in encoded.mapping:
                context = context.replace(original, stand_in)
            row = {**row, "context": context}
        msgs = self.messages(row, locale, encoded, mode, output, defect_lines or [])
        options = dict(base_options)
        options["num_ctx"] = num_ctx
        options["num_predict"] = num_predict_for(row["english"])
        options.setdefault("seed", SEED)
        if retry:
            options["temperature"] = RETRY_TEMPERATURE
        body = {
            "model": model,
            "messages": msgs,
            "stream": False,
            "keep_alive": RUN_KEEP_ALIVE,
            "options": options,
        }
        if self.send_think:
            # Qwen3.5-based hybrid thinkers: the Index-Translate card requires
            # thinking off, and the 2026-11-29 Qwen run used think:false too.
            body["think"] = False
        if output == "structured":
            body["format"] = STRUCTURED_SCHEMA
        est = sum(estimate_tokens(m["content"]) for m in msgs) + 16 * len(msgs)
        warnings = []
        # Plan 5.6: truncation must be detectable; warn before the run when
        # the estimate already exceeds the window.
        if est + options["num_predict"] > num_ctx:
            warnings.append(f"estimated prompt {est} + num_predict {options['num_predict']} exceeds num_ctx {num_ctx}")
        return BuiltRequest(body, encoded, output, est, warnings)

    def parse(self, content: str, output: str) -> tuple[str | None, str | None]:
        """(translation, error). Plain answers are taken as returned; nothing is repaired."""
        if output == "plain":
            return content, None
        try:
            data = json.loads(content)
        except ValueError as exc:
            return None, f"structured answer is not JSON: {exc}"
        # A JSON answer that lacks the field is a format failure, not a translation.
        if not isinstance(data, dict) or not isinstance(data.get("translation"), str):
            return None, "structured answer has no string 'translation' field"
        return data["translation"], None


def _times(n: int) -> str:
    """'1 time' / '3 times', so prompts read as plain English."""
    return f"{n} time" if n == 1 else f"{n} times"


def element_list(encoded: codec.Encoded) -> str:
    """'{count} (1 time, a placeholder), <x1/> (1 time, a web address)' for the prompt."""
    return ", ".join(f"{form} ({_times(count)}, {desc})" for form, count, desc in encoded.elements)


def defect_lines(encoded: codec.Encoded, answer: str, finding_ids: list[str]) -> list[str]:
    """Plan 3.6: retry prompts name the exact defect, in the form the model sees."""
    lines: list[str] = []
    got = Counter()
    for form, count, _desc in encoded.elements:
        got[form] = answer.count(form)
        # Name each element whose count changed, with both numbers.
        if got[form] != count:
            lines.append(f"Your answer had {form} {_times(got[form])}; the English has it {_times(count)}.")
    ids = set(finding_ids)
    if "edge_whitespace" in ids:
        lines.append("Keep the leading and trailing spaces of the English text exactly.")
    if "newline_count" in ids:
        lines.append("Keep the same number of line breaks as the English text.")
    if ids & {"icu_parse", "icu_skeleton", "icu_branch_spans", "icu_category_invalid", "icu_pound"}:
        lines.append("Keep the ICU message frame exactly: argument names, the plural/select keyword, "
                     "every selector and every brace. Translate only the text inside the branches.")
    if ids & {"prompt_leak", "control_token"}:
        lines.append("Return only the translated text, with no notes and no instructions.")
    if "residue" in ids and not lines:
        lines.append("Your answer contained broken markers. Copy each fixed element exactly as written.")
    if "pair_order" in ids:
        lines.append("Keep each opening and closing marker in the same order and nesting as the English.")
    return lines
