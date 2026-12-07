"""Static lookup tables for White-Box QA stack detection.

This module holds only data — no logic. ``detect_stack.py`` imports these
tables and iterates over them so the detection logic stays data-driven and
the orchestrator script stays small. Dict insertion order is significant:
the report emits stacks, frameworks and runners in the order they appear
here, so reordering an entry changes the JSON output.
"""

# stack -> indicator filenames that prove the stack is present
STACK_INDICATORS: dict[str, list[str]] = {
    "python": ["pyproject.toml", "requirements.txt", "setup.py", "setup.cfg", "Pipfile"],
    "nodejs": ["package.json"],
    "go": ["go.mod"],
    "java": ["pom.xml", "build.gradle", "build.gradle.kts"],
    "ruby": ["Gemfile"],
    "rust": ["Cargo.toml"],
    "dotnet": ["*.sln", "*.csproj", "*.vbproj", "*.fsproj",
               "packages.config", "Directory.Packages.props"],
}

# stack -> default test runner command reported for that stack
STACK_RUNNERS: dict[str, str] = {
    "python": "pytest",
    "nodejs": "jest",
    "typescript": "jest",
    "go": "go test",
    "java": "mvn test",
    "ruby": "rspec",
    "rust": "cargo test",
    "dotnet": "dotnet test",
}

# stack -> default linter reported for that stack
STACK_LINTERS: dict[str, str] = {
    "python": "ruff",
    "nodejs": "eslint",
    "typescript": "eslint",
    "go": "golangci-lint",
    "java": "checkstyle",
    "ruby": "rubocop",
    "rust": "clippy",
    "dotnet": "dotnet format",
}

# stack -> coverage artifact filenames produced by that stack's tooling
STACK_COVERAGE_FILES: dict[str, list[str]] = {
    "python": ["coverage.xml", ".coverage"],
    "nodejs": ["lcov.info", "coverage-summary.json"],
    "typescript": ["lcov.info", "coverage-summary.json"],
    "go": ["cover.out"],
    "java": ["jacoco.xml"],
    "ruby": [".resultset.json"],
    "rust": ["tarpaulin-report.xml"],
    "dotnet": ["coverage.cobertura.xml"],
}

# stack -> default SAST tool reported for that stack
STACK_SAST_TOOLS: dict[str, str] = {
    "python": "bandit",
    "nodejs": "semgrep",
    "typescript": "semgrep",
    "go": "semgrep",
    "java": "semgrep",
    "ruby": "semgrep",
    "rust": "semgrep",
    "dotnet": "semgrep",
}

# CI indicator paths checked at the project root
CI_INDICATORS: list[str] = [
    ".github/workflows",
    ".gitlab-ci.yml",
    "Jenkinsfile",
    "bitbucket-pipelines.yml",
]

# framework -> (indicator filenames, package.json dependency markers).
# A framework is reported when any indicator file exists OR any dep marker
# is present. Insertion order fixes the order frameworks appear in output.
FRAMEWORK_MARKERS: dict[str, tuple[list[str], list[str]]] = {
    "angular": (["angular.json"], ["@angular/core"]),
}

# test runner -> (karma-style config filenames, package.json dep markers).
# A runner is reported when any config file exists OR any dep marker is
# present. Insertion order fixes the order runners appear in output.
TEST_RUNNER_MARKERS: dict[str, tuple[list[str], list[str]]] = {
    "karma": (["karma.conf.js", "karma.conf.ts"], ["karma"]),
    "jasmine": ([], ["jasmine", "jasmine-core"]),
}

# coverage_paths emitted when any framework or JS test runner is detected
FRAMEWORK_COVERAGE_PATHS: list[str] = ["coverage/**/lcov.info"]

# Stacks whose verifier binaries resolve from node_modules/.bin — the node
# preflight only applies to these.
NODE_STACKS: frozenset = frozenset({"nodejs", "typescript"})

# Verifier bins probed in node_modules/.bin so F2 never plans a tool the
# project cannot run locally (B1/B2). ng is added when Angular is detected.
NODE_PREFLIGHT_BINS: tuple = ("eslint", "jest", "tsc")

# Documented limitations when local node tooling is not installed — never an
# install. Phrased so F1/F2 can record "lint not executed: dependencies not
# installed" verbatim.
NODE_DEPS_MISSING = (
    "node_modules missing; eslint/jest/tsc not executable — "
    "lint not executed: dependencies not installed; do not auto-install"
)
NODE_BINS_MISSING = (
    "some node_modules/.bin verifiers missing — "
    "record limitation per missing tool (see missing_bins); do not auto-install"
)

# Mutation-testing tool markers. JS tools are package.json dependency names;
# Python tools are substrings searched in the dependency manifests
# (requirements.txt/pyproject.toml/setup.cfg/Pipfile). Presence here means the
# tool is already declared — F2 must not plan to install what is present.
MUTATION_JS_DEPS: tuple = ("@stryker-mutator/core", "stryker-cli")
MUTATION_PY_MARKERS: tuple = ("mutmut", "mutpy")
PYTHON_MANIFESTS: tuple = ("requirements.txt", "pyproject.toml", "setup.cfg", "Pipfile")
