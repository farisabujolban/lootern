"""Reviewed dynamic names for Vulture. Static input only, never execute this file.

Vulture matches names across its scanned files, even for qualified attributes.
Keep each exception explicit; see docs/design/coverage-and-unused-python.md.
"""

from typing import Any

dynamic: Any = None

_ = (
    # FastAPI registers these nested callbacks in app/factory.py.
    dynamic.invalid_request,
    dynamic.app_error,
    dynamic.unexpected_error,
    dynamic.chat,
    dynamic.create_conversation,
    dynamic.get_conversation,
    dynamic.delete_conversation,
    dynamic.answer_clarification,
    dynamic.cancel_clarification,
    # FastAPI routes and Pydantic validation in app/voice.py.
    dynamic.voice_status,
    dynamic.start_voice,
    dynamic.stop_voice,
    dynamic.read_reply,
    dynamic.browser_origin,
    # LangGraph dispatches these saver overrides through its checkpoint protocol.
    dynamic.put,
    dynamic.put_writes,
    # LangGraph TypedDict fields are addressed by dictionary keys.
    dynamic.original_request,
    dynamic.committed_history,
    dynamic.accepted_clarifications,
    dynamic.evidence_calls,
    dynamic.fresh_prices,
    dynamic.repair,
    # Pydantic serializes conversation timestamps into HTTP/checkpoint records.
    dynamic.answer_at,
    dynamic.expires_at,
    dynamic.health,
    # FastAPI registers the OAuth redirect callback in app/security.py.
    dynamic.oauth_redirect,
    # Pydantic reads configuration, serializes fields, and calls validators by name.
    # contracts.py defines the API/schema fields; settings.py defines the source hook.
    dynamic.model_config,
    # Pydantic validates and serializes the clarification/continuation contracts.
    dynamic.prompt,
    dynamic.coherent,
    dynamic.round,
    dynamic.unique_questions,
    dynamic.progress,
    dynamic.pending_attachment_references,
    dynamic.bounded,
    dynamic.error_code,
    # AttemptView serializes dispatch evidence consumed by the web recovery flow.
    dynamic.continuation_status,
    dynamic.original_submission_id,
    # Tool contracts use Pydantic validators/serialization and dynamic filter families.
    dynamic.meaning,
    dynamic.ok,
    dynamic.returned_rows,
    dynamic.truncated,
    dynamic.genre_ids,
    dynamic.tag_ids,
    dynamic.developer_ids,
    dynamic.publisher_ids,
    dynamic.windows,
    dynamic.mac,
    dynamic.linux,
    dynamic.release_date,
    dynamic.calendar_date,
    dynamic.categories,
    dynamic.unique_ids,
    dynamic.date_range,
    dynamic.trim_keywords,
    dynamic.bounded_query,
    dynamic.bounded_questions,
    # Pydantic validates display selections and serializes the acknowledgment.
    dynamic.unique_keys,
    dynamic.nonblank_title,
    dynamic.attachment_id,
    dynamic.row_width,
    dynamic.row_count,
    # Pydantic invokes attachment validators during response/checkpoint validation.
    dynamic.bounded_tables,
    dynamic.validate_table_shape,
    dynamic.history,
    dynamic.data_type,
    dynamic.nullable,
    dynamic.definition,
    dynamic.nonblank,
    dynamic.omitted_conversation_fields,
    dynamic.settings_customise_sources,
    dynamic.env_settings,
    dynamic.dotenv_settings,
    dynamic.file_secret_settings,
    dynamic.require_reader,
    dynamic.default_blank_values,
    dynamic.parse_port,
    # Pydantic validates document queries and exact passage offsets.
    dynamic.nonblank_query,
    dynamic.exact_offsets,
    # LangGraph reads this TypedDict field through string keys.
    dynamic.grounded_answer_repairs,
    # FastAPI dispatches the existing read-only evidence pages.
    dynamic.evidence_page,
    # LangChain invokes this evaluation callback with completed model output.
    dynamic.on_llm_end,
    # Ragas invokes the judge through its structured LLM interface.
    dynamic.agenerate,
    # ConnectionOptions keys are unpacked into Psycopg connection keyword arguments.
    dynamic.dbname,
    dynamic.user,
    dynamic.password,
    dynamic.connect_timeout,
    dynamic.application_name,
    # Alembic discovers revision metadata and rollback callbacks in both revisions.
    dynamic.down_revision,
    dynamic.branch_labels,
    dynamic.depends_on,
    dynamic.downgrade,
    # HTMLParser.feed dispatches this override in scripts/check_image.py.
    dynamic.handle_starttag,
    # LangChain calls the fake model overrides in tests/fakes.py and test_integration.py.
    # The unused parameters preserve its model protocol, including keyword callers.
    dynamic._llm_type,
    dynamic.bind_tools,
    dynamic._generate,
    # LangChain invokes the async scripted retry model through this override.
    dynamic._agenerate,
    dynamic.stop,
    dynamic.run_manager,
    # LangChain dispatches evaluation-local callbacks and reads these flags.
    # scripts/promptfoo_adapter.py observes real model starts and graph outputs.
    dynamic.on_chat_model_start,
    dynamic.on_chain_end,
    dynamic.run_inline,
    dynamic.raise_error,
    # Promptfoo loads its Python provider function by name from evals/promptfoo.yaml.
    dynamic.call_api,
    # Pytest reads the module-level integration marker in tests/test_integration.py.
    dynamic.pytestmark,
    # FastAPI registers fixture-only routes in tests/browser_server.py.
    dynamic.reset,
    dynamic.release,
    # BaseHTTPRequestHandler dispatches these in the stalled Chroma fixture.
    dynamic.do_GET,
    dynamic.do_POST,
    # Fixture-only admission controls exercise accepted-but-undispatched answers.
    dynamic.hold,
    dynamic.unhold,
    dynamic.state,
    dynamic.editor,
    # Pytest injects the tests/test_clean_data.py fixture by argument name.
    dynamic.workdir,
    # FastAPI registers the upload endpoint; pytest discovers the autouse fixture.
    dynamic.upload,
    dynamic.fixture_upload,
    dynamic.isolated_dotenv,
    # Starlette registers the multipart parser's closing boundary callback.
    dynamic.on_end,
)
