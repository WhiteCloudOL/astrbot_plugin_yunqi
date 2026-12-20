"""Keep volatile material out of stable instructions and count each input once."""

import json

from yunqi.services.prompts import Prompts, prune_duplicates
from yunqi.services.usage import normalize_usage


def test_background_fixed_prefix_survives_changes_in_role_and_facts():
    """Template overrides change the prefix, while differing role data cannot."""
    prompts = Prompts()
    active = {k: (v, 0) for k, v in prompts.default.items()}
    data = prompts.examples["outreach"]["input"]
    reply = prompts.compile("outreach", data, active)
    changed = {**data, "persona": 'A "new" voice', "fact": {"day": "tomorrow"}}
    other = prompts.compile("outreach", changed, active)
    assert reply.fixed == other.fixed
    assert json.loads(other.dynamic) == changed
    assert (
        other.dynamic
        == prompts.compile("outreach", dict(reversed(changed.items())), active).dynamic
    )
    active["outreach"] = ("Keep it short.", 2)
    assert reply.fixed != prompts.compile("outreach", data, active).fixed
    timing = prompts.examples["timing"]["input"]
    assert prompts.compile("timing", timing, active, persona="private") == prompts.compile(
        "timing", timing, active
    )


def test_temporary_material_suppresses_only_covered_facts():
    """An unrelated temporary plugin block must not hide a pending promise."""
    story = "The last cup has a blue handle."
    payload = {
        "extension": {"persona": "Enjoys pottery.", "voice": "gentle"},
        "book": [story, "A second cup", "A second cup"],
        "shared": story,
        "promise": {"condition": "The kiln is still running."},
    }
    prune_duplicates(payload, ("Enjoys pottery.", "Knowledge:\n" + story))
    assert payload == {
        "extension": {"voice": "gentle"},
        "book": ["A second cup"],
        "promise": {"condition": "The kiln is still running."},
    }


def test_cache_evidence_is_distinct_from_default_zero_and_stream_snapshots():
    """A final cumulative output may omit the cache breakdown seen on an earlier chunk."""
    totals = {"input_other": 100, "input_cached": 0, "output": 12}
    assert normalize_usage({"usage": totals}).cached is None
    zero = {"prompt_tokens": 100, "prompt_tokens_details": {"cached_tokens": 0}}
    assert normalize_usage({"usage": zero}).cached == 0
    earlier = normalize_usage(
        {"usage": {"prompt_cache_hit_tokens": 70, "prompt_cache_miss_tokens": 30}}
    )
    final = normalize_usage({"usage": totals}).complete(earlier)
    assert (final.input_tokens, final.cached, final.output_tokens) == (100, 70, 12)
    raw = {
        "input_tokens": 18,
        "cache_creation_input_tokens": 12,
        "cache_read_input_tokens": 70,
    }
    normalized = {"input_other": 30, "input_cached": 70, "output": 9}
    result = normalize_usage({"usage": normalized, "raw_completion": {"usage": raw}})
    assert (result.input_tokens, result.cached, result.cache_write) == (100, 70, 12)
    assert normalize_usage({"usage": raw}).input_tokens == 100


def test_choice_usage_survives_empty_host_totals():
    """Non-streaming gateways can report actual costs only on the first choice."""
    raw = {
        "prompt_tokens": 110,
        "prompt_tokens_details": {"cached_tokens": 70},
        "completion_tokens": 9,
    }
    response = {
        "usage": {"input_other": 0, "input_cached": 0, "output": 0},
        "raw_completion": {"choices": [{"usage": raw}]},
    }
    usage = normalize_usage(response)
    assert (usage.input_tokens, usage.cached, usage.output_tokens) == (110, 70, 9)
    del raw["completion_tokens"]
    assert normalize_usage(response).output_tokens is None
    response["raw_completion"]["usage"] = {"prompt_tokens": 25, "completion_tokens": 3}
    assert normalize_usage(response).cached is None


def test_reported_output_cache_is_not_inferred():
    """Only provider-reported output cache values become actual usage."""
    plain = normalize_usage({"usage": {"input_tokens": 100, "output_tokens": 50}})
    assert plain.output_cached is None
    reported = normalize_usage(
        {
            "usage": {
                "input_tokens": 100,
                "output_tokens": 50,
                "output_tokens_details": {"cached_tokens": 12},
            }
        }
    )
    assert reported.output_cached == 12
    assert (
        normalize_usage(
            {
                "usage": {
                    "input_tokens": 100,
                    "output_tokens": 50,
                    "output_tokens_details": {"cached_tokens": 60},
                }
            }
        ).output_cached
        is None
    )
