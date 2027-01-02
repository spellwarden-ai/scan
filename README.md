# Spellwarden Scan

A GitHub Action that checks the agent content in a repository on every pull request: agent skills (`SKILL.md` packages), Claude Code plugin marketplaces and manifests, MCP server configurations (`.mcp.json`, `.vscode/mcp.json`, `.cursor/mcp.json`), A2A agent cards (`.well-known/agent-card.json`) and Claude Code settings and hook files. It runs the same open-source rules as the hosted Spellwarden product, on your runner. It reports findings as code scanning alerts, in one pull request comment it keeps up to date, and in the job summary. It fails the check at the severity you choose.

The scanner is [`spellwarden`](https://github.com/spellwarden-ai/spellwarden) (Apache-2.0). The Action installs the exact release named in `requirements.txt`, checking every file against its pinned hash.

## Quick start

```yaml
on: [pull_request]
permissions:
  contents: read
  security-events: write   # code scanning alerts
  pull-requests: write     # the comment
jobs:
  spellwarden:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@<sha>   # the defaults (depth 1, persisted credentials) let the scanner fetch the base commit
      - uses: spellwarden-ai/scan@<sha>  # v2.4.0
```

Pin the Action by the commit of a release tag, as above, never by a branch. "Verifying a release" below shows how to check that the commit is the signed release.

## Permissions

Your workflow grants permissions; the Action never asks for more. It needs:

| Permission | For | When it is missing |
|---|---|---|
| `contents: read` | reading the checkout | the job cannot run |
| `security-events: write` | uploading the SARIF file to code scanning | a warning (`sarif_upload_failed`); the check result does not change |
| `pull-requests: write` | the pull request comment | a notice (`comment_permission`); the check result does not change |
| `id-token: write` | connected mode through a CI connection (the `org` input) | the scan falls back to the baseline rules with the notice `connected_fallback`, or fails when the repository requires connected mode (see "Connected mode") |
| `id-token: write` and `attestations: write` | `attest: true` | the job fails (`attest_failed`, see "Signed attestations") |

In the default mode no secret is needed. The check result is always the scan's own result: a failed upload or comment never fails it. The one exception is a signature you asked for with `attest: true` and did not get.

## Inputs

| Input | Default | Meaning |
|---|---|---|
| `path` | `.` | The directory to scan. Paths in the lock, the baseline and the report are relative to it. |
| `fail-on` | `recommended` | What fails the check. `recommended` fails on findings of high severity or worse, and on medium findings in skills and instruction files. Or name the lowest severity that fails: `critical`, `high`, `medium`, `low` or `never`. Up to 1.49.0 the default was `high`. |
| `preset` | empty | `strict`, `balanced` or `low-noise` hands the scanner that preset, which changes the severity of named rules or leaves them out of the reports (see "Presets"). Empty passes none, and the scanner's own settings decide. |
| `locked` | `auto` | `auto` checks the lock file when `.spellwarden/lock.json` exists, `true` requires it, `false` skips it. |
| `follow-links` | `false` | `true` follows a linked directory in an instruction folder, such as `.claude/rules/shared`, and judges the rule files behind it (see "Linked directories in instruction folders"). With `false` such a link is the notice `symlink_skipped`, and those files are not judged. |
| `probe` | `false` | `true` probes each remote MCP server in the configuration from the runner (see "Probing"). |
| `probe-private` | `false` | `true` lets the probe reach the configured servers' own private addresses (never a link-local address, and never one a server's answer or redirect points to), honoured only on a push, schedule or manual run of a protected branch or tag. |
| `analyze` | `false` | `true` also sends each skill's `SKILL.md` and scripts to the model endpoint you name, for an advisory review that never changes the check's result (see "Model-assisted analyzer"). The key comes from the environment variable `SPELLWARDEN_MODEL_KEY`, never from an input. |
| `model-endpoint` | empty | With `analyze: true`, the `https://` address of your OpenAI-compatible endpoint. |
| `model` | empty | With `analyze: true`, the model name your endpoint expects. |
| `comment` | `true` | Keep one comment with the report on the pull request. |
| `sarif-upload` | `true` | Upload the SARIF file to code scanning. |
| `telemetry` | `true` | `false` switches off the usage ping (see "Usage ping"). |
| `invite` | `true` | `false` leaves the dashboard line and the badge offer out of the job summary and the pull request comment; the rule links stay. Needs `v1.26.0` or later; see [links in the Markdown report](https://github.com/spellwarden-ai/spellwarden/blob/main/docs/reports.md#links-in-the-markdown-report). |
| `token` | `${{ github.token }}` | The token for the comment and the upload. |
| `org` | empty | Your Spellwarden organisation slug. Turns on connected mode through a CI connection: the job needs `permissions: id-token: write` (see "Connected mode"). |
| `api-key` | empty | A CI key (access CI) from Settings, API keys, for pipelines that cannot use a CI connection. Pass it from a secret. Use `org` or `api-key`, never both. |
| `upload` | `true` | In connected mode, `false` keeps the results on the runner instead of uploading them. The default `true` changes nothing: `connected.upload` in `.spellwarden/config.yml` still decides, and the upload is on when the file says nothing. |
| `default-branch` | empty | The default branch, for scheduled runs whose event payload does not name it. |
| `attest` | `false` | `true` signs the result of the scan as an attestation on GitHub, on pushes, scheduled runs and manual runs of the default branch (see "Signed attestations"). On a public repository the signature is public and cannot be taken back. |
| `save-attestations` | empty | In connected mode on the Enterprise plan, a relative directory for the attestations Spellwarden signed for the admitted items of the scan (see "Signed attestations"). |
| `requirements-file` | empty | A test hook for the scanner's own release tests. Leave it empty. |

An input the Action does not accept (for example `fail-on: severe`, `preset: medium`, `follow-links: yes`, `invite: maybe`, an `org` that is not a slug, an `api-key` that is not a CI key, or `analyze: true` with a `model-endpoint` that is not `https://`) stops the job with an error that names the input, and exit code `2`. The error never shows the value of `api-key` or of `SPELLWARDEN_MODEL_KEY`.

The inputs `org`, `api-key`, `upload` and `default-branch` need `v1.2.0` or later and change nothing while `org` and `api-key` are empty. The inputs `analyze`, `model-endpoint` and `model` need `v1.17.0` or later and change nothing while `analyze` is `false`: the scan command is then the same as without them. The input `preset` needs `v1.18.0` or later and changes nothing while it is empty: the scan command is then the same as without it. The input `follow-links` needs `v1.20.0` or later and changes nothing while it is `false`: the scan command is then the same as without it. The input `invite` needs `v1.26.0` or later and changes nothing while it is `true`: the scan command is then the same as without it. The inputs `attest` and `save-attestations` need `v1.45.0` or later. While `attest` is `false` and `save-attestations` is empty the scan command is the same as without them; the runner still downloads `actions/attest` with the Action from `v1.45.0` on (see "What it runs" under "Signed attestations").

## Outputs

| Output | Meaning |
|---|---|
| `exit-code` | `0` passed, `1` failed on findings, `2` incomplete or invalid (an unreadable file, a broken configuration, a bad input, no Python), `3` the lock file is absent or out of date. |
| `findings` | The number of findings not accepted in the baseline. |
| `sarif-file` | The path of the SARIF file, empty when none was written. |
| `connected` | `true` when the scan ran in connected mode, `fallback` when connected mode was not available and the scan used the baseline rules only, `false` otherwise. |
| `dashboard-url` | The address of the repository in your Spellwarden organisation when the results were uploaded, empty otherwise. |
| `attestation-bundle` | The path of the signed attestation's bundle, empty when nothing was signed. |
| `attestation-url` | The address of the signed attestation on GitHub, empty when nothing was signed. |

The outputs are set even when the job fails before the scan (`2`, `0`, empty, `false`, and empty for the rest).

## What it finds

80+ rules for skills, MCP servers, configuration and instruction files and A2A agent cards, such as a remote MCP server over plain HTTP, a credential written into a server configuration, a server launched from an unpinned package, a hook that pipes a downloaded script to a shell, or settings that switch off approval prompts. The [rule documentation](https://github.com/spellwarden-ai/spellwarden/blob/main/docs/rules.md#the-rules) lists every rule with its severity and its OWASP and NIST mappings.

## Lock file and baseline

The lock file `.spellwarden/lock.json` records a hash of every skill, configuration document and plugin source the scanner found. With the lock committed, any change to them shows up as a failed check (exit code `3`) until someone reviews it and updates the lock. Create or update it with:

```sh
pipx run spellwarden==2.4.0 lock
```

The baseline `.spellwarden/baseline.yml` records findings your team accepted, each with a reason, the date it was added and an expiry date (at most 365 days, and 30 days for the rules that indicate malicious intent). Accepted findings stay visible in every report, marked as accepted. To accept every current finding once, when you adopt the Action:

```sh
pipx run spellwarden==2.4.0 baseline add --all --reason "Accepted when we adopted Spellwarden" --days 90
```

Since 1.32.0 the scanner also accepts, by default, the findings of a short list of exact lines from published skills that Spellwarden reviewed as harmless. They stay in every report, marked as reviewed lines, and never fail the check; see [Reviewed lines](https://github.com/spellwarden-ai/spellwarden/blob/main/docs/lock-and-baseline.md#reviewed-lines). To count them like any other finding, set `SPELLWARDEN_REVIEWED=false` in the job, or `reviewed: false` in `.spellwarden/config.yml` (on a pull request, the file of the base commit). In connected mode, a reviewed finding reopened in the dashboard fails the check for that repository.

## Pull requests: settings and baseline from the base commit

On a pull request the scanner reads `.spellwarden/config.yml` and `.spellwarden/baseline.yml` from the commit the pull request targets, never from the pull request itself. Otherwise a pull request could add a risky server together with a setting that excludes it, or accept its own finding, and pass its own check. A change to either file therefore applies once it is merged, and the report says so with the notice `settings_from_base`. To accept a finding a pull request introduces, merge the baseline entry first, in a pull request of its own. The lock file is still read from the pull request, so a change to agent content shows up in review.

The default `actions/checkout` (depth 1, `persist-credentials: true`) works: the scanner fetches that one commit itself. If your workflow sets `persist-credentials: false` on a private repository, also set `fetch-depth: 0`; otherwise the scan uses the default settings and no baseline, with the notice `base_unavailable`. This protection assumes the workflow file itself is protected (a required workflow or ruleset, or CODEOWNERS review of `.github/workflows/`), because a pull request runs its own workflow file and could change the Action's inputs.

## Network access

On the network, the Action contacts the Python package index (PyPI) to install the scanner and dash.spellwarden.ai for the usage ping while telemetry is on, and, in connected mode, your code host's token endpoint and the Spellwarden API at dash.spellwarden.ai (or the proxy you configure). With `probe: true` it also contacts the remote MCP servers of the configuration, the remote A2A agents named in `a2a.agents` and the key sets that signed agent cards name. With `analyze: true` it also contacts the endpoint named in `model-endpoint`, and nothing else for the analyzer. With `attest: true` a run that signs also contacts GitHub's attestation service and, on a public repository, the public [Sigstore](https://www.sigstore.dev) signing service and its log.

## Usage ping

When the scan runs in CI and telemetry is on, the scanner sends one request per run to `https://dash.spellwarden.ai/api/public/ping`. It holds exactly six fields: the schema number, the scanner version, the rules version, the CI kind (`github`, `gitlab` or `other`), a hashed installation identity and one yes-or-no fact, whether the run checked an A2A agent card, from the repository or from an agent you listed. No file, path, finding, card or repository name is sent. Runs on a developer's machine send nothing.

The ping is **pseudonymous, not anonymous**. The identity is the SHA-256 of `spellwarden-ping-v1:github:<host>:<numeric owner id>`. Anyone who knows an owner's id can compute the same hash. One identity stands for one account or organisation on one GitHub host: the same company on GitHub and on GitLab counts twice, and GitHub Enterprise Server is its own identity. Renaming the account does not change it, because the owner id is stable.

The server keeps one row per identity and ISO week: the number of runs, when it was first and last seen, the last scanner and rules versions, and the CI kind. Rows are deleted 400 days after their week ends. The row holds no address: the rate limiter keeps the sending address for one hour, and like every request to the service the ping appears in the technical logs, kept for 90 days, with the address it arrived from (usually one of the content delivery network's). We use the count to see how many teams run the scanner in CI.

To switch it off, set the input `telemetry: false`, or `DO_NOT_TRACK=1` or `SPELLWARDEN_TELEMETRY=off` in the job, or `telemetry: false` in `.spellwarden/config.yml` (on a pull request, the file of the base commit).

## Probing MCP servers

With `probe: true`, the scanner sends the unauthenticated MCP handshake to each remote server in the configuration, from the runner, and reports its transport, authentication mode, protocol version and readiness for the 2026-07-28 protocol. It sends no header, token, environment value or argument from your configuration, only the protocol's own requests to the configured URL. It follows the hosted product's rules: HTTPS only, at most 9 requests per server, 50 servers and 300 requests per run, 120 seconds in all.

Private addresses (`10.0.0.0/8` and the like) are refused unless `probe-private: true` is set. Even then it applies only on a push, schedule or manual run (`workflow_dispatch`) of a protected branch or tag: on a pull request, or after a comment or another workflow's run, whoever wrote the change controls the endpoints in it. It then allows only the private addresses of the configured servers themselves, never a link-local address such as the cloud metadata service, and never an address that a server's answer or redirect points to. On a pull request from a fork, probing is switched off altogether.

## Presets

With `preset` (`v1.18.0` or later) the Action passes `--preset` to the scanner, which then changes the severity of named rules, or leaves a rule's findings out of the reports:

```yaml
      - uses: spellwarden-ai/scan@<sha>  # v2.4.0
        with:
          preset: strict
```

- **`strict`** raises the medium rules that describe a direct risk (credentials, code execution, exfiltration paths, authentication) to high, so they fail the check at every level but `critical` and `never`, and the low metadata rules to medium.
- **`balanced`** is each rule's own severity, the same as no preset.
- **`low-noise`** turns off the rules about metadata, format or protocol age that fire on most benign content, and lowers to low the medium rules whose pattern is common in benign skills and configurations. It never lowers a critical or high finding.
- **Empty**, the default, passes no flag: the scanner's own settings decide, that is `SPELLWARDEN_PRESET` in the job, else `preset` in `.spellwarden/config.yml` (on a pull request, the file of the base commit).

The preset changes what the job reports and its result: the exit code, the `findings` output, the comment, the job summary and the SARIF file. In connected mode the upload keeps each rule's own severity and names the preset the check ran under. Your organisation sees every finding as the rule rates it. Every report says which preset applied, and a finding it moved says from which severity. Which rule each preset changes, and why: [the presets guide](https://spellwarden.ai/docs/presets?utm_source=scanner&utm_medium=cli&utm_campaign=presets).

## Linked directories in instruction folders

The scanner also judges the files that give instructions to a coding agent, such as the rule files in `.claude/rules/`, `.cursor/rules/` or `.github/instructions/`. Some repositories keep shared rules in one directory and link it into such a folder, for example `.claude/rules/shared -> ../../shared-rules`. By default the scanner does not follow that link: it is the notice `symlink_skipped` in the report, the rule files reached only through it are not judged, and the check can pass with them unread.

With `follow-links: true` (`v1.20.0` or later) the Action passes `--follow-links` to the scanner, which then follows the link and judges those files:

```yaml
      - uses: spellwarden-ai/scan@<sha>  # v2.4.0
        with:
          follow-links: true
```

- A finding in such a file is reported at the link's path (`.claude/rules/shared/deploy.md`), the path an agent reads the file by.
- The scanner follows a link whose target is a directory inside the scanned directory, one level deep, and at most 50 links in one scan. A link it cannot follow (an absolute target, a target that is itself a link, a missing one) is then the error `unsafe_path`, and more than 50 links are the error `instructions_limit`. Either makes the scan incomplete (exit code `2`): replace the link with the files it should hold, or leave it out with `exclude` in `.spellwarden/config.yml`.
- A link whose target is outside the scanned directory is never followed, with the input or without it: it is a notice, and what it leads to is not judged. A linked directory anywhere else than in an instruction folder is not followed either, and the files in it are judged where they really are.
- `false`, the default, passes no flag: the scan command is the same as without the input.

The lock file does not record the argument. A job with `locked` on (`true`, or `auto` with a lock file in the repository) and `follow-links: true` needs a lock written with `spellwarden lock --follow-links`. With a lock written without it, the files behind the link show as added and the lock is out of date (exit code `3`). Which links count and what is never followed: [Instruction files](https://github.com/spellwarden-ai/spellwarden/blob/main/docs/what-a-scan-reads.md#instruction-files) in the scanner's documentation.

## Model-assisted analyzer

Off by default. With `analyze: true` (`v1.17.0` or later), the scanner also sends each skill's `SKILL.md` and scripts to an OpenAI-compatible endpoint you name, with your key, for an advisory review in eight categories, such as instruction override, data exfiltration and credential access.

```yaml
      - uses: spellwarden-ai/scan@<sha>  # v2.4.0
        env:
          SPELLWARDEN_MODEL_KEY: ${{ secrets.MODEL_KEY }}   # any secret name; the variable name is fixed
        with:
          analyze: true
          model-endpoint: https://llm.example.com/v1
          model: <the model name your endpoint expects>
```

- **What is sent where.** From the runner to the endpoint you name, and nowhere else: each skill's `SKILL.md` and scripts, with credentials masked, at most 120,000 bytes per skill, and your key as `Authorization: Bearer`. Nothing goes to Spellwarden.
- **The key.** It comes only from the environment variable `SPELLWARDEN_MODEL_KEY`, set from a secret on the step that uses the Action. There is deliberately no input for it, so it cannot be written into a workflow file or shown among the inputs the runner prints. The Action masks it in the log before anything else runs, and only the validation step and the scan step see it: every other step of the Action, the comment and the code scanning upload among them, runs with it empty. The scanner passes it to your endpoint only, and it is never written to the log, the summary, the comment, a report, the SARIF file or an output.
- **Advisory, always.** The verdicts appear in the job summary, the comment, the JSON report and as code scanning results of level `note`. They never change the exit code, the `findings` output or the check's result. A skill the analyzer could not read or judge is reported as not analysed, never as clean.
- **What the Action checks.** With `analyze: true`, `model-endpoint` and `model` must be set, without spaces or line breaks, and `model-endpoint` must start with `https://`. The scanner itself also accepts plain `http` for a loopback address, but a runner has no model of its own to call, so the Action does not. `SPELLWARDEN_MODEL_KEY` must be set. Each of these stops the job with an error and exit code `2`, except a missing key on a pull request from a fork or from Dependabot, which gets no secrets: there the scan runs without the analyzer, with the notice `analyzer_no_key`, and the check result is the scan's. Under the `pull_request_target` recipe in "Connected mode" the key is available, and the analyzer then sends the skills of the pull request's author to your endpoint.

How it works, the eight categories and the measured rates: [the model-assisted analyzer guide](https://spellwarden.ai/docs/model-assisted-analyzer?utm_source=scanner&utm_medium=cli&utm_campaign=analyzer).

## A2A agent cards

The Action checks A2A agent cards like any other agent content: every `.well-known/agent-card.json` in the repository, and the cards listed in `a2a.cards` of `.spellwarden/config.yml`. A signed card is verified against the key file named in `a2a.keys`; on a pull request `a2a.keys` and `a2a.agents` come from the base commit. `a2a.policy` names a delegation policy, which says which agents your agents may call (scanner 1.47.0 or later); on a pull request it comes from the base commit too, and the agents the request adds are judged against it. With `probe: true` the scanner also fetches the cards of the remote agents `a2a.agents` lists, and findings on a remote agent's card do not fail a pull request. The full description is in the scanner's documentation, [Checking A2A agent cards](https://github.com/spellwarden-ai/spellwarden/blob/main/docs/agent-cards.md#checking-a2a-agent-cards).

## Signed attestations

With `attest: true` (`v1.45.0` or later) the Action signs what the scan found, with your workflow's own identity, through GitHub's [artifact attestations](https://docs.github.com/en/actions/concepts/security/artifact-attestations). Someone who receives a skill can then check that your repository scanned exactly these files, and what the scan found. No key is stored anywhere.

```yaml
on:
  push:
    branches: [main]
permissions:
  contents: read
  id-token: write
  attestations: write
jobs:
  spellwarden:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@<sha>
      - uses: spellwarden-ai/scan@<sha>  # v2.4.0
        with:
          attest: true
```

- **What is signed.** One statement for the run: the digest of every skill, plugin and MCP server the scan identified, with the rule ids and counts of its findings. A run with findings is signed too, and so is one that did not read everything (exit code `2`), under a type of its own that a check for a complete scan does not match. A signature is not a pass: read the counts.
- **When it signs.** Only on `push`, `schedule` and `workflow_dispatch`, on the default branch, with a complete checkout at the commit of the run and no changed, removed or untracked file below `path`. The Action hashes every file there and compares it with the commit, so a sparse checkout is not signed. Files that git ignores do not count, except the ones the scanner reads all the same: `.spellwarden/config.yml`, `baseline.yml` and `lock.json`, the key file `a2a.keys` names, the policy file `a2a.policy` names, and compiled Python files (`.pyc`) in the folders of the commit's files. Execute bits, Windows line endings and a Git LFS file in place of its pointer do not count either. Not signed, although nobody changed anything: a file that `.gitattributes` rewrites at checkout (`working-tree-encoding`, `ident`, a filter such as git-crypt), a second repository checked out below `path`, a `path` inside a submodule, and a `path` whose letter case is not the folder's. Any other run is scanned as usual and prints the notice `attest_skipped_event` with the cause. Other events can run on the default branch over the files of a pull request's author. Sign in a job of its own, with no step before the Action that runs code you do not trust: such a step can change what the later ones do, whatever the files say. For a scheduled run set `default-branch`, because its event may not name the branch.
- **What becomes public, for good.** On a public repository a public log keeps the repository, the workflow file, the branch, the commit and the run, and the digest of every attested item, which anyone can search for. GitHub also serves the whole statement to anyone: the paths of the skills, the names of the servers, the rule ids and counts of their findings, accepted ones included, and in connected mode the counts under your organisation's policy and the hash of its policy pack. None of it can be taken back when a finding is fixed. The Action says so in the notice `attest_public_record` before it signs. A private repository signs with GitHub's own instance, which has no public log, and its attestations are readable only with access to the repository.
- **Where it works.** On github.com, GitHub Enterprise Cloud included. GitHub does not offer artifact attestations on GitHub Enterprise Server, so there a run that should sign fails with `attest_failed`: leave `attest` off.
- **When it fails.** A signature that was asked for and is missing fails the job with `attest_failed`: a permission of the workflow is missing, the repository is private and its owner is not on GitHub Enterprise Cloud, the scan found more than 1,000 items with a digest (scan narrower paths, each with its own attestation), or no item has a digest. The output `exit-code` stays the scan's own.
- **What it runs.** GitHub's `actions/attest`, pinned by commit. The runner downloads it with the Action whether or not `attest` is on, so an organisation that allows only selected actions must allow it, as it must `github/codeql-action`.

To check a skill against the attestation, with the [GitHub CLI](https://cli.github.com) and the free scanner:

```sh
spellwarden hash skills/deploy --write deploy.swpkg
gh attestation verify deploy.swpkg --repo acme/agents \
  --predicate-type https://spellwarden.ai/attestations/scan/v1 \
  --signer-workflow acme/agents/.github/workflows/spellwarden.yml \
  --source-ref refs/heads/main --format json > deploy.verified.json
spellwarden verify skills/deploy --trusted-statement deploy.verified.json
```

`gh` checks the signature, the workflow and the branch, and nothing in the statement. `spellwarden verify` checks that the statement is about these files, that the scan read everything and left no open finding at `high` or above, and that it is at most 30 days old (`--fail-on` and `--max-age` change that). Keep `--source-ref` and `--signer-workflow`: without them, an attestation another workflow or branch of the repository signed passes too.

**Spellwarden's own attestations.** In connected mode, an Enterprise organisation's admissions are signed by Spellwarden. `save-attestations: <directory>` writes the current ones for the items of the scan there, for a later step that ships them with the content. The directory must lie outside every skill and plugin folder. When the repository itself is one skill or plugin, check it out into a folder (`path:` of `actions/checkout`), give the Action that folder as `path`, and name a directory beside it. The files name your organisation, its registry's policy and the counts of each admitted item, so a job of a public repository should not publish them unless you mean to. An item without one is the notice `attestation_not_available`, and a failed request is the notice `attestations_not_saved`; neither changes the check's result. The request is a read that any CI credential of your organisation can make for any skill, server, command, plugin or marketplace its registry admits: a CI token is bound to one repository, but the attestations it can read are not.

## Pull requests from forks and Dependabot

GitHub gives these runs a read-only token. The scan, the summary and the check result work as usual. The comment and the code scanning upload are skipped with a notice. These runs get no secrets either, so with `analyze: true` the scan runs without the model-assisted analyzer, with the notice `analyzer_no_key` (see "Model-assisted analyzer").

**Outside the recipe in "Connected mode", never run this Action under `pull_request_target` with the pull request's code checked out.** That event runs with a write token and your secrets, and the scanner would read files written by the author of the pull request. The recipe is safe because its job checks out the code without credentials, runs nothing but this Action, and grants only the permissions it lists.

## Connected mode

Connected mode links the scan to your Spellwarden organisation. The organisation's CI policy decides which rules and which policy pack the run applies, the registry gate (Enterprise plan) fails a run that adds or changes a skill, MCP server, plugin or marketplace that the private registry does not admit, and the results go to the Repositories page of the dashboard. It needs a Team plan (a trial counts). Without `org` or `api-key`, and without `connected.required` in the settings file, the Action is the free scanner of the sections above, unchanged. The scanner does all of the work: the Action passes your inputs on and adds nothing. The scanner's README describes the [rules, the gate and every error code](https://github.com/spellwarden-ai/spellwarden/blob/main/docs/connected-mode.md#connected-mode).

### Turning it on with a CI connection

A CI connection is the recommended way. An administrator adds your GitHub account or organisation under Settings, CI connections in the dashboard; that page also shows the audience the token must carry (`https://dash.spellwarden.ai/ci/<slug>`), which the scanner requests itself. The workflow then proves who it is with the OIDC token GitHub issues, and no secret is stored in the repository. Pass the organisation's slug (the part of the dashboard address after `dash.spellwarden.ai/`) as `org`, and grant the job `id-token: write`:

```yaml
on: [push, pull_request]
permissions:
  contents: read
  id-token: write          # the OIDC token of the CI connection
  pull-requests: write     # the comment
jobs:
  spellwarden:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@<sha>
        with:
          fetch-depth: 0   # recommended, see below
      - uses: spellwarden-ai/scan@<sha>  # v2.4.0
        with:
          org: acme
```

`upload: false` keeps the results on the runner, whatever the settings file says. Leaving `upload` at its default leaves the choice to `connected.upload` in `.spellwarden/config.yml`. `default-branch` names the default branch for scheduled runs, whose event payload does not.

### Turning it on with a CI key

For a pipeline that cannot use a CI connection, create a key with access CI under Settings, API keys, store it as a secret and pass it as `api-key` instead of `org`:

```yaml
      - uses: spellwarden-ai/scan@<sha>  # v2.4.0
        with:
          api-key: ${{ secrets.SPELLWARDEN_API_KEY }}
```

A key is weaker than a connection, and you should know what it does not protect:

- The key is a secret that every workflow of the repository can read; a CI connection has none.
- Results uploaded with a key are shown as reported with a CI key. They are not counted as the repository's own state and do not count in the trust score.
- The first upload binds the repository to the key. After the old key is revoked, the next upload rebinds it.
- A key for read or write access is refused.

The Action checks `org` and `api-key` before it installs anything and refuses a value of the wrong shape, or both set, without printing the key. The key is masked in the log and reaches only the validation step and the scan step; the comment and result steps never see it.

### Pull requests from forks and outside contributions

GitHub gives a `pull_request` run from a fork no secrets and no OIDC token. That run cannot connect, so it falls back to the baseline rules (or fails, if the repository requires connected mode, see below). To scan outside contributions with your organisation's policy, use two jobs, so that each request is scanned once, by the job that has a credential. The `pull_request` job scans requests from the same repository. The `pull_request_target` job runs with the base repository's secrets and token: it checks out the head commit with `persist-credentials: false`, runs nothing but the Spellwarden Action, and grants only these permissions. The scanner treats `pull_request_target` as a request of the base repository, never as a fork run: it connects, gates and uploads, and the Action posts the comment.

```yaml
on:
  pull_request:
  pull_request_target:
jobs:
  same-repository:
    if: github.event_name == 'pull_request' && github.event.pull_request.head.repo.full_name == github.repository
    runs-on: ubuntu-latest
    permissions:
      contents: read
      id-token: write
      pull-requests: write
    steps:
      - uses: actions/checkout@<sha>
        with:
          fetch-depth: 0
      - uses: spellwarden-ai/scan@<sha>  # v2.4.0
        with:
          org: acme
  outside-contribution:
    if: github.event_name == 'pull_request_target' && github.event.pull_request.head.repo.full_name != github.repository
    runs-on: ubuntu-latest
    permissions:
      contents: read
      id-token: write
      pull-requests: write
    steps:
      - uses: actions/checkout@<sha>
        with:
          ref: ${{ github.event.pull_request.head.sha }}
          fetch-depth: 0
          persist-credentials: false
      - uses: spellwarden-ai/scan@<sha>  # v2.4.0
        with:
          org: acme
```

Dependabot pull requests run in the `same-repository` job and use the exemption described below. Do not add other steps to the `outside-contribution` job: they would run with the base repository's secrets next to code written by the author of the pull request.

### Recommended checkout and the base revision

Use `fetch-depth: 0` on the checkout. On a pull request the scanner reads the `connected` part of `.spellwarden/config.yml` (`pack` and `required`) and the baseline entries that accept registry findings from the base revision, never from the pull request, so a pull request cannot weaken connected mode by editing them. It also uses the base revision to judge only what the request adds or changes. When the base commit is not in the clone, the scanner uses the default settings and judges every item, with the notices `base_unavailable` and `gate_scope_all`. With `persist-credentials: false`, as in the second job of the recipe above, the scanner cannot fetch the base commit of a private repository itself, so keep `fetch-depth: 0` there: without it a stricter `preset` or `connected.required` set on your default branch does not count for that run.

### connected.required and the Dependabot exemption

When connected mode was asked for with `org` and the run cannot connect (no OIDC token because the job lacks `id-token: write`, a fork pull request, or the service cannot be reached before the first answer), the scan continues with the baseline rules, says so in the first line of its output and sets the `connected` output to `fallback`; a fork pull request that carries a key and a Dependabot pull request with nothing in scope set it the same way (notices `fork_free_mode`, `dependabot_free_mode`). With `api-key` alone, an empty secret (a missing secret, a typo in its name, a fork pull request) means connected mode was never asked for: the run is the plain free scan, the output is `false` and nothing says so. Use `org`, or `connected.required: true`, to make a missing credential visible. A repository that must not scan without its organisation's policy sets `connected.required: true` in `.spellwarden/config.yml`; such a run then exits `2` with the error `connected_required`, and the comment says what to fix. After the first authenticated answer every connected failure exits `2` whatever `required` says, except a failed upload, which is only a notice.

One exemption: a Dependabot pull request whose diff puts nothing the gate would judge in scope runs in free mode with the notice `dependabot_free_mode`, so routine dependency updates do not need the `pull_request_target` job.

The `connected:` key of the settings file is refused by scanner versions before 1.2.0, so requiring connected mode presupposes 1.2.0 everywhere the repository is scanned: this Action at `v1.2.0` or later, the GitLab component at its 1.2.0, and any local `spellwarden` command.

### What leaves the runner

Only these: the token request to GitHub's token endpoint, the exchange of that token for a short-lived CI token, the session and policy requests, the registry check, the package lookup, the request for attestations and the upload. The package lookup sends the ecosystems and names of the packages that the repository's dependency files and launch commands name, and no version. It runs unless your organisation's CI policy switches it off, or the job does with `SPELLWARDEN_OSV=false`. The request for attestations is sent only with `save-attestations` set, and holds the kind and the identity of each item: a hash for a skill or a server, the pinned form of a command, the address and commit of a plugin or marketplace. No whole file is ever sent. A finding carries an excerpt of at most 300 characters of the matched line, with credentials masked. A server address leaves only as a hash, and the link that asks for its admission carries the address without user name, query or fragment. The upload sends the run (repository, commits, branch names, pull request number, run link) and the report, reduced. No credential is written to the log, the summary, a comment, a report, an output or the upload.

The usage ping (see "Usage ping"), the probe, the model-assisted analyzer and `attest: true` make requests of their own, in connected mode and without it. With `attest: true` a run that signs sends the whole statement to GitHub: the paths of the skills, the names of the servers, the digests, and the rule ids and counts of the findings. On a public repository the signing service and its public log also receive the certificate of the run and the digests (see "Signed attestations"). Nothing of this goes to Spellwarden.

### Line endings

A package's identity is a hash over its bytes. A checkout that rewrites line endings (Windows `core.autocrlf`) produces a different package from the one the registry admitted, and the gate then reports it as not admitted. Check out the repository without line-ending conversion.

## Supported runners

Linux, macOS and Windows runners with Python 3.11 or newer. GitHub-hosted runners have it. Elsewhere, add `actions/setup-python` before this step. The Action installs the scanner into its own virtual environment and does not change the job's Python. The scanner verifies the signatures on A2A agent cards with the `cryptography` package, which installs from wheels; the pinned dependencies have wheels for Python 3.11 to 3.14 at the time of this release, so on a newer Python add `actions/setup-python` until a later scanner release.

## Verifying a release

Each release tag `vX.Y.Z` is signed with the maintainer's SSH key. The `vX` tag moves to the latest release of that major version. `v1` names 2.0.0 as well: no input was removed or renamed, and only the default of `fail-on` changed. A workflow at `v1` that does not set `fail-on` can therefore fail on a medium finding in a skill or an instruction file where it passed before; `fail-on: high` brings the old level back. To check a tag against the published signing key:

```sh
git clone https://github.com/spellwarden-ai/scan && cd scan
curl -fsSLO https://raw.githubusercontent.com/spellwarden-ai/spellwarden/main/allowed_signers
git -c gpg.ssh.allowedSignersFile=allowed_signers verify-tag v2.4.0
```

The release manifest attached to the scanner's GitHub release ties the Action commit, the GitLab component commit, the PyPI files and the container image together. It is itself attested; the scanner's README has the commands.

## Versions

The Action's version is the scanner's:

| Action | Scanner |
|---|---|
| `v1.0.0` | runs `spellwarden` 1.0.0 |
| `v1.2.0` | runs `spellwarden` 1.2.0 and adds connected mode |
| `v1.2.1` | runs `spellwarden` 1.2.1: connected mode also works on runners without an IPv6 route, such as GitHub-hosted ones |
| `v1.3.0` | runs `spellwarden` 1.3.0: A2A agent cards are checked, signed ones verified, and `probe` also fetches the agents `a2a.agents` lists |
| `v1.4.0` | runs `spellwarden` 1.4.0: agent cards are read as a protobuf client reads them, so a member spelled with its proto field name (`security_requirements`) is checked, and one spelled both ways is the new rule `SW-A2A-019` (high) |
| `v1.5.0` | runs `spellwarden` 1.5.0: the snake_case spellings of members A2A 1.0 removed (`additional_interfaces`, `protocol_version`, a 0.x scheme's `token_url`) are read as `a2a-sdk` 0.3 reads them, so what they hold is checked; such a spelling alone is `SW-A2A-001` (`legacy_field_name`), both spellings `SW-A2A-019` (`name_kept`) |
| `v1.17.0` | runs `spellwarden` 1.17.0 and adds `analyze`, `model-endpoint` and `model` |
| `v1.18.0` | runs `spellwarden` 1.18.0 and adds `preset` |
| `v1.20.0` | runs `spellwarden` 1.20.0 and adds `follow-links` |
| `v1.26.0` | runs `spellwarden` 1.26.0 and adds `invite` |
| `v1.45.0` | runs `spellwarden` 1.45.0 and adds `attest` and `save-attestations` |
| `v1.46.0` | runs `spellwarden` 1.46.0; with `attest`, the check before signing takes `git` only from outside the whole checkout |
| `v1.47.0` | runs `spellwarden` 1.47.0; with `attest`, the check before signing also covers the delegation policy file that `a2a.policy` names |
| `v2.0.0` | runs `spellwarden` 2.0.0; `fail-on` takes `recommended`, which is the new default in place of `high` |

The table names the releases that changed the Action itself or how it connects, and the first ones. Every other release `vX.Y.Z` runs `spellwarden` X.Y.Z, and the scanner's [changelog](https://github.com/spellwarden-ai/spellwarden/blob/main/CHANGELOG.md) says what changed.

The JSON report, the lock file, the baseline and the settings file have [published JSON Schemas](https://github.com/spellwarden-ai/spellwarden/tree/main/schemas).

## Licence

Apache-2.0, see `LICENSE`.
