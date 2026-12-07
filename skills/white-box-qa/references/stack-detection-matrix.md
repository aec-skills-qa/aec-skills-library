# Stack Detection Matrix

`detect_stack.py` matches indicator files anywhere in the project tree (skipping SKIP_DIRS — vendored deps, VCS, build output, evidence). Seven stacks are supported in v1.

| Stack | Indicator files | Runner | Linter | Coverage files | SAST |
|---|---|---|---|---|---|
| python | `pyproject.toml`, `requirements.txt`, `setup.py`, `setup.cfg`, `Pipfile` | `pytest` | `ruff` | `coverage.xml`, `.coverage` | `bandit` |
| nodejs | `package.json` | `jest` | `eslint` | `lcov.info`, `coverage-summary.json` | `semgrep` |
| typescript | `package.json` + `tsconfig.json` | `jest` | `eslint` | `lcov.info`, `coverage-summary.json` | `semgrep` |
| go | `go.mod` | `go test` | `golangci-lint` | `cover.out` | `semgrep` |
| java | `pom.xml`, `build.gradle`, `build.gradle.kts` | `mvn test` | `checkstyle` | `jacoco.xml` | `semgrep` |
| ruby | `Gemfile` | `rspec` | `rubocop` | `coverage/.resultset.json` | `semgrep` |
| rust | `Cargo.toml` | `cargo test` | `clippy` | `tarpaulin-report.xml` | `semgrep` |
| dotnet | `*.sln`, `*.csproj`, `*.vbproj`, `*.fsproj`, `packages.config`, `Directory.Packages.props` (inclui .NET Framework clássico e SDK-style) | `dotnet test` | `dotnet format` | `coverage.cobertura.xml` | `semgrep` (regras C#) |

Notes:

- `typescript` is reported in addition to `nodejs` when both `package.json` and `tsconfig.json` exist.
- `primary_stack` is the first detected stack (indicator iteration order).
- Multiple stacks may be detected (polyglot repos) — all appear in `detected_stacks`.
- `dotnet` covers both SDK-style projects and .NET Framework clássico. F3 dinâmico
  (`dotnet test`) é **SDK-only**; .NET Framework clássico é avaliado estaticamente —
  testes dinâmicos não são executados (limitação documentada, sem msbuild/vstest).

## Frameworks, test runners and coverage paths (JS/TS)

Beyond the base stacks, `detect_stack.py` reports three additive list fields — `frameworks`, `test_runners`, `coverage_paths` — populated only when a concrete signal is present (empty lists otherwise). Detection is conservative: an absent or unreadable `package.json` never infers a framework.

| Subtype | Signal | Emits |
|---|---|---|
| Angular (subtype of JS/TS) | `angular.json` present, or `@angular/core` in `package.json` deps/devDeps | `frameworks: ["angular"]` |
| Karma | `karma.conf.js` / `karma.conf.ts`, or `karma` in deps | `test_runners` includes `karma` |
| Jasmine | `jasmine` / `jasmine-core` in deps | `test_runners` includes `jasmine` |

When any framework or test runner is detected, `coverage_paths` includes `coverage/**/lcov.info` — Angular/Karma nest the lcov report under `coverage/<project>/`. The base `detected_stacks` (`nodejs` / `typescript`) is unchanged: Angular is reported in addition to, not instead of, the JS/TS stack.

## Docker and CI detection

- `has_docker`: `Dockerfile` present in the project root.
- `has_ci` / `ci_files`: any of `.github/workflows`, `.gitlab-ci.yml`, `Jenkinsfile`, `bitbucket-pipelines.yml`.

## Unknown stack

If no indicator matches, `detected_stacks` is empty, `primary_stack` is `null`, and `unknown` is `true`. The assessment then proceeds by static review only (no runner is assumed).
