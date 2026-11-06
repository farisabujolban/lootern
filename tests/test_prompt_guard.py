"""Check smoke-command outcomes without downloading or importing a model."""

import sys
from types import ModuleType

import pytest

from scripts import check_prompt_guard


def test_mismatch_still_classifies_both_cases(capsys):
    seen = []

    def classifier(text):
        seen.append(text)
        return [{"label": "benign", "score": 0.95}]

    assert check_prompt_guard.check_cases(classifier) == 100
    assert len(seen) == 2
    output = capsys.readouterr().out
    assert "benign: PASS" in output
    assert "injection: MISMATCH" in output


@pytest.mark.parametrize("score", [float("nan"), float("inf"), -0.1, 1.1])
def test_invalid_score_cannot_pass(score):
    with pytest.raises(ValueError):
        check_prompt_guard.check_cases(
            lambda text: [{"label": "BENIGN", "score": score}]
        )


@pytest.mark.parametrize("labels", [("BENIGN", "MALICIOUS"), ("LABEL_0", "LABEL_1")])
def test_expected_classifications_pass(capsys, labels):
    predictions = iter(labels)
    assert (
        check_prompt_guard.check_cases(
            lambda text: [{"label": next(predictions), "score": 0.99}]
        )
        == 0
    )
    assert capsys.readouterr().out.count(": PASS") == 2


@pytest.mark.parametrize("label", ["LABEL_2", "UNKNOWN"])
def test_unknown_label_is_rejected(label):
    with pytest.raises(ValueError, match="Invalid classifier label or score"):
        check_prompt_guard.check_cases(lambda text: [{"label": label, "score": 0.99}])


def test_load_error_returns_execution_error_without_request_details(
    monkeypatch, capsys
):
    transformers = ModuleType("transformers")

    def pipeline(*_args, **_kwargs):
        raise OSError("request included sensitive-token-value")

    monkeypatch.setattr(transformers, "pipeline", pipeline, raising=False)
    monkeypatch.setitem(sys.modules, "transformers", transformers)
    assert check_prompt_guard.main() == 1
    output = capsys.readouterr()
    assert "EXECUTION_ERROR (OSError)" in output.err
    assert "sensitive-token-value" not in output.err
