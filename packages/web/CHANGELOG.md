# Changelog

Each version's changes that an application would notice. A breaking change is a new major version.

## 0.3.0

- `Session.subject` is the signed-in person's subject (Entra ID's object ID), read from the `subject` field of `GET /api/auth/session` (API package 0.12.0), so an interface can key what it keeps for the person, such as unsaved work, on who is signed in. This needs API package 0.12.0 or later.

## 0.2.0

- Roles are called permissions, as the template's 50-auth.md now names them: `Session.roles` is `Session.permissions`, read from the `permissions` field of `GET /api/auth/session` (API package 0.7.0), and `RequireRoles` is `RequirePermission`. Its `anyOf` still lists alternatives, any one of which shows the content. This needs API package 0.7.0 or later.

## 0.1.0

The first release: the code the first application built, moved here unchanged (the standard's work plan, Feature F03.2).
