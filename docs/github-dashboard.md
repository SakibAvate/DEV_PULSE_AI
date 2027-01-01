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
| Actions (optional) | [Workflow run outcomes](https://docs.github.com/en/rest/actions/workflow-runs#list-workflow-runs-for-a-repository) |
| Deployments (optional) | [Deployment records](https://docs.github.com/en/rest/deployments/deployments#list-deployments) and [deployment statuses](https://docs.github.com/en/rest/deployments/statuses#list-deployment-statuses) |

3. Open the workspace in VS Code. Select **Terminal → Run Task → DevPulse: GitHub dashboard**. Alternatively run `.\.venv\Scripts\python.exe -B -u -m devpulse.github_dashboard` in the integrated terminal.
4. Enter the token **only** at the hidden prompt. Keep it out of chat, screenshots, command lines, environment variables and files. Clear any clipboard copies. If exposed, revoke it in GitHub settings. This task verifies the account itself. Earlier Git pushes and one-shot token checks do not start this session.
5. Check the displayed handle. Type `y` to list repositories for that account or press Enter to cancel. Wait for the link, then open [GitHub activity](http://127.0.0.1:8770/?view=github). The catalog includes repositories GitHub returns for this account and token. Public visibility alone does not add unrelated public repositories.
6. Select one repository first and click **Sync selected**. Check the last sync time and compare **My activity** with **All contributors**. Choose **Repositories** to change the selection, up to 20 per sync. Apply changes by syncing again.
7. Optionally check the 30-minute refresh box before syncing. **Pause automatic sync** prevents future scheduled runs. Closing a tab leaves the task running. Stop it with **Ctrl+C** in the task terminal to end access. Restart to refresh the repository catalog or switch accounts.

## Upgrading from 7.4

Stop the existing GitHub terminal task with Ctrl+C before starting the new version. Reload the page after the terminal prints the link. **Open saved report** restores the latest selection for this account when all its repositories are still listed. Restore uses saved data and leaves automatic refresh off. It cannot add history or workflow records to an earlier snapshot. For those, open **Repositories**, choose a history length, check **Import Actions and deployments** if desired, and choose **Sync selected**. A new sync replaces the selection's prior snapshot, including optional delivery data.

On Windows, press Enter at the save prompt to keep the token in memory only. Choose y to save or replace the encrypted copy in the Git-ignored file `data/github-token.dpapi`. Later launches ask before using that copy. Declining reuse does not delete a previously saved token. To remove it, stop the running task and use **DevPulse: Forget saved GitHub token**. Type REMOVE to confirm. This does not revoke the token at GitHub. [Microsoft DPAPI](https://learn.microsoft.com/en-us/windows/win32/api/dpapi/nf-dpapi-cryptprotectdata) ties protection to your Windows user. Other programs running as you may also decrypt it. Use session-only mode on a shared device.

## What the dashboard measures

Each sync imports 180, 365 or 730 full UTC days plus today. The report compares equal periods including a partial last day. Windows of 7, 14, 30 and 90 days are always available. A 365-day import adds 180-day reports, and a 730-day import adds 365-day reports. Counts reflect each repository independently. Forks can share commits.

- **My activity** matches the authenticated numeric GitHub ID. Commits with unlinked authors count only in the all-contributor view. Commits use the default branch and committer timestamp. GitHub's contribution graph can differ.
- PR and issue counts use opening dates. Merge and closure totals reflect the current outcomes of each opening cohort. Recent cohorts have had less time to close. Median first review excludes self-reviews and missing reviewer identities. Review counts use submitted dates on PRs opened in the imported history. Issues exclude PRs. Missing timing metrics show a dash.
- ML coverage uses all contributors in each repository over complete days only. The preliminary minimums are 90 days since the earliest observed commit, 60 active commit days and 500 commits. No model training or predictions run on GitHub data.

## Navigating the GitHub reports

The data source selector changes between GitHub, Synthetic and Local Git. The Live Git link always reads the local working tree. On the offline demo server, GitHub demo is fictional. Use port 8770 for a real account.

- **Overview** compares totals by repository. **Code reviews** shows up to 100 recent entries per list. Older snapshots can lack PR numbers until refreshed.
- **Deployments** separates workflow runs from deployments. Both use creation date and include all contributors and environments. The page shows the latest 50 records per type. Failure includes error, timeout and startup failure. Other covers all remaining non-success states. If a selected repository lacks a usable response, that category is unavailable for the combined report. Select a single repository to isolate the gap.
- **Insights** checks for at least a 25% commit decline from a base of five or more, a median wait above four hours or any recorded delivery failure. These are fixed snapshot rules independent of local Git alert history.
- **ML dashboard** reports the remaining history, active days and commits needed to meet the project's preliminary thresholds. No training happens here.

## Optional local answers

Run **DevPulse: GitHub dashboard with local Qwen** to use the existing model. Stop the regular task on 8770 and the synthetic pilot on 8769 first. Wait for model initialization before signing in. The regular GitHub task also supports reports using local calculations.

Open [Ask DevPulse](http://127.0.0.1:8770/?view=github&tab=chat). Choose your repository, contributor and date range with the filters. Changing filters resets the conversation. Ask about one metric at a time. Try “Why did commits change?” or “Which repository had the most issues?”

- **Quick** gives the main comparison. **Detailed** adds related measures, relevant repository changes and limitations. Counts alone cannot establish causes.
- **Weekly report** generates a detailed comparison on demand. It keeps the repository and contributor filters and uses the seven complete UTC days before the sync date versus the preceding seven. It overrides the date selector. A saved report stays anchored to its original sync. Sync again for a more recent week.
- Select **E1**, **E2** or another reference to check its source, scope, snapshot, dates and values. A reference can support more than one sentence. Delivery always covers all contributors. Unavailable data means there is no usable observation or import for that scope.
- **Download Markdown** saves the answer and evidence table through your browser. The export can contain private repository names and activity counts. Review it before sharing.

DevPulse matches typed questions to local report fields. Only fixed prompts, generic labels, dates, integer counts, their differences and response choices reach local Qwen. For a detailed comparison, Qwen proposes a lead, trend and related count. Python checks the selection, computes the numbers and renders the text and evidence. **Verified fallback** means the proposed outline failed validation or was unavailable. **Verified calculation** uses the report directly. Timing values, rankings, typed text and repository identities stay outside the model. Synthetic chat has its own API and a separate answer-length selector.

See [evaluation results and reproduction steps](module-7-6-results.md).

## Storage and limitations

The dashboard is bound to loopback and intended for a trusted single-user computer. Other local processes can reach it. Do not forward the port. The browser receives the account handle, repository catalog and reports. The GitHub API can include text fields that are discarded during import.

`data/github.sqlite3` stores the latest successful snapshot per numeric account and repository ID. It includes event types, days, PR numbers, a personal attribution flag, timing and outcome fields and optional delivery summaries. It is Git-ignored and unencrypted. Disconnecting or deselecting leaves snapshots on disk. No token, code, commit messages, review bodies or contributor names are stored in the database.

Imports use paginated HTTPS GET requests to api.github.com. Each PR can require a separate review request. Large repositories may take time or encounter rate limits. A failed refresh pauses scheduling and preserves the previous successful selection and report. Check token access, expiry, rate limits or organization approval and retry with fewer repositories. A resource exceeding 100 pages of 100 items or a response over 12 MB fails the sync.

## Offline verification

**DevPulse: GitHub offline demo** serves [fictional repositories on port 8771](http://127.0.0.1:8771/?view=github) and uses a separate `data/github-demo.sqlite3`. On the initial 30-day personal view of orbit-api and studio, Qwen verified all three comparisons on demo data. Commits increased from 70 to 76, 7 of 11 PRs merged versus 10 of 11 previously, and both periods had 30 active days. These results do not establish access to a real account.
