# Agent Use

This repository is intended to be usable by coding agents, not only by human readers.

## What An Agent Should Read First

Recommended order:

1. [`llms.txt`](llms.txt)
2. [`specification.md`](specification.md)
3. [`architecture.md`](architecture.md)
4. [`release.md`](release.md) for packaging/release tasks
5. [`decisions.md`](decisions.md)
6. repo-local skill at `skills/wrap-existing-django-in-electron/SKILL.md`

## What This Repo Should Help An Agent Do

- understand the minimum desktop-Django architecture quickly
- identify the integration seams in an existing Django codebase
- avoid copying `djdesk` product complexity into a smaller project
- preserve a server-rendered Django app while adding an Electron shell
- plan for packaging, Windows behavior, signing, and update constraints early

## Guardrails For Agents

- keep the app generic and minimal unless the target repo already has domain complexity
- prefer server-rendered templates over a SPA rewrite
- preserve both Electron session permission handlers before loading the app; the
  starter has no renderer capability grants. Any reviewed opt-in must stay bound
  to the live exact-origin main frame (see {ref}`frame permissions <frame-permissions>`).
- preserve popup requester admission as well as target-scheme checks; foreign or
  missing/suppressed referrers must never trigger native external dispatch. Set
  `SECURE_REFERRER_POLICY = "strict-origin-when-cross-origin"` in the wrapped
  app's desktop settings; Django's default `same-origin` refuses every
  target-blank outbound link.
- keep the preload bridge narrow
- do not assume `DEBUG=True` behavior in packaged mode
- do not assume online-only update flows; account for air-gapped environments
- do not import `djdesk` code wholesale

## Wrapping An Existing Django Project

This repo provides an automated workflow for wrapping an existing Django project in
an Electron shell using an AI coding agent.

### Quick start

From inside the target Django project:

```bash
# Preflight: checks the target repo and prints the agent command
~/projects/desktop-django-starter/scripts/wrap

# Run the agent
~/projects/desktop-django-starter/scripts/wrap --run
```

This requires an existing `desktop-django-starter` checkout on disk. The starter
repo is inferred from the script's location, or specified with `--starter`:

```bash
~/projects/desktop-django-starter/scripts/wrap --starter ~/projects/desktop-django-starter
```

The packaged CLI can be run without a local starter checkout:

```bash
uvx desktop-django-starter init
uvx desktop-django-starter wrap --run
uvx desktop-django-starter wrap --run --harness pi --model openai-codex/gpt-6.2-sol
```

`--run` starts Claude or Codex interactively in your terminal. They ask for
approval as set in their own configuration, and preflight shows which rule
applies. Without a terminal they cannot ask, so the run stops before launch.
`--skip-approvals` runs Claude or Codex unattended without asking, and Codex
without its sandbox. Mistakes can then reach files outside the project, so use
it only in an isolated environment. Pi has no approval prompts and always runs
without asking.

`dds init` saves a user-level default harness plus an optional freeform default
model. Then `dds wrap --run` resolves the harness in this order: explicit CLI
flags, saved config, then auto-detect when exactly one supported harness is
installed. If no config exists yet and stdin is a TTY, `wrap --run` launches
the same setup flow inline. Non-interactive runs never prompt; if the harness
is ambiguous they fail and point to `dds init` or `--harness`.
A config file that disappears before it can be opened follows the same missing
config flow. Other read failures stop harness resolution and report the path.
Setup validates the new configuration as UTF-8 TOML before saving it. An
unrepresentable model value reports an error and preserves the saved defaults.
If replacing the config fails, the previous defaults remain available. If the
temporary file also cannot be removed, the write error includes its path and
the cleanup error.

On Unix-like systems, both commands use `$XDG_CONFIG_HOME/dds/config.toml`
when `XDG_CONFIG_HOME` is absolute. An unset, empty, or relative value selects
`~/.config/dds/config.toml` regardless of the working directory.

With `--skip-approvals`, the `claude` harness streams concise progress while the
agent works. Successfully decoded JSON records that are not objects
are skipped; empty or
whitespace-only tool errors display `claude tool error: unknown error`. These
formatted records do not interrupt progress; terminal-result validation is separate.

Use `--harness` and `--model` to choose the agent harness and model. `--agent`
remains available as a backward-compatible alias.

Saved models apply only to the harness they were saved with. An explicit
`--model` takes precedence over a saved model. If you switch harnesses without
a model, Pi uses `openai-codex/gpt-6.2-sol` and the other harnesses use their
CLI defaults. Switching harnesses during `dds init` starts the optional model
prompt empty. Keeping the harness pre-fills its saved model.

