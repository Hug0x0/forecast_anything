# Releasing to PyPI

`.github/workflows/publish.yml` publishes `forecast-anything` when a tag `vX.Y.Z` that matches `version` in `pyproject.toml` is pushed. It builds the wheel and source distribution, runs `scripts/check_release.py --artifact-only`, then uploads with PyPI trusted publishing. The same build job also builds the Claude Desktop extension, `forecast-anything-<version>.mcpb`, with `scripts/build_mcpb.py` and validates its manifest with the pinned `@anthropic-ai/mcpb` CLI. The extension is uploaded as a separate artifact, so the PyPI upload holds only the wheel and source distribution. After PyPI succeeds, the workflow publishes `server.json` to the [MCP Registry](https://registry.modelcontextprotocol.io) with GitHub OIDC, and creates a GitHub Release for the same tag, attaches the wheel, the source distribution and the extension, and generates release notes. No PyPI token is stored in the repository.

## One-time setup (owner)

1. Create or sign in to the PyPI account that will own the project.
2. On PyPI, open *Your account → Publishing → Add a new pending publisher* and enter:
   - PyPI project name: `forecast-anything`
   - Owner and repository: the GitHub repository that will publish (after the public move, the new public repository)
   - Workflow name: `publish.yml`
   - Environment name: `pypi`
3. In the GitHub repository, create an environment named `pypi` (*Settings → Environments*). Add required reviewers if every upload should need a manual approval.

## Each release

1. Update `version` in `pyproject.toml`, in `.claude-plugin/plugin.json` of both plugins (`packaging/claude-code-plugin/forecast-anything` and `packaging/claude-directory-plugin/forecast-anything`) and in both places in `server.json`, then merge the change to `main`. The versions must be equal: `tests/unit/test_claude_code_plugin.py`, `tests/unit/test_claude_directory_plugin.py` and `tests/unit/test_mcp_registry.py` fail otherwise. Claude Code keeps an installed plugin at its `version` until that value changes, so a release that changes the plugin needs the bump.
2. Tag the merge commit and push the tag:

   ```sh
   git tag v1.1.0
   git push origin v1.1.0
   ```

3. Approve the `pypi` environment deployment if reviewers are required.
4. Check the PyPI project page and the automatically created GitHub Release. The release job runs only after the PyPI upload succeeds.
5. Check the registry entry: `https://registry.modelcontextprotocol.io/v0/servers?search=forecast-anything`. The registry accepts the entry only if the README of that PyPI release holds the `mcp-name` comment. The registry is in preview; if its job fails, PyPI and the GitHub Release are unaffected, and you can rerun the job alone.

A tag that does not match `pyproject.toml` stops the workflow before anything is built or uploaded.

## Release candidates

A version such as `1.0.0rc1` (tag `v1.0.0rc1`) goes to PyPI as a prerelease: a plain `uv tool install --python 3.12 "forecast-anything[mcp]"` keeps the latest stable version, and testers install the candidate with `uv tool install --python 3.12 "forecast-anything[mcp]==1.0.0rc1"`. The GitHub Release is marked as a prerelease, and the MCP Registry job is skipped, because the registry marks any version that is not semver as the latest one.

## After the first release

Users can then install and set up with one command, for example:

```sh
uvx --python 3.12 --from "forecast-anything[mcp]" forecast-anything setup --client claude-code --prepare-model
```

Model code and weights stay outside the package: `--prepare-model` (or `forecast-anything model prepare`) downloads the pinned revision of the chosen model after the user has reviewed its separate weights license.
