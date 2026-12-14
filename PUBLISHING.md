# Maintainer release checklist

A push that changes the packaging workflow or project metadata builds the source archive and wheel, checks both with Twine and smoke-tests the installed command. It does not publish to PyPI.

## One-time PyPI setup

After creating and securing a PyPI account, add a [pending trusted publisher](https://docs.pypi.org/trusted-publishers/creating-a-project-through-oidc/). Confirm that the name is still available. This repository uses these exact settings.

| Field | Value |
| --- | --- |
| PyPI project | relayproof |
| GitHub owner | ljp20260803-web |
| Repository | RelayProof |
| Workflow filename | publish.yml |
| Environment | pypi |

Create the GitHub environment named `pypi` and restrict deployments to reviewed version tags. Configure approval where available. The repository contains no PyPI token. A matching trust relationship is needed before a real upload.

## Release

1. Review the tagged commit, package version, public files and test results.
2. In GitHub Actions, choose **Build and verify PyPI packages**. Run it on the matching version tag with **publish** off first. Check the artifact and logs.
3. Only when ready for a public, permanent release, run the same workflow on the same tag with **publish** on. The upload job uses GitHub OIDC. A branch run or automated push cannot trigger it.
4. Verify the release on PyPI and test installation in a clean environment. Never replace a published version.
