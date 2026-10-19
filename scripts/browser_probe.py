"""Require real Playwright and axe failures in disposable browser specifications."""

import os
import signal
import sys
from uuid import uuid4

from scripts.browser_checks import (
    DIST,
    ROOT,
    build_metadata,
    built_server,
    child,
    interrupted,
)

SPEC = """
import { test, expect, scan } from './fixtures'

test('detects a broken send control', async ({ page }) => {
    await page.goto('/')
    const send = page.getByRole('button', { name: 'Ask Lootern' })
    await send.evaluate((button) => { (button as HTMLButtonElement).disabled = true })
    await expect(send, 'Broken send control must fail').toBeEnabled()
})

test('detects a missing image alternative', async ({ page }, info) => {
    await page.goto('/')
    await page.evaluate(() => {
        const image = document.createElement('img')
        image.src = 'data:image/gif;base64,R0lGODlhAQABAIAAAAAAAP///ywAAAAAAQABAAACAUwAOw=='
        document.querySelector('main')!.append(image)
    })
    await scan(page, info, 'deliberately-broken-image')
})
"""


def main() -> None:
    import json

    signal.signal(signal.SIGTERM, interrupted)
    signal.signal(signal.SIGINT, interrupted)
    output = ROOT / "artifacts/browser" / f"probe-{uuid4().hex}"
    spec = ROOT / "apps/web/tests/browser" / f"probe-{uuid4().hex}.spec.ts"
    try:
        spec.write_text(SPEC)
        with built_server(DIST, 0, output) as url:
            metadata = output / "build.json"
            metadata.write_text(json.dumps(build_metadata(DIST)))
            with (output / "probe.log").open("wb") as log:
                with child(
                    [
                        "pnpm",
                        "--filter",
                        "@lootern/web",
                        "exec",
                        "playwright",
                        "test",
                        spec.name,
                        "--project=desktop",
                        "--reporter=list",
                        "--output",
                        str(output / "test-results"),
                    ],
                    env={
                        **os.environ,
                        "LOOTERN_TEST_URL": url,
                        "LOOTERN_TEST_METADATA": str(metadata),
                    },
                    stdout=log,
                    stderr=log,
                ) as process:
                    result = process.wait(timeout=180)
            text = (output / "probe.log").read_text()
            if result != 1 or not all(
                marker in text
                for marker in ("2 failed", "image-alt", "Broken send control")
            ):
                raise RuntimeError(
                    f"Enforcement probe did not detect both faults. See {output}"
                )
        print(
            f"Playwright and axe rejected both disposable faults. Diagnostics: {output}"
        )
    finally:
        spec.unlink(missing_ok=True)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        raise SystemExit(130) from None
    except Exception as exc:
        print(str(exc), file=sys.stderr)
        raise SystemExit(1) from None
