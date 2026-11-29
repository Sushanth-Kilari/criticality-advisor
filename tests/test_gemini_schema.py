"""The schema sent to Gemini must not carry array bounds, and the exact counts must still be enforced in code.

Found by a live run: Gemini answered HTTP 400 ("the specified schema produces a constraint that has too many states for serving")
to the Task 1/2 schema, and accepted the same request once `minItems`/`maxItems` were removed (string lengths and `$ref` were not the
problem). Relaxing the REQUEST must never relax what the application ACCEPTS: the reply is validated against the full Pydantic class.
"""

from __future__ import annotations

import json

import pytest

from app import prompts
from app.errors import OutputValidationError
from app.llm import GeminiGateway, gemini_json_schema
from app.schemas import Domain, DomainAssessmentLLM, QuantumAnswerLLM, QuantumLevelLLM
from tests.test_gemini_layer import _gateway, _vars

SCHEMAS = [DomainAssessmentLLM, QuantumLevelLLM, QuantumAnswerLLM]


def _keys(node, found=None):
    found = set() if found is None else found
    if isinstance(node, dict):
        for k, v in node.items():
            found.add(k)
            _keys(v, found)
    elif isinstance(node, list):
        for v in node:
            _keys(v, found)
    return found


@pytest.mark.parametrize("schema", SCHEMAS)
def test_no_array_bounds_are_sent_to_gemini_but_everything_else_is_kept(schema):
    original = schema.model_json_schema()
    sent = gemini_json_schema(schema)
    assert {"minItems", "maxItems"} & _keys(original), "the test is meaningless if the model has no array bounds"
    assert not {"minItems", "maxItems"} & _keys(sent)
    assert {"minLength", "maxLength", "enum", "required"} <= _keys(sent)  # the other constraints stay in the request
    assert ("$defs" in original) == ("$defs" in sent)
    json.dumps(sent)  # plain JSON-serialisable dict


def test_the_required_counts_are_still_told_to_the_model_in_each_arrays_description():
    sent = gemini_json_schema(DomainAssessmentLLM)["properties"]
    assert "Exactly 5 items" in sent["advantages"]["description"]
    assert "Exactly 5 items" in sent["disadvantages"]["description"]
    assert "Between 4 and 8 items" in sent["risks"]["description"]
    assert "Exactly 5 items" in gemini_json_schema(QuantumLevelLLM)["properties"]["comparisons"]["description"]


def test_the_original_pydantic_schema_is_not_mutated():
    before = json.dumps(DomainAssessmentLLM.model_json_schema(), sort_keys=True)
    gemini_json_schema(DomainAssessmentLLM)
    assert json.dumps(DomainAssessmentLLM.model_json_schema(), sort_keys=True) == before


def test_the_gateway_hands_gemini_the_relaxed_schema(settings, domain_payload):
    gw, model, _ = _gateway(settings, [DomainAssessmentLLM.model_validate(domain_payload)])
    gw._structured_for(DomainAssessmentLLM)
    assert isinstance(gw._get_model(), type(model))
    (schema, method), *_ = model.structured_requests
    assert method == "json_schema" and isinstance(schema, dict) and "maxItems" not in json.dumps(schema)


# ------------------------------------------------ the full class still decides what is accepted


@pytest.mark.parametrize("field", ["advantages", "disadvantages"])
@pytest.mark.parametrize("count", [0, 4, 6])
async def test_a_reply_with_the_wrong_number_of_pros_or_cons_is_rejected_whatever_the_request_allowed(
    settings, domain_payload, field, count
):
    wrong = dict(domain_payload)
    wrong[field] = (wrong[field] * 2)[:count]  # a plain dict, as Gemini's JSON reply arrives
    gw, _, _ = _gateway(settings, [wrong])
    with pytest.raises(OutputValidationError):
        await gw.ainvoke_structured(prompts.domain_prompt(Domain.ECOMMERCE), _vars(), DomainAssessmentLLM)


async def test_a_reply_with_the_right_counts_arrives_as_a_validated_model(settings, domain_payload):
    gw, _, _ = _gateway(settings, [dict(domain_payload)])
    result = await gw.ainvoke_structured(prompts.domain_prompt(Domain.ECOMMERCE), _vars(), DomainAssessmentLLM)
    assert isinstance(result, DomainAssessmentLLM) and len(result.advantages) == 5 and len(result.disadvantages) == 5


async def test_the_service_repairs_once_when_the_first_reply_has_the_wrong_count(settings, domain_payload):
    """Without decoder-side bounds a wrong count can now actually occur, so the repair path matters: one retry, then rejection."""
    from app.service import AdvisorService
    from app.sources import all_source_ids

    wrong = dict(domain_payload, advantages=domain_payload["advantages"][:4])
    gw, model, _ = _gateway(settings, [wrong, dict(domain_payload)])
    svc = AdvisorService(gw, settings)
    from app.schemas import DomainRequest

    result = await svc.assess(Domain.ECOMMERCE, DomainRequest(scenario_id="ecom-refund-high"))
    assert model.calls == 2 and len(result.assessment.advantages) == 5
    assert {s.id for s in result.sources} <= all_source_ids()


async def test_two_wrong_replies_in_a_row_are_rejected_not_accepted(settings, domain_payload):
    from app.schemas import DomainRequest
    from app.service import AdvisorService

    wrong = dict(domain_payload, advantages=domain_payload["advantages"][:4])
    gw, model, _ = _gateway(settings, [wrong, wrong])
    with pytest.raises(OutputValidationError):
        await AdvisorService(gw, settings).assess(Domain.ECOMMERCE, DomainRequest(scenario_id="ecom-refund-high"))
    assert model.calls == 2


def test_the_real_langchain_client_accepts_the_dict_schema_without_a_network_call(settings):
    gw = GeminiGateway(settings)
    assert gw._structured_for(DomainAssessmentLLM) is gw._structured_for(DomainAssessmentLLM)
    assert gw._structured_for(QuantumLevelLLM) is not None
    assert gw._structured_for(QuantumAnswerLLM) is not None