For Codex and Pi, `dds wrap --run` checks the selected OpenAI model before
launch. The approved IDs are `gpt-6.2-sol` and `gpt-6.2-astra`. The check
applies to recognized bare OpenAI IDs and `openai/` or `openai-codex/`
references. To replace an older saved model, run `dds init` or pass
`--model gpt-6.2-sol` for Codex or `--model openai-codex/gpt-6.2-sol` for Pi.
Other provider references and the native Codex default follow the harness's
own model configuration.
`dds doctor` flags any saved model that fails this check and shows how to
replace it. This is setup advice when core checks pass.
`dds init` applies the same check. It re-prompts for an unapproved OpenAI
model and does not keep an unapproved saved model when you press Enter.
The source-checkout `scripts/wrap --run --agent pi` also launches
`openai-codex/gpt-6.2-sol`.

`dds doctor` and `dds wrap` check the Node.js version on PATH with a short
`node --version` timeout. They only run a `node` found in an absolute PATH
directory; one resolved from the current directory or a relative PATH entry is
reported as a probe failure and never run. Both report Node.js versions below 22.12 or probe
failures. Doctor exits 1 and `dds wrap --run` stops before agent launch.
Preflight-only `dds wrap` warns and prints instructions if the project
passes its other checks.

`dds wrap --emit-prompt` is an offline, read-only path that bypasses setup,
saved config, discovery and tool checks, including when combined with `--run`.
Only `../desktop-django-starter/` path prefixes are replaced; similar text is
preserved. Templates are UTF-8; missing/unreadable templates exit 1 with a
CLI diagnostic. Project discovery excludes hidden directories, environments
(`venv`, `env`), `node_modules`, `__pycache__` and directory symlinks. Nested
projects are accepted; multiple roots are sorted for harness inspection.
No discovered `manage.py` blocks launch even with `--force`. Tool absence is
advisory only in preflight-only mode.

Preflight requires a successful `git status`. A failed inspection blocks wrapping
even with `--force`, also in `scripts/wrap`; that flag permits known uncommitted
changes and an existing `electron/` directory. Command failure diagnostics are truncated to 800 UTF-8 bytes.

With `--skip-approvals`, Claude completion requires exactly one terminal `result` with `is_error: false`
(and `subtype: success` if present), plus exit code zero. Missing, malformed,
duplicate or error results fail even when the process exits zero; nonzero child
exit codes are preserved. Stream records are limited to 1 MiB each, including
the newline, before UTF-8 decoding or JSON parsing. Larger records, such as a
screenshot that Claude reads, are skipped with a note; an oversized final result
counts as missing. Progress output is truncated to 4096 UTF-8 bytes per event;
records are processed without retaining a transcript.

On POSIX, this Claude streaming runner owns a separate process group. When the
stream finishes, on Ctrl-C (`KeyboardInterrupt`), or on an in-process stream/read
error, it sends TERM to that group, waits up to five seconds, then sends KILL to
remaining signalable members even if the leader already exited. It reaps the
leader and closes its output reader. Leader exit alone does not interrupt a
blocked output read: if a descendant retains stdout, use Ctrl-C to trigger cleanup.
Descendants that leave the group or change to a user we cannot signal are outside
this guarantee. SIGTERM/SIGHUP termination of the wrapper does not run this cleanup.
On Windows it terminates/kills and reaps only the direct Claude process; descendant
tree cleanup is not provided.

After wrapping, the target repo has an `electron/` directory and justfile targets:

```bash
just desktop-dev          # Electron + Django dev mode
just desktop-dev-smoke    # headless boot + health check
npm --prefix electron test  # node-side tests
```

### Benchmarking local models with Ollama

For local-model experiments, benchmark the real wrap prompt before running the
agent. The repo includes a small helper script for this:

```bash
# Terminal 1
ollama serve

# Terminal 2
~/projects/desktop-django-starter/scripts/bench-wrap-local-models \
  --target ~/projects/django-resume \
  --pull
```

By default the script compares `qwen3-coder` and `glm-4.7-flash`. It generates the
resolved wrap prompt with `scripts/wrap --emit-prompt`, appends a snapshot of the
target repo, sends the benchmark prompt to Ollama's `/api/generate`, and writes:

- the exact prompt used
- raw Ollama responses per model
- a `summary.tsv` table with prompt tokens, prompt tokens/sec, generated tokens,
  generated tokens/sec, model load time, and total wall time

The helper disables model-native thinking by default so the generated-output
comparison is visible and stable across models. If you want to include each
model's native thinking behavior in the benchmark, add `--with-thinking`.

The default context request is `32768`, which is a conservative starting point for
64 GB shared-memory systems. Increase it only after the smaller context works:

