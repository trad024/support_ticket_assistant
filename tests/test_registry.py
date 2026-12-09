from src.prompts import load_prompt
from src.prompts.registry import fill, prompt_names, to_mlflow


def test_every_prompt_folder_is_discovered_and_has_an_alias():
    from src.config import load_models
    names = prompt_names()
    assert names == ["answer", "answer_weak", "extract"]
    assert set(names) <= set(load_models()["prompts"]), "every prompt needs an alias in config/models.yaml"


def test_variables_convert_but_json_braces_stay():
    t = 'Return {"answer": "...", "citations": []}\n{passages}\n<m>{message}</m>'
    m = to_mlflow(t)
    assert m == 'Return {"answer": "...", "citations": []}\n{{passages}}\n<m>{{message}}</m>'
    assert fill(m, passages="P", message="M") == 'Return {"answer": "...", "citations": []}\nP\n<m>M</m>'


def test_conversion_matches_already_registered_extract_prompts():
    # extract v1-v5 were registered with {ticket} -> {{ticket}}; the generic rule must give the same text,
    # otherwise the sync would refuse them as "edited after registration"
    for v in ("v1", "v4", "v5"):
        t = load_prompt("extract", v)[1]
        assert to_mlflow(t) == t.replace("{ticket}", "{{ticket}}")
