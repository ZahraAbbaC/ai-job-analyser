import pytest
import json
from types import SimpleNamespace
from unittest.mock import patch

from src.exceptions import AgentExecutionError, UnknownToolError
from src.job_matcher import match_job
from src.models import JobMatchResult, SkillMatchArguments
from src.tools import get_candidate_profile
from pydantic import ValidationError


first_response = SimpleNamespace(
    status="completed",
    output=[
        SimpleNamespace(
            type="function_call",
            name="get_candidate_profile",
            arguments="{}",
            call_id="call_1"
        )
    ],
    output_text=""
)

second_response = SimpleNamespace(
    status="completed",
    output=[
        SimpleNamespace(
            type="function_call",
            name="get_candidate_profile",
            arguments="{}",
            call_id="call_2"
        )
    ],
    output_text=""
)


last_response = SimpleNamespace(
    status="completed",
    output=[
        SimpleNamespace(
            type="message",
            content=[]
        )
    ],
    output_text="Job evaluation complete"
)


def test_match_job_passes_tool_result_back_to_model():
    with patch("src.job_matcher.client.responses.create") as mock_create:
        mock_create.side_effect = [first_response, last_response]

        result = match_job("Junior Backend Engineer requiring Python.")

    assert isinstance(result, JobMatchResult)
    assert result.answer == "Job evaluation complete"
    assert result.status == "completed"
    assert result.iterations == 2
    assert mock_create.call_count == 2

    second_call_input = mock_create.call_args_list[1].kwargs["input"]
    candidate_profile = get_candidate_profile()

    function_call_output = [
        item
        for item in second_call_input
        if isinstance(item, dict) and item.get("type") == "function_call_output"
    ]
    
    assert len(function_call_output) == 1 #verifies that the agent didn't send duplicate tool results
    
    function_call_output = function_call_output[0]

    assert function_call_output["call_id"] == "call_1"
    assert json.loads(function_call_output["output"]) == candidate_profile


def test_match_job_stops_after_max_iterations():
    with patch("src.job_matcher.client.responses.create") as mock_create:
        
        mock_create.return_value = first_response

        with pytest.raises(AgentExecutionError, match="Maximum iterations reached."):
            match_job("Junior Backend Engineer requiring Python.")
        
        assert mock_create.call_count == 5


def test_match_job_reuses_cached_candidate_profile():

    expected_profile = {
        "name": "Test Candidate",
        "skills": ["Python", "SQL"],
    }
    
    with patch("src.job_matcher.client.responses.create") as mock_create:
        with patch("src.job_matcher.execute_tool") as mock_execute:
            
            mock_create.side_effect = [first_response, second_response, last_response]
            mock_execute.return_value = expected_profile

            result = match_job("Junior Backend Engineer requiring Python.")

    assert isinstance(result, JobMatchResult)
    assert result.answer == "Job evaluation complete"
    assert result.status == "completed"
    assert result.iterations == 3
    assert mock_create.call_count == 3
    assert mock_execute.call_count == 1  # Ensures that the tool was only called once, demonstrating caching

    final_input = mock_create.call_args_list[2].kwargs["input"]

    function_outputs = [
        item
        for item in final_input
        if isinstance(item, dict) and item.get("type") == "function_call_output"
    ]

    assert len(function_outputs) == 2 # verifies that the agent sent exactly two tool outputs

    assert {item["call_id"] for item in function_outputs} == {"call_1", "call_2"} # verifies that the agent sent results associated with correct tool requests

    assert (
        json.loads(function_outputs[0]["output"]) 
        == json.loads(function_outputs[1]["output"])
    ) # verifies that both results contained identical data.

    assert json.loads(function_outputs[0]["output"]) == expected_profile # combined with the previous assertion, verifies that the cached result matches the expected candidate profile data.


def test_match_job_rejects_malformed_tool_arguments():
    malformed_response = SimpleNamespace(
        status="completed",
        output=[
            SimpleNamespace(
                type="function_call",
                name="calculate_skill_match",
                # arguments="{malformed_json: true}",  # Malformed JSON
                arguments='{"required_skills": ["Python"], "candidate_skills": ',
                call_id="call_1"
            )
        ],
        output_text=""
    )

    with patch("src.job_matcher.client.responses.create") as mock_create:
        mock_create.return_value = malformed_response

        with pytest.raises(
            AgentExecutionError,
            match="Invalid JSON arguments for tool calculate_skill_match",
        ):
            match_job("Junior Backend Engineer requiring Python.")

        assert mock_create.call_count == 1
        

