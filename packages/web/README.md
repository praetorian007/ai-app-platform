# ai-app-platform: the web platform

This folder holds the platform code every React web interface built from the AI application template needs, released as one npm package, `@{platform-owner}/ai-app-platform-web`. It implements the browser's side of the template's `40-ui.md` and `50-auth.md`, and imports nothing of any application's.

| Export                                                                  | What it provides                                                                                                                                                                                                                                   |
| ----------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `platformFetch`, `apiRequest`, `ApiError`, `setCsrfToken`               | The API client: a correlation ID on every request, the CSRF token on state-changing ones, the session cookie, revalidated responses, and sign-in again on a 401. `platformFetch` is the `fetch` to give a generated client such as `openapi-fetch` |
| `SessionProvider`, `useSession`, `SessionContext`, `signOut`, `Session` | Reads who is signed in when the app starts, and ends the session                                                                                                                                                                                   |
| `RequirePermission`                                                     | Shows content only to a person holding one of the permissions; the API still decides what is allowed                                                                                                                                               |
| `navigation`, `signIn`, `signInAddress`                                 | Full-page navigation to the API's sign-in endpoint. Tests replace `navigation.assign`                                                                                                                                                              |
| `ErrorNotice`                                                           | An error with the API's message and the correlation ID for support                                                                                                                                                                                 |
| `EnvironmentBanner`, `loadConfig`, `AppConfig`                          | The environment's name on every page except production, from the deployed `config.json`                                                                                                                                                            |
| `LocalDate`                                                             | A UTC timestamp in the browser's time zone and locale                                                                                                                                                                                              |
| `NavLink`                                                               | A sidebar link, highlighted for the current section                                                                                                                                                                                                |
| `everyPage`, `PAGE_LIMIT`, `MOST_PAGES`, `Page`                         | Every entry of a paged list, following each `next_cursor`, for a page that offers the whole list. A list that has not ended within the most pages fails rather than reads forever                                                                  |

React and React Router are peer dependencies: the application provides them, so both share one copy.

## Installing it

`{platform-owner}` stands for the owner of this repository, in lower case ([README](../../README.md#packages)).

Each `web-v{version}` release is published to the npm registry by trusted publishing, with provenance, and installs with no credential, as the API package and the mock identity provider's image do. In the application's web folder:

```bash
npm install --save-exact @{platform-owner}/ai-app-platform-web@{version} react react-router
```

`package-lock.json` holds the package's integrity, which the release notes also give. `npm audit signatures` checks that the installed version was published from this repository's release workflow. No `.npmrc` entry, token or `packages: read` permission is needed, on a developer's machine, in a container build or in a pipeline. Dependabot proposes upgrades as for any other npm package; read the [changelog](CHANGELOG.md) before taking one.

**An application that installed it from GitHub Packages** removes the `@{platform-owner}:registry=https://npm.pkg.github.com` line from its `.npmrc`, the `packages: read` permission, `NODE_AUTH_TOKEN` and any `github-packages-scope` input from its workflow jobs, then installs the version again from the npm registry so that its lock file names it there. Each developer removes the token, as the standard's developer setup guide describes (`docs/developer-setup.md` in `ai-app-standard`, "Access the platform packages").

**Elsewhere.** The same file is attached to each release as `{platform-owner}-ai-app-platform-web-{version}.tgz` and installs by its address, and is published to GitHub Packages, whose npm registry needs a token to read even a public package. Versions before 0.3.1 are in GitHub Packages, and 0.3.0 in the npm registry without provenance.

## Using it

An application:

1. Wraps its routes in `SessionProvider`, and shows `EnvironmentBanner` with the environment from `loadConfig()`.
2. Calls the API through `platformFetch` or `apiRequest`, never `fetch` directly.
3. Styles the components with Tailwind CSS. The components use the template's theme colours (`accent`, `destructive`, `muted-foreground`), and the application's stylesheet adds `node_modules/@{platform-owner}/ai-app-platform-web/dist/**/*.js` to Tailwind CSS 4's sources with an `@source` directive, so their classes are generated.

## Developing

```bash
npm ci
npm run lint && npm run typecheck && npm test && npm run build
```

`npm test` runs the Vitest tests with coverage, which must reach 80%. `npm run build` writes the library and its type declarations to `dist/`.
