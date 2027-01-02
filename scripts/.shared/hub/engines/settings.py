"""Engine settings: model, placeholder modes, prompt adapters and Ollama options (WS10, owner guidance R32).

The two benchmark decisions are settings here, not constants, so the E1b
result (WS15) sets them without a code change:

* **D7, the model.** ``model`` is empty by default: the model comes from the
  model table's choice (``hub.models``, global or per language, D12). A tag
  here overrides it for every language.
* **D8, the placeholder mode.** ``modes`` holds the base mode and per-kind
  overrides (``hub.prompts.modes``); ``per_model`` lets a model have its own
  modes, output form and adapter (plan 3.6: "the config stores the winning
  mode per model and per span type"). A project's ``placeholder_modes``
  block (project config) applies last.

They live in the C15 shared settings under ``engine`` (``translate.py
settings set engine.<field> ...``), checked by ``check``.

| Field | Default | Why |
|---|---|---|
| ``model`` | none (model table choice) | D7 waits on E1b |
| ``adapters`` | ``index-translate`` -> ``index_translate`` | prompt format per model family; models with a profile (``hub.prompts.profiles``) get theirs without a pattern |
| ``modes`` | tag, with brace, dollar, printf raw | plan 3.6 recommendation, D8 to confirm |
| ``structured`` | false | plan 3.6: per model by benchmark |
| ``per_model`` | none | winning mode per model after E1b |
| ``temperature`` / ``retry_temperature`` | 0.1 / 0.3 | plan 3.9 step 2 range 0.1-0.4 |
| ``seed`` | 42 | repeatable answers (benchmark value) |
| ``num_ctx`` | 2048 | plan 5.6 default |
| ``keep_alive`` | ``10m`` | held while a run lasts; unloaded at its end |
| ``split_chars`` | 200 | plan 3.9 step 4 (contacts' split length) |
| ``timeout_seconds`` | 300 | covers a cold load of a 6 GB model |
| ``port`` | 11434 | Ollama's port; the host is always 127.0.0.1 |
| ``think_off`` | true | Qwen3.5 hybrid thinkers run with thinking off |
| ``offload_models`` | none | models allowed partly on the CPU (D16 reviewer only) |
| ``step_down`` | none | model -> smaller models to try, in order, when it will not load (plan 6.7) |
| ``batch_size`` | 1 | strings per request (plan 3.6 batches); 1 is off until E1b measures it |
| ``stream`` | true | streamed answers, so a stall is seen (plan 6.7) |
| ``stall_seconds`` | 30 | no token for this long mid-answer parks the string (plan 6.7) |
| ``ollama_models`` | none (Ollama's own choice) | the model folder the person chose for Ollama; the hub shows the steps to apply it and never edits Ollama's settings |
| ``llamacpp_folder`` | none (``saropa-llamacpp`` inside Ollama's model folder) | where the hub keeps llama-server and the ``@llama.cpp`` model files (``hub.engines.llamacpp.places``); best on an NVMe drive (the n-gram table is read from disk) |
| ``llamacpp_port`` | 11480 | the hub's llama-server port; the host is always 127.0.0.1 |
| ``llamacpp_quant`` | none (best that fits) | a quant name that overrides the choice by memory (``hub.engines.llamacpp.fit``) |
| ``llamacpp_n_cpu_moe`` | none (from free card memory) | expert layers kept in system memory, overriding the live split |
| ``llamacpp_moe_cache_mib`` | none (off) | llama.cpp's expert cache on the card in MiB; untested on the owner's card, so off until measured |

``step_down`` only ever names models the owner wrote there: the hub never
picks a model on its own (plan 3.9 "never fall back to an engine the
project did not allow"). ``batch_size`` stays 1 by default because batch
answers are untested on real models; the pilot (bugs/human) says how to try
it.
"""
from __future__ import annotations

import copy
import fnmatch
from collections.abc import Mapping
from dataclasses import dataclass, field

from hub.prompts import builder, profiles
from hub.prompts import modes as md