```bash
~/projects/desktop-django-starter/scripts/bench-wrap-local-models \
  --target ~/projects/django-resume \
  --num-ctx 65536
```

When you are ready to try a real wrapping run with Pi through Ollama, configure Pi
for Ollama first and then run the standard CLI from a clean target repo clone:

```bash
ollama launch pi --config --model qwen3-coder

cd ~/projects/django-resume-clean
time uvx desktop-django-starter wrap --run --harness pi --model ollama/qwen3-coder
```

Use a clean clone or disposable worktree for these tests. `wrap --run` edits the
target repository.

For smaller local models that drift on the one-shot wrap prompt, use the
experimental staged workflow in
`skills/wrap-existing-django-in-electron-staged/` instead of editing the
original wrap skill. That path starts with a deterministic scaffold helper and
then narrows the model work into separate Electron, Django, and fix-from-failures
prompts.

The scaffold prepares the wrapped target for those later stages by:

- adapting the brittle Electron identity and wrapped-repo path boilerplate before Stage 2 starts, including `electron/package.json`
- recording deterministic target facts in `electron/wrap-target.json`, including development and packaged manage/settings paths
- laying down the common Django desktop baseline for Stage 3 so local models verify or narrowly adjust it instead of building packaged settings and middleware from scratch
- appending explicit target-side `just` shortcuts such as `just desktop-install`, `just desktop-stage`, `just desktop-packaged-start`, and `just desktop-smoke`
- enabling desktop auto-login defaults in the wrapped Electron runtime, with a single-user fallback when no username override is configured
- adding a minimal native Home, Back, and Forward menu plus small in-page back-to-list links for known wrapped-template shapes such as `django_resume`'s `headwind` pages

Stage 2 and Stage 3 are both verification-first and stop-early. Once the
required checks for a stage pass, the model should end that stage instead of
re-reading scaffolded files. If a target app still has no persistent in-page
navigation after the native menu is in place, Stage 3 may add the smallest
possible Django-side home/list link.

The Django scaffold handles both flat settings modules and common `settings/`
package layouts, including targets that need the desktop middleware inserted
into a shared base settings file. It also covers targets with no committed seed
SQLite database by generating a small runtime bootstrap that can run migrations
on the first real desktop app request. It still assumes a recognizable
`urlpatterns = [` layout rather than arbitrary project structure.

### Local runtime comparison (Ollama vs llama.cpp vs MLX)

The staged workflow is runtime-agnostic: it only needs a local model that can act
as a tool-using agent over an OpenAI-compatible `/v1/chat/completions` endpoint. On
2026-06-02 the same `qwen 3.6 27b` model (≈4-bit) was driven through the staged
`django-resume` wrap on three runtimes via `pi`, each judged independently by
`pi / openai-codex/gpt-5.5` re-running the packaged smoke itself. All three reached
a working packaged Electron app (`/health/` 200, `/` 302, `/resume/` 200) as
verification-only, zero-edit runs and were judged **PASS**.

| Runtime | Weights / quant | Stage 2+3 wall-clock | Raw decode | Tool calling |
|---|---|---|---|---|
| Ollama | `qwen36-27b-tools` (GGUF Q4_K_M) | 171s | 16.0 tok/s | needed a derived Modelfile re-attaching the Qwen3 ChatML template (the imported GGUF shipped a bare `{{ .Prompt }}` template) |
| llama.cpp | `Qwen3.6-27B-Q4_K_M.gguf` (`llama-server --jinja`) | 112s | 22.5 tok/s | native — `--jinja` reads the chat template embedded in the GGUF |
| MLX | `mlx-community/Qwen3.6-27B-4bit` (`mlx_lm.server`) | 110s | 26.9 tok/s | native — must send the exact HF repo id as the request `model` |

Decode speed: **MLX > llama.cpp > Ollama** (≈1.7× and ≈1.4× faster than Ollama). The
end-to-end stage gap is smaller because each stage's wall-clock is dominated by fixed
tool execution (`uv` venv resolve, `npm`, node tests, packaged smoke), not model
decode.

The same matrix was then replicated against a harder second target, **`django-wiki`**
(`testproject`: auth + article permissions + media + MPTT + plugins; a settings
*package*; no committed seed DB; `/` serves the wiki root article). All six cells (4
engines × 2 models × thinking off/high) reached a working packaged wrap with zero model
edits, judged PASS, after generalizing the deterministic scaffold for this target
(settings-module-as-package, `re_path` health route, `Path(BASE_DIR)` coercion, opt-in
`seed_demo_content`, and a runtime-bootstrap superuser + wiki root-article seed). The
django-resume-vs-django-wiki comparison is in `.bench-qwen36/RUNTIME-COMPARISON.md`. The pi provider extensions and the shared runner that produced these numbers
live under `.bench-qwen36/`, and the full table is in
`.bench-qwen36/RUNTIME-COMPARISON.md`; the runs are recorded as entries 30–32 in the
staged `run-log.md`.

