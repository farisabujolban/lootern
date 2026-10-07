# Behavior tests

Python example using the standard-library unittest runner:

```python
import unittest

from app.registry import Registry


class RegistryTests(unittest.TestCase):
    def test_reports_item_present_after_add_and_absent_after_remove(self):
        registry = Registry()
        registry.add("game")
        self.assertTrue(registry.contains("game"))
        registry.remove("game")
        self.assertFalse(registry.contains("game"))
```

This example describes an interface; app.registry is not an existing project
module. Adapt it to the module under test. Assert caller-visible results.
Avoid private-field inspection and internal-call assertions that break when
implementation changes without changing behavior. Run the repository's actual
suite, and report test counts rather than treating an empty suite as success.
