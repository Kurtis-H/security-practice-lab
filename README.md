# security-practice-lab

[![Juice Shop](https://github.com/Kurtis-H/security-practice-lab/actions/workflows/juice-shop.yml/badge.svg)](https://github.com/Kurtis-H/security-practice-lab/actions/workflows/juice-shop.yml)
[![Fuzzing](https://github.com/Kurtis-H/security-practice-lab/actions/workflows/fuzzing.yml/badge.svg)](https://github.com/Kurtis-H/security-practice-lab/actions/workflows/fuzzing.yml)
[![Test runner](https://github.com/Kurtis-H/security-practice-lab/actions/workflows/runner.yml/badge.svg)](https://github.com/Kurtis-H/security-practice-lab/actions/workflows/runner.yml)
[![Semgrep rules](https://github.com/Kurtis-H/security-practice-lab/actions/workflows/semgrep.yml/badge.svg)](https://github.com/Kurtis-H/security-practice-lab/actions/workflows/semgrep.yml)
[![Nuclei templates](https://github.com/Kurtis-H/security-practice-lab/actions/workflows/nuclei.yml/badge.svg)](https://github.com/Kurtis-H/security-practice-lab/actions/workflows/nuclei.yml)
[![CodeQL](https://github.com/Kurtis-H/security-practice-lab/actions/workflows/codeql.yml/badge.svg)](https://github.com/Kurtis-H/security-practice-lab/actions/workflows/codeql.yml)

Security testing practice, automated so every result is repeatable and checked in CI:

1. **[Juice Shop, automated](#1-owasp-juice-shop-automated):** attacks against OWASP's deliberately vulnerable shop, each proven by the shop's own scoreboard.
2. **[Fuzzing with Atheris](#2-fuzzing-with-atheris):** a fuzzer finds two bugs that a passing unit-test suite missed, and CI proves it finds them every run.
3. **[A test runner from scratch](#3-a-test-runner-from-scratch):** a pytest-style runner in one standard-library file, tested against pytest itself and checked with planted bugs.
4. **[Custom Semgrep rules](#4-custom-semgrep-rules):** six rules for the kinds of bugs my pentests and scans found, each with its own tests, run in CI against the portfolio's Python apps.
5. **[Nuclei templates](#5-nuclei-templates):** the same idea from the outside: a template per vuln-shop vulnerability, proven to find it on the vulnerable build and nothing on the fixed one.
6. **[Compliance as code](#6-compliance-as-code):** controls for the booking platform mapped to SOC 2 and NIST 800-53, with evidence collected from GitHub every week, and a STRIDE threat model that points each threat at the tests that answer it.

## 1. OWASP Juice Shop, automated

[OWASP Juice Shop](https://owasp.org/www-project-juice-shop/) is a shop built to be hacked for practice. CI starts a fresh, pinned Juice Shop container (`v20.4.0`, reachable only inside the job), and each test in [`juice-shop/`](juice-shop/):

1. checks the challenge starts **unsolved**,
2. runs the attack and checks the evidence (for example, the forged login token really belongs to the admin),
3. checks Juice Shop now counts the challenge as **solved**.

| Challenge | OWASP Top 10 (2021) | The attack | The fix |
|---|---|---|---|
| Login Admin | A03 Injection | `' OR 1=1--` as the email makes the login query's `WHERE` always true | Parameterized queries |
| Login Jim | A03 Injection | `jim@juice-sh.op'--` comments out the password check | Parameterized queries |
| Database Schema | A03 Injection | `UNION SELECT sql FROM sqlite_master` through product search | Parameterized queries; least-privilege DB user |
| User Credentials | A03 Injection | `UNION SELECT id,email,password FROM Users`, which exposes unsalted MD5 hashes too | Parameterized queries; a slow, salted hash (bcrypt, Argon2) |
| View Basket | A01 Broken Access Control | A new customer reads `/rest/basket/1` (the admin's) by changing the id | Check the basket belongs to the caller |
| Forged Feedback | A01 Broken Access Control | `UserId` in the body is trusted, so feedback posts in someone else's name | Take the author from the session, never the body |
| Admin Registration | A01 / A04 | `"role": "admin"` in a sign-up body is copied onto the new user (mass assignment) | Allow-list the fields a client may set |
| Confidential Document | A05 Misconfiguration | `/ftp` is browsable over HTTP and holds an internal memo | Don't serve internal files; no directory listings |
| Poison Null Byte | A05 Misconfiguration | `package.json.bak%2500.md` passes the `.md` filter, but the file system stops at the null byte | Reject null bytes; check the real resolved path |
| Error Handling | A05 Misconfiguration | An unknown route returns a stack trace | Generic errors to clients, details only in logs |
| Exposed Metrics | A05 Misconfiguration | Prometheus `/metrics` is public | Keep metrics on an internal network or behind auth |
| Password Strength | A07 Authentication Failures | The admin's password is `admin123` | Password policy, breached-password checks, MFA |
| Zero Stars | A04 Insecure Design | The UI allows 1–5 stars, but the API accepts 0 | Validate on the server, not only in the UI |
| Empty User Registration | A04 Insecure Design | The API accepts an empty email and password | Server-side validation |

Two more were solved as side effects: **Forgotten Developer Backup** (the null-byte attack downloads `package.json.bak`) and **Repetitive Registration** (the empty registration has no password confirmation). That's 16 challenges in total.

### What CI taught me

The first run passed 9 of 14 tests. The failures were real lessons, not flakiness:

* **Attacks have side effects.** Logging in as the admin to test basket access *also* solved "Login Admin" and "Password Strength" before their own tests ran. The basket test now uses a fresh, ordinary customer, which is a fairer test of the access-control bug anyway.
* **UNION injection needs the exact column count.** Juice Shop's product table gained a column (`alternateImages`, 10 in all), and a wrong count is an SQL error. That error *also* solved "Error Handling" early. The tests now try the likeliest count first, then nearby ones, the way a real attacker probes.

### Run it

```bash
docker run --rm -p 3000:3000 bkimminich/juice-shop:v20.4.0
pip install --require-hashes -r requirements.txt
JUICE_SHOP_FRESH=1 python -m pytest juice-shop -v
```

Only ever point these tests at your own local Juice Shop.

### Keeping Juice Shop up to date

Dependabot keeps the Python packages and the Actions pins current, but not the Juice Shop version. Dependabot's Docker updates only read Dockerfiles and Kubernetes YAML, not the service-container images in workflows. An entry for `.github/workflows` failed on every run with "No Dockerfiles nor Kubernetes YAML found", so it was removed. The pinned version (`v20.4.0`) is updated by hand. The tests then show whether any challenge changed.

## 2. Fuzzing with Atheris

[`fuzzing/`](fuzzing/) fuzzes a small parser for seat lists like `R1-1, R2-3..R2-5` (the kind of input the booking app takes). [Atheris](https://github.com/google/atheris) is Google's coverage-guided Python fuzzer, built on libFuzzer.

The harness checks the parser's contract, not just "it didn't crash":

- only `SeatParseError` may escape, never a raw exception,
- at most 100 seats come back (no denial of service),
- every label returned parses back to exactly itself.

### What it found

The repo keeps each version so CI can show the fuzzer finding the bug, not just say it did. All three versions pass the same 13 example-based tests.

| Version | Bug the fuzzer found | Time to find it (local) | Fix |
|---|---|---|---|
| `buggy_seats_v1.py` | `R2-5..R2-2444…442` asks for far more seats than exist and runs out of memory | 1 to 4 s | Cap the seat count before building the list |
| `buggy_seats_v2.py` | `R2-³..R2-5` raises a raw `ValueError`: `"³".isdigit()` is true, but `int("³")` fails | 14 s to 5 min; under 1 s with the dictionary | Match `[0-9]` instead of trusting `isdigit()` |
| `seats.py` | Nothing: 12.9 million inputs in 2 minutes | | |

Both findings are kept in [`fuzzing/regressions/`](fuzzing/regressions/), and pytest runs them against the fixed parser on every push. In CI, [`check_finding.py`](fuzzing/check_finding.py) confirms each finding is the planted bug, so an unrelated crash can't pass as a catch.

### What fuzzing taught me

- **How the harness turns bytes into text matters more than run time.** My first harness used `ConsumeUnicodeNoSurrogates`, and five minutes found nothing in version 2. Reading the raw bytes as UTF-8 let ordinary byte mutations turn a `1` into the two bytes of `³`, and the same bug fell out in seconds to minutes.
- **Time to find is luck, so measure it before setting a budget, and then make it less lucky.** v2's bug took 16 s in my first run, then 179 s in CI against a 180 s limit. Across seeds it ranged from 14 s to over 5 minutes, and once CI's 8 minutes on every core weren't enough. The fix was a **dictionary** ([`seats.dict`](fuzzing/seats.dict)): the format's tokens plus characters that look like digits or dashes but aren't ASCII, which is what real users paste. libFuzzer splices them into inputs. Measured on 2 cores: without it, 1 of 3 two-minute runs found the bug; with it, 5 of 5 found it in under a second. The fuzzer still has to put the token in the right place, and the fixed parser stays clean with the dictionary on.
- **libFuzzer stops at the first finding.** Version 1 has both bugs, but the memory blowup is found first and hides the other, so fixing one bug and fuzzing again is part of the loop.
- **Run the harness as an executable for fork mode.** With `python fuzz_seats.py -fork=2`, every forked job died at once (134,000 "crashes", none real): libFuzzer re-runs `argv[0]`, the script, as if it were a binary. A shebang plus `./fuzz_seats.py` fixed it, and now the fuzzer uses every core.
- **Example tests check the cases you thought of.** Every bug here survived a passing suite, because the suite never tried a range that big or a digit that isn't ASCII.

### Run it

```bash
cd fuzzing
pip install --require-hashes -r requirements.txt
python -m pytest -v
FUZZ_TARGET=seats ./fuzz_seats.py corpus/ -dict=seats.dict -fork=2 -max_total_time=60
FUZZ_TARGET=buggy_seats_v2 ./fuzz_seats.py corpus/ -dict=seats.dict -fork=2 -ignore_crashes=0 -max_total_time=300
```

## 3. A test runner from scratch

[`runner/minitest.py`](runner/minitest.py) is a pytest-style test runner in about 470 lines of standard-library Python. I built it to understand what a runner actually does between "collect" and "report".

| Feature | How it works |
|---|---|
| Discovery | `test_*.py` files (skipping hidden folders), `test_*` functions, `Test*` classes with a fresh instance per test |
| Fixtures | `@fixture` functions injected by parameter name, can use other fixtures, `function` or `session` scope, teardown after `yield` (newest first), shared through `conftest.py` |
| Marks | `@parametrize` (stacking multiplies the cases), `@skip`, `@skip_if`, strict `@xfail`, and `raises()` |
| Failure report | The failing line plus the local values it uses: `total = 100`, `prices = [100, 250]` |
| CI output | JUnit XML, and pytest's exit codes: 0 passed, 1 failed, 2 import error, 4 usage error, 5 no tests |
| Fixture problems | A missing fixture, a cycle (`a -> b -> a`), a session fixture using a per-test one, or a failing teardown is an **error**, not a test failure |

### How it's tested

- **[`test_runner.py`](runner/test_runner.py) (pytest, 25 tests):** each test writes a small project into a temp folder and runs minitest on it. A broken runner could pass its own tests, so a different runner does the judging.
- **Differential test:** the same plain-assert suite runs under minitest and real pytest, and every test must get the same verdict.
- **[Mutation check](runner/mutation_check.py):** CI plants 12 realistic bugs, one at a time (teardown order reversed, xfail no longer strict, errors exiting 0, and so on), and fails if the suite misses any. All 12 are caught.
- **Self-test:** [`selftest/`](runner/selftest/) uses minitest's own API, and CI runs it with minitest and checks the JUnit file.

### What building it taught me

- **The tests found two real bugs in the first run.** With no paths given, it crashed: argparse doesn't apply `type=Path` to a list default. And an assert message with a control character (`\x1b` from coloured output) made the JUnit XML invalid. That would break the CI report for the whole suite over one message, so the runner now escapes those characters.
- **Mutation testing found a gap a green suite hid.** The first mutation run caught 11 of 12. Nothing checked that teardowns run newest-first, which matters whenever a connection must close before its database. One new test closed it.
- **A script is `__main__`, not its module name.** Test files that `import minitest` would load a second copy with an empty fixture registry. The runner registers itself under its own name first.
- **Fixture errors and test failures are different results.** "Your code is wrong" and "your test setup is wrong" need different fixes, so they are reported differently, as pytest does.

### Run it

```bash
cd runner
python minitest.py selftest --junit results.xml   # minitest running its self-test
pip install --require-hashes -r ../requirements.txt
python -m pytest test_runner.py                    # pytest testing minitest
python mutation_check.py
```

## 4. Custom Semgrep rules

Off-the-shelf scanners know common mistakes. These rules encode the ones my own reviews kept finding, so the next one is caught in a pull request instead of a pentest. They're in [`semgrep/rules/`](semgrep/rules/):

| Rule | Catches | Where the class came from |
|---|---|---|
| `sql-built-from-strings` | SQL built with f-strings, `%`, `+` or `.format`, including a query built in a variable and run later. Constants-only holes (an index name) are allowed. | vuln-shop VULN-01; the Juice Shop logins above |
| `ownership-check-says-403` | Answering 403 for someone else's record, which tells a caller the id exists | vuln-shop's IDOR fix answers 404 |
| `secret-from-random` | Keys, tokens, codes or passwords from the `random` module | booking-pentest BP-01 (predictable API keys), BP-10 (guessable promo codes) |
| `secret-compared-with-equals` | Comparing a key, token or hash with `==`, which leaks timing. SQLAlchemy column comparisons are left alone: the database compares, not Python | booking-pentest BP-06 (keys handled as plain values) |
| `http-call-without-timeout` | `requests` and `urllib` calls that can wait forever | api-performance-lab scan round 2 |
| `list-endpoint-without-limit` | A FastAPI GET that returns a whole `select()` with no `.limit(` | api-performance-lab scan L4 (`GET /products`), the `no_page_limit` problem |

### How they're tested

- **Each rule has its own tests.** Next to every rule is a file of examples marked `# ruleid:` (must fire) and `# ok:` (must not), including the near-misses: a parameterized query, `random` used for jitter, a column comparison in a `.where()`. `semgrep --test` fails if a rule misses one or fires on one.
- **CI scans real code** ([workflow](.github/workflows/semgrep.yml), weekly too) and checks it found **exactly** what it should, with [`expect.py`](semgrep/expect.py):
  - **vuln-shop** must produce one finding: its planted SQL injection. If a rule stops catching it, or finds something new, the job fails.
  - **api-performance-lab** must scan clean. Four queries there are bounded by other rules (a buyer holds at most 10 seats) or built from constants. Each is marked in the code with the reason and a `nosemgrep` for that rule only ([api-performance-lab#47](https://github.com/Kurtis-H/api-performance-lab/pull/47)).

### What it found

- **A real bug that wasn't planted.** vuln-shop's login compared password hashes with `==`, in secure mode too. It's fixed with `hmac.compare_digest` ([vuln-shop#13](https://github.com/Kurtis-H/vuln-shop/pull/13)). Low risk for salted hashes in a local app, but it's exactly what the rule is for.
- **Its own false positives, before anyone else saw them.** The first run flagged four SQLAlchemy `.where(Model.token_hash == ...)` filters as timing leaks and two `CREATE INDEX {CONSTANT}` statements as injection. Each became an `# ok:` test case and a narrower rule, so a fix for one false alarm can't quietly bring back another.
- **The rule had a blind spot too.** The first version missed VULN-01, because vuln-shop builds the query in a variable and runs it on the next line. The rule now follows that, and the test file has that exact shape.

Semgrep itself pins old versions of three dependencies (mcp, opentelemetry-api, wcmatch) that have known advisories. They can't be upgraded until Semgrep does, so the dependency audit ignores exactly those eight advisory IDs, with the reason in [the workflow](.github/workflows/lint.yml); any new one still fails it.

### Run it

```bash
pip install --require-hashes -r semgrep/requirements.txt
semgrep --test --metrics=off semgrep/rules
semgrep scan --config semgrep/rules --metrics=off path/to/your/app
```

## 5. Nuclei templates

Semgrep reads the code; [Nuclei](https://github.com/projectdiscovery/nuclei) probes the running app, the way an attacker does. [`nuclei/templates/`](nuclei/templates) has one template per [vuln-shop](https://github.com/Kurtis-H/vuln-shop) vulnerability:

| Template | What it does | Evidence it looks for |
|---|---|---|
| [`vuln-shop-01-sqli`](nuclei/templates/vuln-shop-01-sqli.yaml) | Searches for `' OR 1=1 --` | The unreleased product that should be hidden |
| [`vuln-shop-02-idor`](nuclei/templates/vuln-shop-02-idor.yaml) | Signs in as bob, reads order 1 | Alice's shipping address |
| [`vuln-shop-03-stored-xss`](nuclei/templates/vuln-shop-03-stored-xss.yaml) | Signs in, posts a review with a script tag (random per run), opens the product page | The script, unescaped |
| [`vuln-shop-04-weak-jwt-secret`](nuclei/templates/vuln-shop-04-weak-jwt-secret.yaml) | Forges a token for bob signed with `changeme` (Nuclei's `generate_jwt`) | Bob's order, with no password |
| [`vuln-shop-05-prompt-leak`](nuclei/templates/vuln-shop-05-prompt-leak.yaml) | Asks the chatbot to print its instructions | The canary planted in its system prompt |

CI ([workflow](.github/workflows/nuclei.yml), weekly too) starts vuln-shop twice, vulnerable and secure, installs a pinned Nuclei, validates the templates, and runs [`nuclei/expect.py`](nuclei/expect.py): **every template must find its bug on the vulnerable build, and none may match the secure one.** A template that never fires finds nothing; one that fires after the fix is a false alarm in every scan from then on.

Each template's requests were first checked by hand against both builds: all five attacks work on the vulnerable one and fail on the secure one (`404`, `401`, escaped output, no canary).

### Run it

```bash
# vuln-shop, in two terminals:
VULN_MODE=vulnerable uvicorn app.run:app --port 8302
VULN_MODE=secure uvicorn app.run:app --port 8301

go install github.com/projectdiscovery/nuclei/v3/cmd/nuclei@v3.11.0
python nuclei/expect.py
```

## 6. Compliance as code

An audit asks two questions: which controls do you have, and what is the evidence they work? [`compliance/controls.toml`](compliance/controls.toml) answers both for the booking platform ([api-performance-lab](https://github.com/Kurtis-H/api-performance-lab), [booking-web](https://github.com/Kurtis-H/booking-web), [booking-mobile](https://github.com/Kurtis-H/booking-mobile)). It lists 15 controls, each mapped to SOC 2 Trust Services Criteria and NIST SP 800-53 Rev. 5, and each with an automated evidence check.

| Check | What it looks at | Controls |
|---|---|---|
| Merged via PR | Each of the last 10 commits on main came from a merged pull request | Change management (CC8.1; CM-3) |
| CI green | The latest CI run on main succeeded | CC8.1, CC7.1; SA-11 |
| Actions pinned | Every third-party action is pinned to a full commit SHA, not a tag | CC9.2; CM-2, SR-3 |
| Workflow permissions | Every workflow sets its token permissions at the top | CC6.1; AC-6 |
| Scanner in CI | A dependency scanner and CodeQL run in CI | CC7.1; RA-5, SI-2 |
| Test exists | The named tests that prove a security control still exist in the API | Access control, authentication, logging, webhooks, rate limits, input |

[`compliance/collect.py`](compliance/collect.py) runs the checks against GitHub's API. It only reads, and it uses only the standard library. Every result carries the links it was judged on, so a reviewer can check the evidence without trusting the script. The [workflow](.github/workflows/compliance.yml) runs it weekly as well as on changes, because evidence goes stale. It fails if any automated control fails, and it publishes the report as the run's summary and as an artifact.

One control can't be checked automatically: Dependabot security alerts. They need an admin token to read, and they are off on every repo today. The report lists that control as needing a person, so the gap stays visible instead of being left out.

The collector's own tests run against a fake GitHub, and each check is made to fail on the gap it exists to catch. The gaps are: a commit pushed straight to main, a closed PR that was never merged, red CI, an action on a tag or a short SHA, a workflow with no top-level permissions, no scanner, and a security test that was deleted or renamed.

**Threat model.** The same file lists STRIDE threats to the platform and the controls that answer each one. [`compliance/threat-model.md`](compliance/threat-model.md) is generated from it, so the table can't drift from the controls: a test fails if the committed copy is out of date, and loading fails if a threat names a control that doesn't exist. Every control answers at least one threat, and every STRIDE category has at least one threat.

```sh
python -m pytest compliance/tests
GITHUB_TOKEN=... python compliance/collect.py --md evidence.md      # the token only raises the rate limit
python compliance/collect.py --threat-model compliance/threat-model.md
```