### Lab workflow (experiment harness)

For iterating on the wrapping skill itself, the `desktop-django-lab` tooling
creates paired worktrees for reset-and-rerun experiments:

```bash
# Create a paired workspace for any target Django app
djl new wiki-demo ~/projects/django-wiki

# Run the agent from the target worktree
cd ~/workspaces/wiki-demo/django-wiki
time claude --dangerously-skip-permissions \
  -p "$(cat ../desktop-django-starter/skills/wrap-existing-django-in-electron/prompt.md)" \
  --add-dir ../desktop-django-starter

# Reset for another run
djl reset wiki-demo
```

The lab tooling lives in dotfiles (`~/.config/desktop-django-lab/`), not in this repo.

### Key files

- `scripts/wrap` — front-door command for wrapping a target Django project
- `skills/wrap-existing-django-in-electron/SKILL.md` — the wrapping workflow, strategy,
  output shape, and verification steps
- `skills/wrap-existing-django-in-electron/prompt.md` — the prompt template used by
  `scripts/wrap` and the lab workflow
- `skills/wrap-existing-django-in-electron/run-log.md` — results from each test run,
  with git refs linking to the skill/prompt version used
- `skills/wrap-existing-django-in-electron-staged/SKILL.md` — experimental staged
  alternative for smaller local models
- `skills/wrap-existing-django-in-electron-staged/scripts/scaffold-target.sh` —
  deterministic stage-1 scaffold helper
- `skills/wrap-existing-django-in-electron-staged/prompt-stage-2-electron.md`,
  `prompt-stage-3-django.md`, `prompt-stage-4-fix-from-failures.md` — narrower
  stage prompts for reset-and-rerun experiments
- `skills/wrap-existing-django-in-electron-staged/run-log.md` — staged experiment log
- `.bench-qwen36/RUNTIME-COMPARISON.md` — qwen 3.6 27b staged-wrap comparison across
  Ollama, llama.cpp, MLX, and ds4 (DeepSeek V4 Flash), plus the `pi` provider
  extensions (`pi-ollama-provider.ts`, `pi-localserver-provider.ts`,
  `pi-ds4local-provider.ts`) and shared runner (`run-staged-wrap.sh`) used to
  produce it
- `.bench-qwen36/HOWTO-demo.md` — step-by-step demo runbook: start each local
  model server, clean-clone django-resume, drive Stage 2/3 through Pi (per-runtime
  provider/model table), run the Pi judge, plus per-model absolute timings

### Iteration loop

1. Create a fresh workspace with the lab tooling (`djl new`)
2. Run the agent with the prompt (timed)
3. Check results against the verification steps in the skill
4. Record the run in `run-log.md` (see instructions in that file)
5. If it failed: improve the skill or prompt, commit, reset workspace, re-run

The workspace is disposable — reset and re-create freely. The skill, prompt, and run
log live in this repo and persist across workspace resets.

### Verification tiers

- **Tier 1 (dev mode):** existing tests pass, `just desktop-dev-smoke` passes,
  root URL returns 200/302, `npm --prefix electron test` passes
- **Tier 2 (packaged mode):** `just desktop-stage` and `just desktop-smoke` pass
- **Tier 3 (CI/cross-platform):** GitHub Actions packaging on Linux, macOS, Windows

## Repo Outputs For Agents

- `llms.txt` provides a concise entry point
- the specification defines the product and technical boundaries
- the architecture notes define the expected runtime contract
- the release guide defines signing inputs, installer artifacts, and the manual update model
- the skill provides a reusable workflow for adapting another Django repo
- the run log tracks iteration results and links them to skill/prompt versions

## Wrapper config format and saves

The user config is UTF-8 TOML, with a `[wrap]` table containing `harness`
(`"claude"`, `"pi"`, or `"codex"`) and an optional string `model`. An empty
model means no default model. TOML basic, literal and multiline strings and
comments are supported; literal strings preserve backslashes exactly:

```toml
[wrap]
harness = "pi"
model = 'provider\test'
```

Invalid TOML (including duplicate keys or tables) and incorrect field types
produce a configuration error. Unrelated valid tables and keys are ignored.
Saves use unique temporary files in the config directory, close them before
atomic replacement, and remove them on failure. Concurrent saves publish one
complete configuration each; the last atomic replacement wins. On Windows,
where a file cannot be replaced while another save or reader has it open and
cannot be opened while it is being replaced, the replacement and the read are
each retried briefly before a configuration error is reported.
