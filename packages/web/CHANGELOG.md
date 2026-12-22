# Changelog

Each version's changes that an application would notice. A breaking change is a new major version.

## Unreleased

- `platformFetch` sends the CSRF token only to the application's own address. Before, a state-changing request to another address carried it too.

## 0.4.0

- `everyPage` is new: every entry of a paged list (the template's 21-api.md, Pagination), read a page at a time by following `next_cursor`, for a page that offers the whole list, such as a list a person chooses from by typing. A list that has not ended within 1,000 pages, or the number given, fails with an error rather than reading forever. `PAGE_LIMIT` is 200, the most entries one page gives.

## 0.3.1

- The package is published to the npm registry, by trusted publishing with provenance, and installs from there with no credential: `npm install --save-exact @{platform-owner}/ai-app-platform-web@0.3.1`. It is still published to GitHub Packages, which needs a token to read, and the same file is attached to the release. The code is unchanged from 0.3.0.
- `package.json` no longer names GitHub Packages in `publishConfig`; the release names each registry.
- An application moving from GitHub Packages removes its `.npmrc` line for the scope, the `packages: read` permission, `NODE_AUTH_TOKEN` and `github-packages-scope` from its jobs, and the token from its machines, then installs 0.3.1 again so that its lock file names the npm registry.

## 0.3.0

- `Session.subject` is the signed-in person's subject (Entra ID's object ID), read from the `subject` field of `GET /api/auth/session` (API package 0.12.0), so an interface can key what it keeps for the person, such as unsaved work, on who is signed in. This needs API package 0.12.0 or later.

## 0.2.0

- Roles are called permissions, as the template's 50-auth.md now names them: `Session.roles` is `Session.permissions`, read from the `permissions` field of `GET /api/auth/session` (API package 0.7.0), and `RequireRoles` is `RequirePermission`. Its `anyOf` still lists alternatives, any one of which shows the content. This needs API package 0.7.0 or later.

## 0.1.0

The first release: the code the first application built, moved here unchanged (the standard's work plan, Feature F03.2).
