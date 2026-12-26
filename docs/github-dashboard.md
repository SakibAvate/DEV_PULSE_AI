# GitHub activity in DevPulse AI

## Connect privately in VS Code

1. Sign in to the intended GitHub account and open [New fine-grained token](https://github.com/settings/personal-access-tokens/new?name=DevPulse&expires_in=30&metadata=read&contents=read&pull_requests=read&issues=read) or edit the earlier DevPulse token in [GitHub settings](https://github.com/settings/personal-access-tokens). Check the owner and expiration. Select **Only select repositories** and choose the private repositories you intend to use. GitHub also permits public reads. Each organization may have its own approval policy.
2. Verify these **Read-only** repository permissions on the final screen. Leave everything else unset. Do not grant write access. GitHub's [fine-grained token guide](https://docs.github.com/en/authentication/keeping-your-account-and-data-secure/managing-your-personal-access-tokens) explains the owner, expiration and repository controls.

| Permission | Used for |
| --- | --- |
| Metadata | [Account repository discovery](https://docs.github.com/en/rest/repos/repos#list-repositories-for-the-authenticated-user) and identity checks on selected repositories |
| Contents | [Commit history](https://docs.github.com/en/rest/commits/commits#list-commits). This GitHub permission also allows file reads. DevPulse does not request files. |
| Pull requests | [PR history](https://docs.github.com/en/rest/pulls/pulls#list-pull-requests) and [submitted reviews](https://docs.github.com/en/rest/pulls/reviews#list-reviews-for-a-pull-request) |
| Issues | [Repository issues](https://docs.github.com/en/rest/issues/issues#list-repository-issues) |

3. Open the workspace in VS Code. Select **Terminal → Run Task → DevPulse: GitHub dashboard**. Alternatively run `.\.venv\Scripts\python.exe -B -u -m devpulse.github_dashboard` in the integrated terminal.
4. Enter the token **only** at the hidden prompt. Keep it out of chat, screenshots, command lines, environment variables and files. Clear any clipboard copies. If exposed, revoke it in GitHub settings. This task verifies the account itself. Earlier Git pushes and one-shot token checks do not start this session.
5. Check the displayed handle. Type `y` to list repositories for that account or press Enter to cancel. Wait for the link, then open [GitHub activity](http://127.0.0.1:8770/?view=github). The catalog includes repositories GitHub returns for this account and token. Public visibility alone does not add unrelated public repositories.
6. Select one repository first and click **Sync selected**. Check the last sync time and compare **My activity** with **All contributors**. Choose **Repositories** to change the selection, up to 20 per sync. Apply changes by syncing again.
7. Optionally check the 30-minute refresh box before syncing. **Pause automatic sync** prevents future scheduled runs. Closing a tab leaves the task running. Stop it with **Ctrl+C** in the task terminal to end access. Restart to refresh the repository catalog or switch accounts.

## What the dashboard measures

Each sync imports the last 180 full UTC days plus today. Reports compare 7, 14, 30 or 90 days including the partial current day with the immediately preceding equal-length window. Counts reflect each repository independently. Forks can share commits.

- **My activity** matches the authenticated numeric GitHub ID. Commits with unlinked authors count only in the all-contributor view. Commits use the default branch and committer timestamp. GitHub's contribution graph can differ.
- PR and issue counts use opening dates. Merge and closure totals reflect the current outcomes of each opening cohort. Recent cohorts have had less time to close. Median first review excludes self-reviews and missing reviewer identities. Review counts use submitted dates on PRs opened in the imported history. Issues exclude PRs. Missing timing metrics show a dash.
- ML coverage uses all contributors in each repository over complete days only. The preliminary minimums are 90 days since the earliest observed commit, 60 active commit days and 500 commits. No model training or predictions run on GitHub data.

## Optional local answers

The three report questions use the selected filters, retrieve the latest stored counts and show current and previous evidence. Use **DevPulse: GitHub dashboard with local Qwen** instead of the regular GitHub task to enable the existing Qwen model. Stop the regular task on 8770 and the synthetic pilot on 8769 first. Wait for model initialization before signing in.

Only predefined questions, generic metric labels, date ranges, numeric counts and answer choices go to local inference. Python verifies the choice and supplies the numbers. If the choice cannot be validated, the dashboard shows a verified calculation. The free-text Ask DevPulse page stays synthetic. GitHub data cannot be sent there.

## Storage and limitations

The token stays in the terminal process for the session. The dashboard is bound to loopback and intended for a trusted single-user computer. Other local processes can reach it. Do not forward the port. The browser receives the account handle, repository catalog and reports. The GitHub API can include text fields that are discarded during import.

`data/github.sqlite3` stores the latest successful snapshot per numeric account and repository ID. It includes event types, days, a personal attribution flag and timing/outcome fields. It is Git-ignored and unencrypted. Disconnecting or deselecting leaves those snapshots on disk. A new session requires a fresh sync before display. No token, code, commit messages, review bodies or contributor names are stored in the database.

Imports use paginated HTTPS GET requests to api.github.com. Each PR can require a separate review request. Large repositories may take time or encounter rate limits. A failed refresh pauses scheduling and preserves the previous successful selection and report. Check token access, expiry, rate limits or organization approval and retry with fewer repositories. A resource exceeding 100 pages of 100 items or a response over 12 MB fails the sync.

## Offline verification

**DevPulse: GitHub offline demo** serves [fictional repositories on port 8771](http://127.0.0.1:8771/?view=github) and uses a separate `data/github-demo.sqlite3`. On the initial 30-day personal view of orbit-api and studio, Qwen verified all three comparisons on demo data. Commits increased from 70 to 76, 7 of 11 PRs merged versus 10 of 11 previously, and both periods had 30 active days. These results do not establish access to a real account.
