# Security and publication readiness

**December 24, 2026 · Proposed v0.1.0 · Hold publication pending Git verification**

The supplied project directory has no Git metadata. Git could not identify a working tree, and no nested repository was found. The findings below apply to the local files and a proposed clean public snapshot. Tracked files, remotes, commits, tags, branches, reflogs, and previous releases remain unverified.

## Publication blockers

1. **Verify the real Git source.** Obtain the complete repository with all intended refs or confirm this is a first publication with no prior history. Compare the actual index and intended release tree with the public file boundary below. A file already tracked remains tracked despite ignore rules.
2. **Resolve any historical exposure before sharing.** Scan all available Git history and the proposed tree locally with redaction enabled. Check reviewer identifiers and private addresses in addition to credential patterns, including commit authors and messages. If a credential is discovered, keep the repository private, notify its owner, and arrange revocation or rotation. Get explicit approval before any history cleanup or publication.

For a complete local clone, the following read-only checks help with the handoff. Keep findings local. Review author identities privately. The Gitleaks commands require a local version supporting the `git` and `dir` subcommands.

```bash
git rev-parse --is-shallow-repository
git for-each-ref --format='%(refname)'
git ls-files --cached --ignored --exclude-standard
git log --all --format='%an <%ae> | %cn <%ce>' | sort -u
git log --all --name-only --format= -- datasets/reviewed experiments/results
gitleaks git --redact --log-opts="--all" .
gitleaks dir --redact .
```

These are proposed checks. No real Git history or Gitleaks executable was available here. Review any local-only records flagged by a directory scan separately from the actual release tree.

## Findings and controls

| Area | Finding | Release treatment |
| --- | --- | --- |
| Credentials and endpoints | No confirmed live credentials, private Azure resource URLs, or customer records surfaced in the reviewed files. Key-like literals were mock values. Cloud hostnames were public service identifiers or configuration placeholders. | Publish the placeholder template only. Keep environment files, credential material, and future run outputs local. |
| Human review | The readiness journal and four nonempty event exports contain a reviewer alias and time-stamped free text. Detailed reports discuss individual judgments. | Exclude the entire reviewed directory except its empty placeholder and all three detailed Phase 3B review reports. Preserve originals locally. Two tests can replay the original checksum-verified archive locally or build test-only temporary fixtures when it is absent. |
| Research evidence | The historical Phase 1B manifest contains a hashed endpoint identifier. The article manifests identify models and deployment names but contain no endpoint URLs. | Keep the Phase 1B raw run local. Include only the 19 named article evidence files under the recorded run. New runs stay ignored. |
| Source integrity | The archived list also contains a Finder metadata checksum that already differed at intake. | Preserve the list verbatim. Exclude Finder metadata and check the other 23 entries, including the four suite sources. Git attributes disable text conversion for evidence and manifest-bound inputs. |
| Article title | The preserved article draft and HTML use the working title. | The README and release notes use the publication title. Retain the archived draft as written. |

The review covered project sources, tests, examples, manifests, configuration, data files, reports, and embedded HTML downloads. Local pattern checks looked for credential formats, key assignments, connection strings, signed URLs, opaque values, email addresses, personal paths, account identifiers, private IPs, cloud hosts, reviewer fields, and phone or payment-like digit strings. Long digit sequences in candidate records were confined to synthetic family IDs. The review excluded dependency installations, caches, and generated package metadata from the publication set. Pattern matching and manual inspection cannot prove the absence of confidential information. This was not a forensic analysis of binary assets.

## Verification record

- **Public file boundary.** Used a separate empty temporary Git directory to enumerate nonignored files and materialize a copy. This simulated a new checkout without creating Git metadata in the project. The copy contained the article run, no private review events or exports, and no local environment files. Future publication must use a reviewed Git tree. Zipping the entire working directory would include private files.
- **Preservation.** Compared 124 preexisting files under the experiments and dataset trees and the article publication directory with their pre-edit SHA-256 values. All matched. Original source lists, references, candidate snapshots, partitions, manifests, results, and journals stayed intact.
- **Offline tests.** Python 3.12.3 on macOS. Both the working directory and public copy passed 144 tests with five Azure tests deselected. Mock transports exercised the suite. Ruff lint and formatting checks passed. Both profile dry runs and the offline cost calculator worked. No live inference, benchmark, or provisioning command ran.
- **License and packaging.** The root MIT license names Azure Agent Decision Lab contributors. Package metadata declares MIT and version 0.1.0. An offline wheel build from the public copy included the identical license text. The wheel packages the Python library, so use the GitHub source checkout for the suite. No separate third-party model weights are distributed.
- **Dependencies.** Reviewed declared dependencies against installed package metadata and direct imports. Added explicit NumPy and Starlette requirements for research tools and Matplotlib for development tests. All wheel requirements including extras matched locally installed versions. Pip reported no broken requirements. Direct packages use MIT, BSD-family, or project-specific scientific library licenses. Dependencies retain their own terms. This check did not query a vulnerability database, resolve a fresh environment, or test every supported Python version. The optional Studio browser script requires Node.js, Playwright, and Chrome and was outside the pytest run.
- **Documentation.** Checked relative Markdown links against the proposed public tree. Public documentation pages were spot-checked. The pricing page could not be reopened by the documentation reader, so the recorded rates remain historical. Authenticated portal destinations, local Studio URLs, and every external fragment were not verified. No pricing data was changed.

## Release decision

The article demonstration is independently reproducible from the proposed source tree. The extended research collection remains a set of candidates. No further human review, data freeze, or new experimental phase is required for the article demonstration. Keep the release unpublished until the Git review above is complete and the maintainer approves publication.