SECTION = "engine"
DEFAULTS: dict = {
    "model": None,
    # Kept as shipped (the settings page and its fixture list this default). The adapter of a model with its
    # own prompt format also comes from its profile (hub.prompts.profiles: Index-Translate, Hy-MT2, Hy-MT3), so
    # a model is covered whether or not a pattern is written here; a pattern written here wins over the profile.
    "adapters": {"*index-translate*": "index_translate", "*Index-Translate*": "index_translate"},
    "modes": {"base": md.RECOMMENDED_BASE, "per_kind": dict(md.RECOMMENDED_PER_KIND)},
    "structured": False,
    "per_model": {},
    "temperature": 0.1,
    "retry_temperature": 0.3,
    "seed": 42,
    "num_ctx": 2048,
    "keep_alive": "10m",
    "split_chars": 200,
    "timeout_seconds": 300,
    "port": 11434,
    "think_off": True,
    "offload_models": [],
    "step_down": {},
    "batch_size": 1,
    "stream": True,
    "stall_seconds": 30,
    "ollama_models": None,
    # The hub's own llama.cpp server (hub.engines.llamacpp) for @llama.cpp models.
    "llamacpp_folder": None,
    "llamacpp_port": 11480,
    "llamacpp_quant": None,
    "llamacpp_n_cpu_moe": None,
    "llamacpp_moe_cache_mib": None,
}
# More strings than this in one request would crowd num_ctx for no measured gain.
MAX_BATCH = 20
_PER_MODEL_KEYS = ("modes", "structured", "adapter")


@dataclass(frozen=True)
class ModelPlan:
    """What one model gets: its adapter, placeholder modes and output form."""

    adapter: str
    modes: md.ModeConfig
    structured: bool
    # From the model's profile (hub.prompts.profiles), empty for a model without one: the card's sampling
    # sent with every call, the context window floor and whether the ``think`` field is sent.
    options: Mapping = field(default_factory=dict)
    min_num_ctx: int = 0
    send_think: bool = True


@dataclass(frozen=True)
class EngineSettings:
    """The ``engine`` settings resolved with defaults (see the module table)."""

    data: Mapping = field(default_factory=lambda: copy.deepcopy(DEFAULTS))

    def __getattr__(self, name: str):
        """Field access (``settings.num_ctx``); unknown names raise AttributeError."""
        data = object.__getattribute__(self, "data")
        if name in DEFAULTS:
            return data.get(name, DEFAULTS[name])
        raise AttributeError(name)

    def plan_for(self, model: str, project_modes: Mapping | None = None) -> ModelPlan:
        """Adapter, modes and output for *model*: defaults, then per-model, then the project's block."""
        own = dict(self.per_model.get(model) or {})
        profile = profiles.profile_for(model)
        adapter = own.get("adapter") or self._adapter(model, profile)
        modes = md.from_mapping(self.modes, md.ModeConfig())
        # The mode the model was rated in comes before the person's per-model and project choices, so those
        # still win; a model without a profile skips this step and keeps the global modes as before.
        if profile is not None and profile.mode:
            modes = md.from_mapping({"base": profile.mode}, modes)
        modes = md.from_mapping(own.get("modes"), modes)
        modes = md.from_mapping(project_modes, modes)
        structured = bool(own.get("structured", self.structured))
        if profile is None:
            return ModelPlan(adapter, modes, structured)
        return ModelPlan(adapter, modes, structured, dict(profile.options), profile.min_num_ctx, profile.send_think)

    def num_ctx_for(self, model: str) -> int:
        """The context window to load *model* with: the setting, raised to the model profile's floor."""
        profile = profiles.profile_for(model)
        return max(int(self.num_ctx), profile.min_num_ctx if profile else 0)

    def _adapter(self, model: str, profile: profiles.ModelProfile | None = None) -> str:
        """The first ``adapters`` pattern that matches the tag, else the model profile's adapter, else ``default``."""
        for pattern, name in (self.adapters or {}).items():
            if fnmatch.fnmatchcase(model, pattern):
                return name
        # A model with its own prompt format (hub.prompts.profiles) gets that adapter; the rest keep the default.
        if profile is not None:
            return profile.adapter
        return builder.DefaultAdapter.name


