# Live integration tests on the fork

Run [Fork CI integration suite](https://github.com/adilhusain-s/python-versions-pz/actions/workflows/integration-test.yml) on the fork's main branch. Leave **smoke** unchecked for the full suite. Check it to test one failure and recovery only. The full suite creates five temporary test issues, one synthetic prerelease and a disposable branch. Issues remain visible as closed history. The suite uses the built-in workflow token. Issues and Actions must be enabled.

```sh
gh workflow run integration-test.yml -R adilhusain-s/python-versions-pz --ref main -f smoke=false
```

## Reading the result

The suite is the pass/fail signal. Child workflows named **Probe** deliberately fail or get cancelled. The parent checks GitHub state after each scenario. It writes links and issue numbers to the job summary.

| Scenario | Evidence required |
|---|---|
| IT-01 to IT-04 | First compiler failure opens an issue, the repeat updates that same issue, upload failure opens another, and recovery closes both. |
| IT-05 | The failed s390x target keeps its issue open. The ppc64le fixture produces exactly one archive and five reports on a synthetic prerelease. |
| IT-06 | Both builds fail. Publication skips cleanly and no release appears. |
| IT-07, IT-09, IT-10 | Two concurrent jobs serialize changes on an isolated branch. Both alpha records and a stable entry are restored. Each writer runs twice and makes one commit. The final job verifies both commits and the recovered metadata. |
| IT-08 | Deliberately conflicting s390x metadata fails validation in the runner checkout and opens a separate incident. |
| IT-11 | Cancelling a waiting probe produces no new issue. |
| IT-12 | The first connection attempt fails, a bounded retry succeeds, and the previous incident closes. |

The architecture jobs check the fork's published Python 3.14.3 tarballs against GitHub asset digests and run both under QEMU. They also cross-compile the CPython 3.13.13 interpreter from source with IPv6 disabled for the cross-build, then execute the result on emulated ppc64le and s390x. These jobs do not exercise the complete native PowerShell/Docker release build.

## Isolation and recovery

- Human dispatches of the probe exercise the normal workflow_run listener. A workflow dispatched using GITHUB_TOKEN can suppress downstream notifications. The automated controller explicitly calls the same tracker with the completed probe ID, which it verifies against GitHub. No personal token is required.
- The synthetic prerelease uses tag `0.0.0-alpha.SUITE`. It contains a text fixture, never an executable. The release workflow excludes it from stable manifest reconciliation. The controller removes its own release and tag after validation. Never install a synthetic artifact.
- The manifest test creates `ci/manifest-probe-RUN-ATTEMPT`. Only the matching run may write to that branch. The cleanup job deletes it. No deliberately invalid data is written to main.
- After a forced shutdown, inspect the run's summary and the matching resources. If needed, run `SUITE=NUMBER python3 .github/scripts/verify-integration.py --cleanup` from a trusted checkout authenticated to the fork. This command closes matching open test issues and checks the release author, tag and asset names before deletion.
- The fork checks the IBM release inventory read-only to validate inherited URLs. Normal release jobs need the native runners before setting `NATIVE_RUNNERS=true`. Keep `AUTO_RELEASE` unset for discovery only.