@pytest.mark.parametrize(
    "arguments",
    [
        '{"required_skills": ["Python"]}',
        '{"required_skills": 42, "candidate_skills": []}',
        '{"required_skills": "Python", "candidate_skills": []}',
        '[]',
        '{"required_skills": [], "candidate_skills": [], "extra": true}',
        '{"required_skills": [""], "candidate_skills": ["Python"]}',
        '{"required_skills": ["   "], "candidate_skills": ["Python"]}',
        '{"required_skills": ["Python"], "candidate_skills": [""]}',
        '{"required_skills": ["Python"], "candidate_skills": ["   "]}',
    ],
)
def test_match_job_rejects_invalid_tool_arguments(arguments):
    invalid_arguments_response = SimpleNamespace(
        status="completed",
        output=[
            SimpleNamespace(
                type="function_call",
                name="calculate_skill_match",
                arguments=arguments,
                call_id="call_1"
            )
        ],
        output_text=""
    )
    with patch("src.job_matcher.client.responses.create") as mock_create:
        mock_create.return_value = invalid_arguments_response

        with pytest.raises(
            AgentExecutionError,
            match="Invalid arguments for tool calculate_skill_match",
        )as exc_info:
            match_job("Junior Backend Engineer requiring Python.")

        assert isinstance(exc_info.value.__cause__, ValidationError)
        assert mock_create.call_count == 1


def test_skill_match_arguments_normalise_whitespace():
    skill_match_response = SimpleNamespace(
        status="completed",
        output=[
            SimpleNamespace(
                type="function_call",
                name="calculate_skill_match",
                arguments='{"required_skills": ["  Python  "], "candidate_skills": ["   Python"]}',
                call_id="call_1",
            )
        ],
        output_text="",
    )

    with patch("src.job_matcher.client.responses.create") as mock_create:
        with patch("src.job_matcher.execute_tool") as mock_execute:
            mock_create.side_effect = [skill_match_response, last_response]
            mock_execute.return_value = {}

            match_job("Junior Backend Engineer requiring Python.")

    mock_execute.assert_called_once()

    validated_arguments = mock_execute.call_args.args[1]

    assert isinstance(validated_arguments, SkillMatchArguments)
    assert validated_arguments.required_skills == ["Python"]
    assert validated_arguments.candidate_skills == ["Python"]


def test_match_job_rejects_unknown_tool():
    unknown_tool_response = SimpleNamespace(
        status="completed",
        output=[
            SimpleNamespace(
                type="function_call",
                name="some_unknown_tool",
                arguments="{}",
                call_id="call_1",
            )
        ],
        output_text="",
    )

    with patch("src.job_matcher.client.responses.create") as mock_create:
        mock_create.return_value = unknown_tool_response

        with pytest.raises(AgentExecutionError) as exc_info:
            match_job("Junior Backend Engineer requiring Python.")

    assert isinstance(exc_info.value.__cause__, UnknownToolError)
    assert mock_create.call_count == 1


@pytest.mark.parametrize(
    "arguments",
    [
        '{"unexpected": true}',
        '[]',
        'null',
        '42',
    ],
)
@pytest.mark.parametrize(
    "tool_name",
    [
        "get_candidate_profile",
        "get_job_preferences",
    ],
)
def test_match_job_rejects_invalid_empty_tool_arguments(tool_name, arguments):
    invalid_empty_tool_response = SimpleNamespace(
        status="completed",
        output=[
            SimpleNamespace(
                type="function_call",
                name=tool_name,
                arguments=arguments,
                call_id="call_1"
            )
        ],
        output_text=""
    )
    with patch("src.job_matcher.client.responses.create") as mock_create:
        mock_create.return_value = invalid_empty_tool_response

        with pytest.raises(
            AgentExecutionError,
            match=f"Invalid arguments for tool {tool_name}",
        )as exc_info:
            match_job("Junior Backend Engineer requiring Python.")

        assert isinstance(exc_info.value.__cause__, ValidationError)
        assert mock_create.call_count == 1


def test_match_job_validates_cached_tool_arguments():
    invalid_cached_response = SimpleNamespace(
        status="completed",
        output=[
            SimpleNamespace(
                type="function_call",
                name="get_candidate_profile",
                arguments='{"unexpected": true}',
                call_id="call_2",
            )
        ],
        output_text="",
    )

    with patch("src.job_matcher.client.responses.create") as mock_create:
        with patch("src.job_matcher.execute_tool") as mock_execute:
            mock_create.side_effect = [first_response, invalid_cached_response]
            mock_execute.return_value = {"name": "Test Candidate"}

            with pytest.raises(
                AgentExecutionError,
                match="Invalid arguments for tool get_candidate_profile",
            ) as exc_info:
                match_job("Junior Backend Engineer requiring Python.")

    assert isinstance(exc_info.value.__cause__, ValidationError)
    assert mock_execute.call_count == 1
    assert mock_create.call_count == 2
    