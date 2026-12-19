---
paths:
  - "tests/**"
---

# Testing

Use pytest and pytest-asyncio. Keep strict warnings. Never contact live models in CI.
Run `just test`. Mirror feature tests under `tests/features/<domain>/`. Keep tests of shared
code independent of all examples. Test gates with a passing and a failing case.

## Test value

A test must fail on a plausible regression of a business rule or of a visible behavior. Name
that regression before you write the test.

- Search for tests of the same behavior first. Extend or replace them; do not add a copy.
- Test a behavior once, at the cheapest layer: pure logic without the DB, a service with
  `db_session`, a route only for the status, the validation and the envelope.
- Assert the outcome: a return value, stored state, an error key or a response. Assert a mock
  call only when the call is the contract (a publish, an external request).
- Build the data so that only the branch under test gives the result. Use exact matchers.
- A check for absence (no row, no call) also asserts a positive result.
- Use fixed data and a fixed clock. Never depend on test order, random values or real waits.
- Do not test a library, a framework default, a constant or code without a caller.

Prove that each new test can fail: break the code under test (remove the guard, flip the
condition, move the boundary by one), run the test and see it fail. Then restore the code.
A flaky test is a defect. Fix the cause; do not add retries or longer waits.

`tests/conftest.py` sets `RATE_LIMIT_PER_MINUTE=0`, so a long suite never reaches the limit.
Test the limit on a `SecurityMiddleware` with a fake clock, or on a throwaway app after a
monkeypatch of `api_config`.
