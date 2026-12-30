"""Tests for the Arazzo Runner CLI."""

import argparse
import asyncio
import json
from unittest.mock import MagicMock, patch

import pytest

from arazzo_runner import ArazzoRunner
from arazzo_runner.__main__ import handle_execute_workflow
from arazzo_runner.models import ExecutionState, WorkflowExecutionResult, WorkflowExecutionStatus


def _make_two_step_runner(status_code: int) -> ArazzoRunner:
    arazzo_doc = {
        "arazzo": "1.0.1",
        "info": {"title": "Test", "version": "1.0.0"},
        "sourceDescriptions": [
            {"name": "petstore", "url": "http://example.com/openapi.yaml", "type": "openapi"}
        ],
        "workflows": [
            {
                "workflowId": "run",
                "steps": [
                    {
                        "stepId": "create",
                        "operationId": "createPet",
                        "successCriteria": [{"condition": "$statusCode == 200"}],
                        "outputs": {"petId": "$response.body#/id"},
                    },
                    {
                        "stepId": "fetch",
                        "operationId": "getPet",
                        "parameters": [
                            {"name": "petId", "in": "path", "value": "$steps.create.outputs.petId"}
                        ],
                        "successCriteria": [{"condition": "$statusCode == 200"}],
                    },
                ],
            }
        ],
    }
    openapi_doc = {
        "openapi": "3.0.0",
        "info": {"title": "Petstore", "version": "1.0.0"},
        "servers": [{"url": "http://example.com"}],
        "paths": {
            "/pets": {
                "post": {
                    "operationId": "createPet",
                    "responses": {"200": {"description": "OK"}, "201": {"description": "Created"}},
                }
            },
            "/pets/{petId}": {
                "get": {
                    "operationId": "getPet",
                    "parameters": [
                        {
                            "name": "petId",
                            "in": "path",
                            "required": True,
                            "schema": {"type": "string"},
                        }
                    ],
                    "responses": {"200": {"description": "OK"}},
                }
            },
        },
    }

    mock_http = MagicMock()
    resp = MagicMock()
    resp.status_code = status_code
    resp.headers = {"content-type": "application/json"}
    resp.json.return_value = {"id": "1"}
    resp.text = json.dumps({"id": "1"})
    mock_http.request.return_value = resp

    return ArazzoRunner(
        arazzo_doc=arazzo_doc,
        source_descriptions={"petstore": openapi_doc},
        http_client=mock_http,
    )


def test_execute_workflow_exits_nonzero_when_earlier_step_fails() -> None:
    """Workflow failing on a non-final step must exit non-zero."""
    runner = _make_two_step_runner(status_code=201)
    args = argparse.Namespace(
        arazzo_path="workflow.arazzo.yaml",
        workflow_id="run",
        inputs="{}",
        server_variables="{}",
    )

    with patch("arazzo_runner.__main__.ArazzoRunner.from_arazzo_path", return_value=runner):
        with pytest.raises(SystemExit) as exc_info:
            asyncio.run(handle_execute_workflow(None, args))

    assert exc_info.value.code == 1


def test_execute_workflow_exits_nonzero_on_error_status() -> None:
    """Any workflow execution returning ERROR status must exit non-zero."""
    mock_runner = MagicMock()
    mock_runner.execute_workflow.return_value = WorkflowExecutionResult(
        status=WorkflowExecutionStatus.ERROR,
        workflow_id="run",
        error="Step failed success criteria",
    )
    mock_runner.execution_states = {"exec-1": ExecutionState(workflow_id="run")}
    args = argparse.Namespace(
        arazzo_path="workflow.arazzo.yaml",
        workflow_id="run",
        inputs="{}",
        server_variables="{}",
    )

    with patch("arazzo_runner.__main__.ArazzoRunner.from_arazzo_path", return_value=mock_runner):
        with pytest.raises(SystemExit) as exc_info:
            asyncio.run(handle_execute_workflow(None, args))

    assert exc_info.value.code == 1


def test_execute_workflow_exits_zero_on_workflow_complete() -> None:
    """A workflow that completes successfully must exit 0."""
    runner = _make_two_step_runner(status_code=200)
    args = argparse.Namespace(
        arazzo_path="workflow.arazzo.yaml",
        workflow_id="run",
        inputs="{}",
        server_variables="{}",
    )

    with patch("arazzo_runner.__main__.ArazzoRunner.from_arazzo_path", return_value=runner):
        with pytest.raises(SystemExit) as exc_info:
            asyncio.run(handle_execute_workflow(None, args))

    assert exc_info.value.code == 0