def resolve(section: Mapping | None) -> EngineSettings:
    """Settings from the C15 ``engine`` block; missing fields take the defaults."""
    data = copy.deepcopy(DEFAULTS)
    data.update(copy.deepcopy(dict(section or {})))
    return EngineSettings(data)


def load(hub_root) -> EngineSettings:
    """The current ``engine`` settings; a damaged settings file gives the defaults (like the daemon's)."""
    from hub import (
        settings,  # noqa: PLC0415 - hub.settings validates this section through check()
    )
    try:
        return resolve((settings.view(hub_root).get("shared") or {}).get(SECTION))
    except settings.SettingsError:
        return EngineSettings()


def _positive(value: object, kind: type) -> bool:
    """A positive number of *kind* that is not a bool."""
    return isinstance(value, kind) and not isinstance(value, bool) and value > 0


def check(value: object, where: str = SECTION) -> list[str]:
    """Every problem of an ``engine`` block (empty when valid); C15 calls this."""
    if not isinstance(value, Mapping):
        return [f"{where}: must be an object"]
    problems: list[str] = []
    for key, item in value.items():
        at = f"{where}.{key}"
        # A typo would silently leave the default in force.
        if key not in DEFAULTS:
            problems.append(f"{at}: unknown setting")
        elif key == "model" and item is not None and not (isinstance(item, str) and item.strip()):
            problems.append(f"{at}: a model tag, or null for the model table's choice")
        elif key == "offload_models" and not (
                isinstance(item, list) and all(isinstance(x, str) and x.strip() for x in item)):
            problems.append(f"{at}: a list of model tags")
        elif key == "adapters":
            problems += _adapters(item, at)
        elif key == "modes":
            problems += _modes(item, at)
        elif key == "per_model":
            problems += _per_model(item, at)
        elif key == "step_down":
            problems += _step_down(item, at)
        elif key == "batch_size" and not (_positive(item, int) and item <= MAX_BATCH):
            problems.append(f"{at}: a whole number from 1 to {MAX_BATCH}")
        elif key == "stall_seconds" and not _positive(item, (int, float)):
            problems.append(f"{at}: a positive number of seconds")
        elif key in ("structured", "think_off", "stream") and not isinstance(item, bool):
            problems.append(f"{at}: must be true or false")
        elif key in ("temperature", "retry_temperature") and not (
                isinstance(item, (int, float)) and not isinstance(item, bool) and 0 <= item <= 2):
            problems.append(f"{at}: a number from 0 to 2")
        elif key in ("seed", "num_ctx", "split_chars", "port") and not _positive(item, int):
            problems.append(f"{at}: a positive whole number")
        elif key == "timeout_seconds" and not _positive(item, (int, float)):
            problems.append(f"{at}: a positive number of seconds")
        elif key == "ollama_models" and item is not None and not (isinstance(item, str) and item.strip()):
            problems.append(f"{at}: a folder path, or null for Ollama's own choice")
        elif key == "llamacpp_folder" and item is not None and not (isinstance(item, str) and item.strip()):
            problems.append(f"{at}: a folder path, or null for the default")
        elif key == "llamacpp_port" and not (_positive(item, int) and item < 65536):
            problems.append(f"{at}: a port number from 1 to 65535")
        elif key == "llamacpp_quant" and item is not None and not (isinstance(item, str) and item.strip()):
            problems.append(f"{at}: a quant name such as UD-IQ4_XS, or null for the best that fits")
        elif key == "llamacpp_n_cpu_moe" and item is not None and not (
                isinstance(item, int) and not isinstance(item, bool) and 0 <= item <= 200):
            problems.append(f"{at}: a whole number of layers from 0, or null for the live split")
        elif key == "llamacpp_moe_cache_mib" and item is not None and not _positive(item, int):
            problems.append(f"{at}: a positive number of MiB, or null for off")
        elif key == "keep_alive" and not (isinstance(item, str) and item.strip()):
            problems.append(f"{at}: a duration such as 10m")
    return problems


