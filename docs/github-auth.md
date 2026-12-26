# Module 7.4.1 · Verify your GitHub identity

To import activity, use the [GitHub dashboard task](github-dashboard.md) instead. It includes this identity check and requires additional read permissions.

This one-time check confirms which GitHub account owns a token. It does not sign Git into a remote, save a session, list repositories, access repository contents or send anything to Qwen.

## Create a narrowly scoped token

1. Sign into the intended account at GitHub. Open [New fine-grained personal access token](https://github.com/settings/personal-access-tokens/new?name=DevPulse%20read-only&expires_in=30&metadata=read). Verify the host is github.com. Use a short expiration, such as 30 days.
2. Check **Resource owner**. Select your personal account for repositories you own. An organization can require a separate token and approval.
3. Under **Repository access**, choose **Only select repositories** and select the private repositories you want to authorize. Fine-grained tokens already include public read access.
4. Keep **Metadata** at **Read-only**. Leave all other repository, organization and account permissions unset. Check the summary for any write permissions before generating. The identity endpoint itself needs no permission grants.
5. Generate the token. Keep it private. Never paste it in chat, a terminal command, settings, source code or a screenshot. If you need to reuse it, keep it in a trusted password manager.

## Verify in VS Code

Open this workspace and choose **Terminal → Run Task → DevPulse: Verify GitHub identity (read-only)**. Alternatively, run the command below in an interactive terminal.

```powershell
.\.venv\Scripts\python.exe -B -m devpulse.github_auth
```

Only paste at the **Fine-grained GitHub token (hidden)** prompt and press Enter. No characters should appear. If a warning says hidden input is unavailable, stop. Do not paste at the shell prompt. Clear the copied secret from your clipboard and clipboard history.

Confirm that **GitHub identity verified** shows your expected handle. A successful response confirms identity only. GitHub's user endpoint does not certify the configured permission levels or which private repositories are accessible. Review those on GitHub.

The task makes one HTTPS request to `GET https://api.github.com/user` with the token in the authorization header. It follows no redirects and discards the response after reading the identity. The process exits without writing the token or profile to disk. Each run requires a fresh entry.

## Troubleshooting and revocation

- **Rejected token**. Check for a copying error, expiration or revocation. Use a fine-grained token.
- **Restricted request**. Check GitHub policies or rate limits. Do not add write access.
- **Connection failure**. Check network connectivity and TLS settings. Keep certificate verification enabled.
- **Wrong account or possible exposure**. Delete the token in [GitHub settings](https://github.com/settings/personal-access-tokens) and create a replacement under the correct account.

See GitHub’s [token management guide](https://docs.github.com/en/authentication/keeping-your-account-and-data-secure/managing-your-personal-access-tokens) and [authenticated user endpoint](https://docs.github.com/en/rest/users/users#get-the-authenticated-user).
