# ADR 006: Use FastAPI for the Python chat backend

**Related issue:** [#41](https://github.com/farisabujolban/lootern/issues/41)

**Related decisions:** [ADR 004: Psycopg 3 and explicit SQL](004-use-psycopg3.md),
[ADR 005: LangChain](005-use-langchain.md),
[ADR 007: React, TypeScript, and Vite](007-use-react-typescript-vite.md), and
[ADR 010: Container delivery](010-containerize-built-application.md)

## Context and decision drivers

Lootern's [proposal](https://github.com/farisabujolban/lootern/blob/92c1fff74bc53f1cf8c7a3806a365fba706cc91f/docs/proposal.md#implementation-plan)
specifies a simple Python web interface connected to an LLM agent and
PostgreSQL. The chosen product interface is one chat page. Users ask about
games through that page; the agent accesses the database through internal
Python tools. Those tools do not each need a public API endpoint.

The backend needs a small HTTP boundary between the browser and Python:
accept a message and conversation context, validate the request, invoke the
agent, and return an answer or a useful error. Typed request and response
contracts, independent API testing, and a simple local startup drive the choice.
The decision does not assume a large service or a measured performance need.

## Decision and rationale

Use **FastAPI as the Python web backend**, running through a supported server
such as [Uvicorn](https://fastapi.tiangolo.com/deployment/manually/).
Keep the initial application entry points small:

| Entry point | Responsibility |
| --- | --- |
| `GET /` | Serve the built React chat page. |
| `POST /api/chat` | Validate a chat request, invoke the agent, and return its answer or an error. |

Serve the frontend's built JavaScript and CSS through
[static-file handling](https://fastapi.tiangolo.com/tutorial/static-files/).
Asset routes and generated API documentation support the application; they
do not add game-browsing features or expose database tools directly.

Define request and response models explicitly. FastAPI's
[Pydantic request validation](https://fastapi.tiangolo.com/tutorial/body/)
and [automatic API documentation](https://fastapi.tiangolo.com/features/)
support that contract even with one chat API. The route delegates to the
LangChain agent defined in ADR 005. Database tools use Psycopg 3 as defined
in ADR 004, keeping the SQL and agent logic separate from HTTP handling.

Use FastAPI's [built-in OpenAPI generation](https://fastapi.tiangolo.com/tutorial/first-steps/#openapi)
to describe the chat API from its route definitions and Pydantic models.
Expose `/openapi.json`, Swagger UI at `/docs`, and ReDoc at `/redoc` for
local API documentation. Document request examples, the success schema,
and each defined error response. Declare
[additional response models](https://fastapi.tiangolo.com/advanced/additional-responses/)
explicitly, including the custom validation-error envelope, so documentation
matches runtime behavior. Keep the generated specification as the API contract
instead of maintaining a separate handwritten copy.

Swagger UI supports manual request inspection. Automated API checks use
[pytest and FastAPI's TestClient](https://fastapi.tiangolo.com/tutorial/testing/)
to verify responses and failures repeatedly. A separate Postman workflow is
optional. OpenAPI can later support TypeScript client generation; selecting a
generator and adding that build step are separate implementation choices.

For the built application, FastAPI serves the frontend and API from the same
origin. During frontend development, Vite serves the interface and forwards
API requests to FastAPI as described in ADR 007. This preserves one Python
application server for the built application while allowing frontend
development without rebuilding on every edit.

ADR 010 packages this built server and frontend together in one application
image. That delivery choice preserves the same-origin API and asset serving
defined here.

## Alternatives and rationale

| Alternative | When it would fit | Why not selected for this scope |
| --- | --- | --- |
| [Flask](https://flask.palletsprojects.com/en/stable/) | A small Python application emphasizing HTML templates and straightforward routes | It can support this application, but typed JSON validation and API documentation would need additional choices. FastAPI includes those capabilities in the selected API approach. |
| [Streamlit](https://docs.streamlit.io/develop/api-reference/chat) | A Python-only chat interface with less separate frontend setup | It can provide the chat interface directly. FastAPI instead supplies an explicit HTTP contract for the separate React frontend; pairing Streamlit with FastAPI would still require that API integration. |

Two endpoints are compatible with either FastAPI or Flask. The selection
rests on typed request/response contracts and API documentation, not endpoint
count or a claim that other frameworks are inadequate.

## Consequences and boundaries

The backend has explicit contracts that can be tested independently of the
interface. The accepted cost is maintaining an HTTP server and coordinating
its contract with the frontend. Validation does not establish that model
answers or SQL results are correct; the agent and database tools require
their own checks.

The implementation must translate agent, provider, and database failures
into useful responses, handle connection and agent resource lifetimes, and
choose an execution model compatible with those integrations. Conversation
history, isolation, request limits, and timeout behavior need explicit
definitions. Detailed contracts and agent execution limits remain under
[#42](https://github.com/farisabujolban/lootern/issues/42), with restricted
database permissions under [#43](https://github.com/farisabujolban/lootern/issues/43).

At the [inspected repository revision](https://github.com/farisabujolban/lootern/tree/92c1fff74bc53f1cf8c7a3806a365fba706cc91f),
the Python application is unimplemented. This record selects the backend;
it does not add dependencies or establish a working chat endpoint.

## Follow-up and revisit conditions

Reference the decision in the design index when integrating it. Add FastAPI
and its server dependencies through uv during implementation and commit
dependency metadata with the lockfile. Define the chat contract and verify
successful replies, rejected inputs, failure responses, and frontend asset
delivery. Verify the OpenAPI request, success, and error schemas against the
implemented contract and check Swagger UI with a representative chat request.
Document how to build and start the application.

Revisit if interface requirements change enough to favor an integrated
Python UI, or application requirements exceed the current HTTP design.
Preserve this rationale in a linked successor ADR if the framework changes.
