"""Static command-classification policy for White-Box QA v1.

Data only — no logic. ``classify_command.py`` imports these tables to derive
``allowlisted`` / ``modifies_state`` / ``requires_extra_confirmation``
deterministically, so the LLM never hand-classifies a plan command. The single
safety rule that drives everything: a command whose ``writes_to`` escapes
``evidence/<ts>/`` mutates project state and needs individual confirmation.
"""

# Leading tokens permitted under the agent's Bash policy (read-only verifiers,
# state-changers handled below, and the flow scripts). A command is allowlisted
# when its first token matches one of these — except npx, always forbidden.
ALLOWLISTED_TOOLS: frozenset = frozenset(
    {
        "pytest", "jest", "go", "cargo", "rspec", "mvn", "dotnet",
        "ruff", "eslint", "golangci-lint", "rubocop",
        "mypy", "tsc", "bandit", "semgrep", "ng", "npm",
        # lizard: cyclomatic complexity, read-only, writes nothing (PR-3). It is
        # the denominator of every coverage claim the report makes.
        "lizard",
        "python", "python3",
    }
)

# Commands that ALWAYS mutate project state. Each entry is
# (required tokens that must all be present, canonical writes_to list). The
# token form lets ``ng test --no-watch --code-coverage`` match regardless of
# flag order, while a bare ``ng test`` (no coverage) stays read-only. The
# writes_to lists are conservative: Angular/Karma runs observed in the field
# also touch the .angular/ cache and a dist/ build dir besides coverage/.
FORCED_STATE_CHANGERS: tuple = (
    (("npm", "ci"), ["node_modules/"]),
    # Tooling prep without a lockfile: populates node_modules and CREATES
    # package-lock.json (never modifies an existing one — ``npm ci`` is used then).
    (("npm", "install"), ["node_modules/", "package-lock.json"]),
    (("ng", "build"), ["dist/", ".angular/"]),
    (("ng", "test", "--code-coverage"), ["coverage/", ".angular/", "dist/"]),
    # dotnet test (SDK-style) escreve artefatos de build e resultados de teste.
    # Só o test bare importa aqui; restore/build ficam fora de escopo (SDK-only).
    (("dotnet", "test"), ["bin/", "obj/", "TestResults/"]),
    # PR-1: creates the wbqa/<ts> branch. Changes repo state, writes no file.
    (("setup_workspace.py",), [".git/ (branch nova wbqa/<ts>)"]),
    # PR-5: mutation REWRITES THE SOURCE IN PLACE and reverts it. `run_mutation.py`
    # guarantees the revert in a `finally` and proves the tree is clean afterwards —
    # which is why mutmut/stryker are deliberately NOT on ALLOWLISTED_TOOLS. There is
    # no way to run them bare: the wrapper is the only door, and it refuses to open
    # outside a wbqa/ branch.
    (("run_mutation.py",),
     ["<source> (mutação temporária, revertida ao final)", ".mutmut-cache/",
      "reports/", ".stryker-tmp/"]),
)

# writes_to under this segment is the agent's own evidence surface → not a
# mutation of the analyzed project.
EVIDENCE_MARKER = "evidence/"

# Documented messages for absent tools / forbidden npx — never an install.
DEFAULT_LIMITATION = "tool unavailable; record limitation; do not auto-install"
NPX_LIMITATION = "tool unavailable; do not auto-install"
NPX_REASON = "npx forbidden"
