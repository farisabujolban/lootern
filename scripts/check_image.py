"""Check the built image over HTTP and verify required-startup failures."""

import argparse
import json
import subprocess
import time
from contextlib import contextmanager
from html.parser import HTMLParser
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from uuid import uuid4


def docker(*args):
    return subprocess.check_output(
        ["docker", *args], text=True, stderr=subprocess.STDOUT
    ).strip()


@contextmanager
def container(image, environment, *, missing_assets=False):
    name = f"lootern-ci-app-{uuid4().hex}"
    args = ["run", "-d", "--name", name, "-p", "127.0.0.1::8000"]
    for key, value in environment.items():
        args.extend(["-e", f"{key}={value}"])
    if missing_assets:
        args.extend(["--mount", "type=tmpfs,destination=/app/apps/web/dist"])
    try:
        docker(*args, image)
        yield name
    finally:
        subprocess.run(
            ["docker", "rm", "-f", "-v", name],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


class Assets(HTMLParser):
    def __init__(self):
        super().__init__()
        self.urls = set()

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        attribute = "src" if tag == "script" else "href" if tag == "link" else None
        url = values.get(attribute) if attribute else None
        if url and url.startswith("/"):
            self.urls.add(url)


def request(base, path, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = Request(base + path, data=data, headers={"Content-Type": "application/json"})
    try:
        response = urlopen(req, timeout=3)
    except HTTPError as exc:
        response = exc
    with response:
        return response.status, response.headers, response.read()


def check_serving(image, environment):
    with container(image, environment) as name:
        port = docker("port", name, "8000/tcp").rsplit(":", 1)[1]
        base = f"http://127.0.0.1:{port}"
        deadline = time.monotonic() + 60
        while True:
            state = json.loads(docker("inspect", "--format", "{{json .State}}", name))
            require(state["Running"], "Configured application exited during startup.")
            try:
                status, _, body = request(base, "/health")
                if status == 200:
                    require(
                        json.loads(body) == {"status": "ready"}, "Invalid health body."
                    )
                    break
            except (URLError, TimeoutError, ConnectionError):
                pass
            require(
                time.monotonic() < deadline, "Built application did not become healthy."
            )
            time.sleep(0.5)
        require(docker("exec", name, "id", "-u") != "0", "Application runs as root.")
        runtime_env = json.loads(
            docker("inspect", "--format", "{{json .Config.Env}}", name)
        )
        require(
            not any(value.startswith("POC_DB_PASSWORD=") for value in runtime_env),
            "Owner credential reached app.",
        )
        status, headers, page = request(base, "/")
        require(
            status == 200 and "text/html" in headers["Content-Type"],
            "Built page was not served as HTML.",
        )
        parser = Assets()
        parser.feed(page.decode())
        require(
            any(url.endswith(".js") for url in parser.urls),
            "No built JavaScript referenced.",
        )
        require(
            any(url.endswith(".css") for url in parser.urls), "No built CSS referenced."
        )
        for url in parser.urls:
            status, headers, body = request(base, url)
            require(status == 200 and bool(body), f"Referenced asset missing: {url}")
            if url.endswith(".js"):
                require(
                    "javascript" in headers["Content-Type"],
                    "Wrong JavaScript content type.",
                )
            if url.endswith(".css"):
                require(
                    "text/css" in headers["Content-Type"], "Wrong CSS content type."
                )
        status, _, body = request(base, "/openapi.json")
        require(status == 200, "OpenAPI unavailable.")
        operation = json.loads(body)["paths"]["/api/chat"]["post"]
        require(
            operation["operationId"] == "chat", "Chat operation missing from OpenAPI."
        )
        for path in ("/docs", "/redoc"):
            require(request(base, path)[0] == 200, f"API documentation missing: {path}")
        status, headers, body = request(base, "/api/chat", {"message": " "})
        error = json.loads(body)
        require(
            status == 422 and error["error"]["code"] == "invalid_request",
            "Invalid request contract failed.",
        )
        require(headers["X-Request-ID"] == error["request_id"], "Request IDs differ.")
    print(
        "Built image passed page, asset, API documentation, validation, and health checks."
    )


def check_failure(image, environment, expected, *, missing_assets=False):
    with container(image, environment, missing_assets=missing_assets) as name:
        deadline = time.monotonic() + 60
        while True:
            state = json.loads(docker("inspect", "--format", "{{json .State}}", name))
            if not state["Running"]:
                require(state["ExitCode"] != 0, "Invalid startup exited successfully.")
                logs = docker("logs", name)
                require(
                    expected in logs,
                    f"Startup failed without expected reason: {expected}",
                )
                break
            require(
                time.monotonic() < deadline,
                f"Invalid startup stayed running: {expected}",
            )
            time.sleep(0.5)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", nargs="?", default="lootern-poc:ci")
    args = parser.parse_args()
    # Deliberately fake app-only credentials. No valid chat/provider call is made.
    environment = {
        "POC_READER_PASSWORD": "ci-reader",
        "GOOGLE_API_KEY": "ci-no-provider-calls",
        "POC_DB_PORT": "5432",
    }
    check_serving(args.image, environment)
    check_failure(args.image, environment, "Built frontend assets", missing_assets=True)
    check_failure(
        args.image,
        {**environment, "POC_READER_PASSWORD": ""},
        "Missing POC_READER_PASSWORD",
    )
    check_failure(
        args.image, {**environment, "POC_DB_PORT": "0"}, "POC_DB_PORT must be between"
    )
    check_failure(
        args.image, {**environment, "GOOGLE_API_KEY": ""}, "Add GOOGLE_API_KEY"
    )
    print(
        "Built image rejected missing assets, missing credentials, and invalid configuration."
    )


if __name__ == "__main__":
    main()