def _step_down(item: object, at: str) -> list[str]:
    """Model tag -> list of smaller model tags (no tag listed under itself)."""
    if not isinstance(item, Mapping):
        return [f"{at}: an object of model tag to a list of smaller model tags"]
    problems: list[str] = []
    for tag, smaller in item.items():
        if not (isinstance(smaller, list) and all(isinstance(x, str) and x.strip() for x in smaller)):
            problems.append(f"{at}.{tag}: a list of model tags")
        elif tag in smaller:
            problems.append(f"{at}.{tag}: lists itself")
    return problems


def step_down_chain(settings: EngineSettings, model: str) -> list[str]:
    """*model*, then the smaller models the owner listed for it, without repeats."""
    chain = [model]
    for tag in (settings.step_down or {}).get(model) or []:
        if tag not in chain:
            chain.append(tag)
    return chain


def _adapters(item: object, at: str) -> list[str]:
    """Pattern -> adapter name; every name must be a known adapter."""
    if not isinstance(item, Mapping):
        return [f"{at}: an object of model tag pattern to adapter name"]
    return [f"{at}.{p}: unknown adapter {n!r}" for p, n in item.items() if n not in builder.ADAPTERS]


def _modes(item: object, at: str) -> list[str]:
    """A mode block: base and per_kind (``hub.prompts.modes.check``)."""
    if not isinstance(item, Mapping):
        return [f"{at}: an object with base and per_kind"]
    return [f"{at}.{p}" for p in md.check(item.get("base", md.RECOMMENDED_BASE), item.get("per_kind") or {})]


def _per_model(item: object, at: str) -> list[str]:
    """Model tag -> {modes, structured, adapter}."""
    if not isinstance(item, Mapping):
        return [f"{at}: an object of model tag to its settings"]
    problems: list[str] = []
    for tag, own in item.items():
        if not isinstance(own, Mapping):
            problems.append(f"{at}.{tag}: an object")
            continue
        for key, val in own.items():
            if key not in _PER_MODEL_KEYS:
                problems.append(f"{at}.{tag}.{key}: unknown setting")
            elif key == "modes":
                problems += _modes(val, f"{at}.{tag}.modes")
            elif key == "structured" and not isinstance(val, bool):
                problems.append(f"{at}.{tag}.structured: must be true or false")
            elif key == "adapter" and val not in builder.ADAPTERS:
                problems.append(f"{at}.{tag}.adapter: unknown adapter {val!r}")
    return problems


def model_for(settings: EngineSettings, locale: str, models_dir) -> str | None:
    """D7 as configuration: the engine setting's tag, else the model table's choice for *locale*.

    The model table (``hub.models``, D12) stores a global choice and
    per-language choices; its ``version`` field is the Ollama tag. None
    means nobody chose a model yet, and a run refuses to guess one.
    """
    # An explicit engine setting wins for every language.
    if settings.model:
        return settings.model
    from hub.models import model_settings  # noqa: PLC0415 - model table, loaded on use
    choice = model_settings.selection_for_locale(models_dir, locale)
    return (choice or {}).get("version") or None


def other_models(settings: EngineSettings, locale: str, models_dir, main: str) -> list[str]:
    """The models besides *main* the settings already name for *locale*, in the order a second try asks them.

    The hub never picks a model on its own (plan 3.9), so only these count: the owner's ``step_down`` list of
    *main*, then the model table's choice for the language and the global one, which an ``engine.model``
    setting or a per-language choice would otherwise hide. Whether one is installed is for the backend to say.
    """
    from hub.models import model_settings  # noqa: PLC0415 - model table, loaded on use
    chosen = (model_settings.selection_for_locale(models_dir, locale), model_settings.load_selection(models_dir))
    tags = [*step_down_chain(settings, main)[1:], *((c or {}).get("version") for c in chosen)]
    return [tag for tag in dict.fromkeys(tags) if tag and tag != main]
