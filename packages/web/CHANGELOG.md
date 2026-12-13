# Changelog

Each version's changes that an application would notice. A breaking change is a new major version.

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
