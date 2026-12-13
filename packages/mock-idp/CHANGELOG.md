# Changelog

Each version's changes that an application would notice. A breaking change is a new major version.

## 0.4.0

- Every ID and access token carries the tenant, `tid`, as Entra ID's do. The new setting `MOCK_IDP_TENANT_ID`, a GUID, sets it, with the made-up `00000000-0000-4000-8000-00000000a11c` as its default; the provider refuses to start with one that is not a GUID.
- Each issuer is also served at `/{issuer}/{tenant}/v2.0`, such as `/internal/{tenant}/v2.0`, with that address as its issuer identifier and in each endpoint its discovery document names, as Entra ID's `https://login.microsoftonline.com/{tenant}/v2.0` has the tenant. The address without the tenant still works, with the issuer it had before, so nothing changes for an application until it points `AUTH_INTERNAL_METADATA_URL` at the new address, along with any tests or scripts that call `/test-token`.

## 0.3.1

- The provider's signing key is 3072 bits, from 2048, as Semgrep's registry rules now require of an RSA key. Applications validate its tokens as before; the key takes a moment longer to make when the provider starts.

## 0.3.0

- The file holds roles, and follows the template's internal, external and system permissions. `human_permissions` is replaced by `internal_permissions` and `external_permissions`, and the file gains `roles`, each with a `name`, an `issuer` and its `permissions`. Each person has an `issuer` and the `roles` they hold, and may keep a `permissions` list for a case that is not a job role. A token carries every permission of the person's roles and their own permissions in the `roles` claim, as Entra ID does for a group's members.
- The provider refuses a file in which a role or person holds another issuer's permission or role, a system permission does not start with `system.` or another one does, or a role is named twice.
- Each issuer's sign-in page offers only its own people and roles. Ticking roles, rather than permissions, replaces the person's own for that sign-in. A test token from an issuer may carry only that issuer's and system permissions.
- This is a breaking change to the file. An application splits `human_permissions` into the two issuers' lists, adds its roles from `50-auth.md`'s Application roles table, and gives each person an `issuer` and roles.

## 0.2.0

- Roles are called permissions, as the template's 50-auth.md now names them. The application's file is `human_permissions`, `system_permissions` and each person's `permissions`, and the example is `example-permissions-and-people.json`. `/test-token` takes `permissions`, and the sign-in page offers permissions. Tokens still carry them in the `roles` claim, as Entra ID does. An application renames the keys in its file and in the requests its tests make.

## 0.1.0

The first release: the code the first application built, moved here unchanged (the standard's work plan, Feature F03.2).
